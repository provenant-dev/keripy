# -*- encoding: utf-8 -*-
"""
KERI
keri.app.querying module

Actors that query witnesses and wait for the answer to take effect. Answers do
not come with the HTTP response but through the mailbox, so something such as a
MailboxDirector must be running.
"""
from ..acting import Actor
from .agenting import WitnessInquisitor


class Querier(Actor):
    """Base class of actors that send a query once and wait for its effect"""

    def __init__(self, hby, hab, version=None, gvrsn=None, kind=None):
        """
        Parameters:
            hby (Habery): database environment
            hab (Hab): identifier that makes the query
            version (Versionage|None): protocol version of query
            gvrsn (Versionage|None): genus version of query
            kind (str|None): serialization kind of query"""
        super().__init__(db=hby.db)
        self.hby = hby
        self.hab = hab
        kwa = dict(version=version, gvrsn=gvrsn, kind=kind)
        self._kwa = {key: val for key, val in kwa.items() if val is not None}

    def ask(self, test, **query):
        """Send query and return value of test() once truthy. Sends nothing when
        it already is

        Parameters:
            test (Callable): evaluated after each change to the databases
            query: arguments of WitnessInquisitor.query"""
        if value := self.step(test):
            return value
        witq = self.spawn(WitnessInquisitor, hby=self.hby)
        try:
            witq.query.defer(src=self.hab.pre, **query, **self._kwa)
            return self.when(test)
        finally:
            self.dismiss(witq)

    def reached(self, pre, sn):
        """Returns True when event sn of pre is in its local KEL"""
        return pre in self.hby.kevers and self.hby.kevers[pre].sn >= sn


class KeyStateNoticer(Querier):
    """Queries the key state of an identifier and then, if the local KEL is
    behind, its KEL"""

    def __init__(self, hby, hab, pre, cues, **kwa):
        """
        Parameters:
            pre (str): qb64 of identifier to query
            cues (Cues): of the Kevery that processes the key state notice, such
                as hby.kvy.cues. Must have no subscriber
            See Querier for the others"""
        super().__init__(hby, hab, **kwa)
        self.pre = pre
        self.cues = cues

    def query(self):
        """Returns True once the local KEL is up to date"""
        ksn = self.ask(self.noticed, pre=self.pre, r="ksn")
        sn = int(ksn["s"], 16)
        if not self.reached(self.pre, sn):
            self.ask(lambda: self.reached(self.pre, sn), pre=self.pre)
        return True

    def noticed(self):
        """Returns key state notice for .pre when there is one, else None"""
        if self.pre in self.hby.kevers:
            for cue in self.cues:
                if cue["kin"] == "keyStateSaved" and cue["ksn"]["i"] == self.pre:
                    self.cues.remove(cue)
                    return cue["ksn"]
        return None


class LogQuerier(Querier):
    """Queries a KEL up to the event of a key state notice"""

    def __init__(self, hby, hab, ksn, **kwa):
        """
        Parameters:
            ksn (dict): key state notice
            See Querier for the others"""
        super().__init__(hby, hab, **kwa)
        self.ksn = ksn

    def query(self):
        """Returns True once the local KEL has the event"""
        pre, sn = self.ksn["i"], int(self.ksn["s"], 16)
        return self.ask(lambda: self.reached(pre, sn), pre=pre)


class SeqNoQuerier(Querier):
    """Queries a KEL up to a sequence number"""

    def __init__(self, hby, hab, pre, sn, fn=None, wits=None, **kwa):
        """
        Parameters:
            pre (str): qb64 of identifier to query
            sn (int): sequence number of event to get
            fn (int|None): first seen number from which to get events
            wits (list|None): witnesses to query, None means those of pre
            See Querier for the others"""
        super().__init__(hby, hab, **kwa)
        self.pre = pre
        self.sn = sn
        self.fn = fn if fn is not None else 0
        self.wits = wits

    def query(self):
        """Returns True once the local KEL has the event"""
        return self.ask(lambda: self.reached(self.pre, self.sn), pre=self.pre,
                        sn=f"{self.sn:x}", fn=f"{self.fn:x}", wits=self.wits)


class AnchorQuerier(Querier):
    """Queries a KEL up to the event with a given seal"""

    def __init__(self, hby, hab, pre, anchor, **kwa):
        """
        Parameters:
            pre (str): qb64 of identifier to query
            anchor (dict): seal
            See Querier for the others"""
        super().__init__(hby, hab, **kwa)
        self.pre = pre
        self.anchor = anchor

    def query(self):
        """Returns True once the local KEL has the seal"""
        return self.ask(self.anchored, pre=self.pre, anchor=self.anchor)

    def anchored(self):
        """Returns True when seal is in local KEL"""
        return (self.pre in self.hby.kevers and
                bool(self.hby.db.fetchLastSealingEventByEventSeal(self.pre, seal=self.anchor)))
