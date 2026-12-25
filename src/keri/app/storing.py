# -*- encoding: utf-8 -*-
"""
keri.app.storing module
"""

import threading

from ..acting import Actor, owned
from ..help import ogler
from ordered_set import OrderedSet as oset

from .forwarding import Poster

from ..core import SerderKERI, MtrDex, Diger, Prefixer
from ..db import LMDBer, OnSuber, Suber

logger = ogler.getLogger()


class Mailboxer(LMDBer):
    """
    Mailboxer stores exn messages in order and provider iterator access at an index."""
    TailDirPath = "keri/mbx"
    AltTailDirPath = ".keri/mbx"
    TempPrefix = "keri_mbx_"

    def __init__(self, name="mbx", headDirPath=None, reopen=True, **kwa):
        """

        Parameters:
            headDirPath:
            perm:
            reopen:
            kwa:

        Mailboxer uses two dbs for mailbox messages these are .tpcs and .msgs.
        The message index is in .tpcs (topics).
        Each .tpcs index key consists of topic.on where topic is bytes
        identifier or prefix/topic for message and on is serialized
        ordinal number to orders the appearance of a topic message.
        Each .tpcs val is the digest of the message.
        The message itself is stored in .msgs where the key is the msg digest
        and the value is the serialized messag itself.
        Multiple messages can share the same topic but with a different ordinal."""
        self.tpcs = None
        self.msgs = None
        self._fresh = threading.Condition()
        super(Mailboxer, self).__init__(name=name, headDirPath=headDirPath, reopen=reopen, **kwa)

    def reopen(self, **kwa):
        """

        :param kwa:
        :return:"""
        super(Mailboxer, self).reopen(**kwa)
        self.tpcs = OnSuber(db=self, subkey='tpcs.')
        self.msgs = Suber(db=self, subkey='msgs.')  # key states

        return self.env

    @owned
    def delTopic(self, key, on=0):
        """Removes topic index from .tpcs without deleting message from .msgs

        Returns:
            result (boo): True if full key consisting of key and serialized on
                exists in database so removed. False otherwise (not removed)."""
        return self.tpcs.rem(keys=key, on=on)

    @owned
    def appendToTopic(self, topic, val):
        """Appends val to end of db entries with same topic but with on
        incremented by 1 relative to last preexisting entry at topic.

        Returns:
            on (int): order number int, on, of appended entry.
                Computes on as next on after last entry.

        Parameters:
            topic (bytes):  topic identifier for message
            val (bytes): msg digest"""
        return self.tpcs.append(key=topic, val=val)


    def getTopicMsgs(self, topic, fn=0):
        """
        Returns:
            msgs (Iterable[bytes]): belonging to topic indices with same topic but all
                on >= fn i.e. all topic.on beginning with fn

            Parameters:
                topic (Option(bytes|str)): key prefix combined with serialized on
                    to form full actual key.  When key is empty then retrieves
                    whole database.
            fn (int): starting index ordinal number used with onKey(pre,on)
                to form key at at which to initiate retrieval"""
        msgs = []
        for keys, on, dig in self.tpcs.getAllItemIter(keys=topic, on=fn):
            if msg := self.msgs.get(keys=dig):
                msgs.append(msg.encode())  # want bytes not str
        return msgs


    @owned
    def storeMsg(self, topic, msg):
        """
        Add exn event to mailbox topic and on that is 1 greater than last msg
        at topic.

        Returns:
            result (bool): True if msg successfully stored and indexed at topic
                False otherwise

        Parameters:
            topic (str | bytes):  topic (Option(bytes|str)): key prefix combined
                with serialized on to form full actual key.
            msg (bytes): serialized message"""
        if hasattr(msg, "encode"):
            msg = msg.encode("utf-8")

        digb = Diger(ser=msg, code=MtrDex.Blake3_256).qb64b
        on = self.tpcs.append(keys=topic, val=digb)
        result = self.msgs.pin(keys=digb, val=msg)
        with self._fresh:
            self._fresh.notify_all()
        return result

    def rest(self, timeout):
        """Wait until a message is stored but at most timeout seconds

        Parameters:
            timeout (float): seconds"""
        with self._fresh:
            self._fresh.wait(timeout)


    def cloneTopicIter(self, topic, fn=0):
        """
        Returns:
            triple (Iterator[(on, topic, msg)]): iterator of messages at topic
            beginning with ordinal fn.

        topic (Option(bytes|str)): key prefix combined with serialized on
            to form full actual key. When key is empty then retrieves
            whole database.
        fn (int): starting index ordinal number used with onKey(pre,on)
            to form key at at which to initiate retrieval



        ToDo looks like misuse of IoSet this should not be IoSet but simply
        Ordinal Numbered db.  since should not be using hidden ion has not
        hidden."""
        for keys, on, dig in self.tpcs.getAllItemIter(keys=topic, on=fn):
            if msg := self.msgs.get(keys=dig):
                yield (on, topic, msg.encode("utf-8"))



