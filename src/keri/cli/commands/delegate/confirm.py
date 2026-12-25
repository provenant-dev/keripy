# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands.delegate module

"""
import argparse
import time
from ordered_set import OrderedSet as oset

from ....help import ogler

from ...common import setupHby, Parsery, parseVersion, closing, flush, propose, witnessCodes

from ....app import (GroupHab, MailboxDirector, WitnessInquisitor, WitnessReceiptor,
                     Counselor, Multiplexor, Notifier, Poster, grouping, delegating)
from ....kering import Ilks, Kinds, Vrsn_1_0

from ....core import Number, Diger, Saider, Prefixer, SerderKERI, NumDex
from ....peer import Exchanger
from ....acting import Poll


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Confirm success delegate event (icp or rot) and gather and '
                                             'propagate witness receipts.',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: confirm(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument("--interact", "-i", help="anchor the delegation approval in an interaction event.  "
                                             "Default is to use a rotation event.", action="store_true")
parser.add_argument("--auto", "-Y", help="auto approve any delegation request non-interactively", action="store_true")
parser.add_argument("--authenticate", '-z', help="Prompt the controller for authentication codes for each witness",
                    action='store_true')
parser.add_argument('--code', help='<Witness AID>:<code> formatted witness auth codes.  Can appear multiple times',
                    default=[], action="append", required=False)
parser.add_argument('--code-time', help='Time the witness codes were captured.', default=None, required=False)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the delegation approval event, such as 1.0 or 2.0')


def confirm(args):
    """ Command line handler for approving the event of a delegated identifier

    Parameters:
        args(Namespace): parsed arguements namespace object

    """
    with closing(setupHby(name=args.name, base=args.base, bran=args.bran,
                          version=args.version)) as hby:
        Confirmer(hby, interact=args.interact, auto=args.auto, authenticate=args.authenticate,
                  codes=args.code, codeTime=args.code_time, version=args.version).confirm()


class Confirmer:
    """ Waits for the event of a delegated identifier and anchors it when approved """

    def __init__(self, hby, interact=False, auto=False, authenticate=False, codes=None,
                 codeTime=None, version=None):
        """ Start the actors that take part

        Parameters:
            hby (Habery): with the delegator
            interact (bool): True means anchor in an interaction instead of a rotation event
            auto (bool): True means approve without asking
            authenticate (bool): True means send an authentication code to each witness
            codes (list|None): codes of the form witness:code. Asks for those of others
            codeTime (str|None): ISO 8601 datetime of codes. None means now
            version (Versionage|None): protocol version of messages
        """
        self.hby = hby
        self.interact = interact
        self.auto = auto
        self.authenticate = authenticate
        self.codes = codes if codes is not None else []
        self.codeTime = codeTime
        self.eventKwargs = dict(version=version, gvrsn=version) if version is not None else {}
        self.queryKwargs = dict(self.eventKwargs, kind=Kinds.json) if version is not None else {}

        self.witq = WitnessInquisitor.start(hby=hby).proxy()
        self.postman = Poster.start(hby=hby, version=version, kind=Kinds.json).proxy()
        self.counselor = Counselor.start(hby=hby, version=version, kind=Kinds.json).proxy()
        notifier = Notifier(hby=hby)
        self.mux = Multiplexor(hby=hby, notifier=notifier)
        exc = Exchanger(hby=hby, handlers=[])
        delegating.loadHandlers(hby=hby, exc=exc, notifier=notifier)
        grouping.loadHandlers(exc=exc, mux=self.mux)
        MailboxDirector.start(hby=hby, topics=['/receipt', '/multisig', '/replay', '/delegate'],
                              exc=exc, **dict(self.eventKwargs, kind=Kinds.json))

    def _addAuthorizerSeal(self, pre, edig, anchorSn, anchorSaid):
        """Save the authorizer (delegator) event seal of the anchoring IXN event for an approved delegation."""
        edig = edig.encode("utf-8")
        sner = Number(num=anchorSn, code=NumDex.Huge)
        diger = Diger(qb64=anchorSaid)
        self.hby.db.aess.pin(keys=(pre, edig), val=(sner, diger))

    def _processEvent(self, pre, edig, eserder, anchorSn, anchorSaid):
        """Process the DIP or DRT event so it appears in the delegator's hby.kevers."""
        committed = self.hby.db.kels.getLast(keys=pre, on=eserder.sn)
        if committed == eserder.said:
            return

        edig = edig.encode("utf-8")
        sigers = self.hby.db.sigs.get(keys=(pre, edig))
        wigers = self.hby.db.wigs.get(keys=(pre, edig))
        sner = Number(num=anchorSn, code=NumDex.Huge)
        saider = Saider(qb64=anchorSaid)
        self.hby.kvy.processEvent(serder=eserder, sigers=sigers, wigers=wigers, delsner=sner,
                                      delsger=saider, local=True)

    def confirm(self):
        """ Wait until an event has been approved, anchored and committed """
        while True:
            for pre, sn, edig in self.hby.until(self.escrowed):
                if self.consider(pre, sn, edig):
                    return
            time.sleep(Poll)

    def consider(self, pre, sn, edig):
        """ Ask to approve one escrowed event and if so anchor it

        Parameters:
            pre (str): qb64 identifier prefix of the delegate
            sn (int): sequence number of the event
            edig (str): qb64 digest of the event

        Returns:
            bool: True when the event has been committed
        """
        if (eserder := self.hby.db.evts.get(keys=(pre, edig))) is None:
            return False

        ilk = eserder.sad["t"]
        if ilk in (Ilks.dip,):
            typ = "inception"
            delpre = eserder.sad["di"]

        elif ilk in (Ilks.drt,):
            typ = "rotation"
            delpre = self.hby.kevers[eserder.pre].delpre

        else:
            return False

        if delpre not in self.hby.prefixes:
            return False

        hab = self.hby.habs[delpre]

        if self.auto:
            approve = True
        else:
            yn = input(f"Delegation {typ} request from {eserder.pre}.\nAccept [Y|n]? ")
            approve = yn in ('', 'y', 'Y')

        if not approve:
            return False

        anchor = dict(i=eserder.ked["i"], s=eserder.snh, d=eserder.said)
        if isinstance(hab, GroupHab):
            if not self.interact:
                print("Confirm does not support rotation for delegation approval with group multisig")
                return False

            anchorSn, anchorSaid = self.anchorGroup(hab, anchor)
        else:
            anchorSn, anchorSaid = self.anchorSingle(hab, anchor)
            print(f'Delegator Prefix  {hab.pre}')
            print(f'\tDelegate {eserder.pre} {typ} Anchored at Seq. No.  {hab.kever.sner.num}')
            self.settle(hab, eserder)

        print(f"Delegate {eserder.pre} {typ} event committed.")

        # TODO: once both delegables and misfit escrows are automated then refactor
        #   the following direct removal to instead rely on normal escrow processing.
        self.hby.db.delegables.rem(keys=(pre, sn), val=edig)
        self._addAuthorizerSeal(pre, edig, anchorSn=anchorSn, anchorSaid=anchorSaid)
        self._processEvent(pre=pre, edig=edig, eserder=eserder, anchorSn=anchorSn,
                           anchorSaid=anchorSaid)
        return True

    def anchorGroup(self, hab, anchor):
        """ Anchor in an interaction event of a group delegator and wait for the other members

        Parameters:
            hab (GroupHab): of the delegator
            anchor (dict): seal

        Returns:
            tuple[int, str]: sequence number and qb64 SAID of the anchoring event
        """
        def step():
            # one step, so that no proposal of another member gets in between
            msg = hab.interact(data=[anchor], **self.eventKwargs)

            serder = SerderKERI(raw=msg)
            exn, atc = grouping.multisigInteractExn(ghab=hab, aids=hab.smids, ixn=bytearray(msg),
                                                    version=Vrsn_1_0, kind=Kinds.json)
            propose(self.mux, exn, atc)
            return serder, exn, atc

        serder, exn, atc = self.hby.scribe.perform(step)

        others = list(oset(hab.smids + (hab.rmids or [])))
        others.remove(hab.mhab.pre)
        # send notification to other participants as a signalling mechanism
        sendings = [self.postman.send(src=hab.mhab.pre, dest=recpt, topic="multisig", serder=exn,
                                      attachment=atc) for recpt in others]

        prefixer = Prefixer(qb64=hab.pre)
        number = Number(num=serder.sn, code=NumDex.Huge)
        diger = Diger(qb64b=serder.saidb)
        self.counselor.counsel(ghab=hab, prefixer=prefixer, number=number, diger=diger).get()
        self.hby.until(lambda: self.hby.db.cgms.get(keys=(prefixer.qb64, number.qb64)))
        flush(*sendings)

        return serder.sn, serder.said

    def anchorSingle(self, hab, anchor):
        """ Anchor in an event of a delegator and wait for its witness receipts

        Parameters:
            hab (Hab): of the delegator
            anchor (dict): seal

        Returns:
            tuple[int, str]: sequence number and qb64 SAID of the anchoring event
        """
        if self.interact:
            hab.interact(data=[anchor], framed=True, **self.eventKwargs)
        else:
            hab.rotate(data=[anchor], framed=True, **self.eventKwargs)

        auths = witnessCodes(hab.kever.wits, self.codes, self.codeTime) if self.authenticate else {}

        if hab.kever.wits:
            WitnessReceiptor.start(hby=self.hby, auths=auths).proxy().receipt(
                hab.pre, sn=hab.kever.sn).get()

        return hab.kever.sn, hab.kever.serder.said

    def settle(self, hab, eserder):
        """ Query until the event of the delegate is fully committed

        Parameters:
            hab (Hab): of the delegator
            eserder (SerderKERI): event of the delegate
        """
        kevers = self.hby.kevers
        kwa = dict(self.queryKwargs)
        if eserder.pre not in kevers:  # must be an inception event
            kwa["wits"] = [werfer.qb64 for werfer in eserder.berfers]

        self.witq.query(src=hab.pre, pre=eserder.pre, sn=eserder.sn, **kwa).get()
        self.hby.until(lambda: eserder.pre in kevers and kevers[eserder.pre].sn >= eserder.sn)
    def escrowed(self):
        """ Returns list of (pre, sn, edig) of each event that awaits approval """
        esc = []
        for (pre, sn), edig in self.hby.db.delegables.getTopItemIter():
            esc.append((pre, sn, edig))
        return esc