class Respondant(Actor):
    """
    Respondant takes response messages from inbound 'exn' messages and
    routes them to the appropriate mailbox.  If destination has witnesses, send response to
    one of the (randomly selected) witnesses.  Otherwise store the response in the recipients
    mailbox locally."""

    def __init__(self, hby, mbx=None, aids=None):
        """
        Creates Respondant that uses local environment to find the destination KEL and stores
        peer to peer messages in mbx, the mailboxer

        Parameters:
            hby (Habery):  local environment
            mbx (Mailboxer): storage for local messages
            aids (list|None): prefixes of controllers to receipt. None means any"""
        super().__init__(db=hby.db)
        self.hby = hby
        self.aids = aids
        self.mbx = mbx if mbx is not None else Mailboxer(name=self.hby.name)
        if self.mbx.scribe is None:
            self.mbx.master = hby.db

    @property
    def postman(self):
        """Proxy of Poster that sends the responses"""
        return self.child(Poster, hby=self.hby, mbx=self.mbx)

    def reply(self, src, dest, rep, topic):
        """Sends an `exn` message in reply. If the recipient has witnesses, sends it to
        one of them, otherwise stores it in the local mailbox.

        Parameters:
            src (str): qb64 of local sender
            dest (str): qb64 of recipient
            rep (SerderKERI): exn message
            topic (str): of the recipient's mailbox"""
        if dest not in self.hby.kevers:
            logger.error("unable to reply, dest {} not found".format(dest))
            return

        senderHab = self.hby.habs[src]
        forwardHab = senderHab.mhab if senderHab.mhab else senderHab

        # sign the exn to get the signature
        eattach = senderHab.endorse(rep, last=False, framed=True)
        del eattach[:rep.size]
        logger.info("Sending exn on %s from %s to %s", topic, src, dest)
        logger.debug("xn body=\n%s\n", rep.pretty())
        self.postman.send.defer(dest, topic=topic, serder=rep, hab=forwardHab, attachment=eattach)

    def cue(self, cue):
        """Handles a cue of a Kevery, Revery, Tevery or Exchanger that calls for a
        response to a remote:

            receipt: receipt event for which a local identifier is a witness
            replay: send messages in response to a query
            reply: send reply message in response to a query

        Parameters:
            cue (dict): other kinds are ignored"""
        match cue["kin"]:
            case "receipt":  # cue to receipt a received event from other pre
                serder = cue["serder"]  # Serder of received event for other pre
                cuedPrefixer = Prefixer(qb64=serder.ked["i"])

                # If respondant configured with list of acceptable AIDs to witness for, check it here
                if self.aids is not None and cuedPrefixer.qb64 not in self.aids:
                    return

                if cuedPrefixer.qb64 in self.hby.kevers:
                    kever = self.hby.kevers[cuedPrefixer.qb64]
                    owits = oset(kever.wits)
                    if match := owits.intersection(self.hby.prefixes):
                        hab = self.hby.habByPre(match.pop())
                        if hab is None:
                            return

                        raw = hab.receipt(serder, framed=True,
                                          version=serder.pvrsn,
                                          kind=serder.kind,
                                          gvrsn=serder.pvrsn)
                        rserder = SerderKERI(raw=raw)
                        del raw[:rserder.size]
                        self.postman.send.defer(serder.pre, topic="receipt", serder=rserder,
                                                hab=hab, attachment=raw)

            case "replay":
                dest = cue["dest"]
                hab = self.hby.habByPre(cue["src"])
                if hab is None or dest not in self.hby.kevers:
                    return

                for msg in cue["msgs"]:
                    raw = bytearray(msg)
                    serder = SerderKERI(raw=raw)
                    del raw[:serder.size]
                    self.postman.send.defer(dest, topic="replay", serder=serder, hab=hab, attachment=raw)

            case "reply":
                serder = cue["serder"]
                dest = cue["dest"]
                hab = self.hby.habByPre(cue["src"])
                if hab is None or dest not in self.hby.kevers:
                    return

                atc = hab.endorse(serder, framed=False, gvrsn=serder.pvrsn)
                del atc[:serder.size]
                self.postman.send.defer(hab=hab, dest=dest, topic="reply", serder=serder, attachment=atc)
