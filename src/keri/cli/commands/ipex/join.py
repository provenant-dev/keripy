# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands.ipex module

Join multisig ipex messages
"""
import argparse

from ....help import ogler

from ...common import setupHby, parseVersion, closing, delivered

from .... import Vrsn_1_0
from ....app import (MailboxDirector, Notifier, Multiplexor, Organizer, Counselor, Poster,
                     multisigExn)
from ....app.grouping import loadHandlers

from ....core import Parser, Revery, SerderKERI, Sadder
from ....peer import Exchanger, cloneMessage, serializeMessage
from ....vdr import Verifier, Regery, Registrar, Credentialer


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Join group multisig ipex events')
parser.set_defaults(handler=lambda args: join(args))
parser.add_argument("--auto", "-Y", help="auto approve any delegation request non-interactively", action="store_true")
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the interaction event, such as 1.0 or 2.0')

def join(args):
    """  Wait for and provide interactive confirmation of IPEX messages proposed to a group

    Parameters:
        args(Namespace): parsed arguements namespace object

    """
    hby = setupHby(name=args.name, base=args.base, bran=args.bran, version=args.version)
    rgy = Regery(hby=hby, name=args.name, base=args.base)
    with closing(hby, rgy):
        Joiner(hby, rgy, auto=args.auto, version=args.version).join()


class Joiner:
    """  Prompts user for each proposed IPEX message of a group and takes part in those
    that the user approves

    """

    def __init__(self, hby, rgy, auto=False, version=None):
        """ Start the actors that take part

        Parameters:
            hby (Habery): with the local member
            rgy (Regery): for credentials
            auto (bool): True means approve without asking
            version (Versionage|None): protocol version of messages

        """
        self.hby = hby
        self.rgy = rgy
        self.auto = auto

        self.org = Organizer(hby=hby)
        self.notifier = Notifier(hby=hby)
        self.exc = Exchanger(hby=hby, handlers=[])
        verifier = Verifier(hby=hby, reger=rgy.reger)
        rvy = Revery(db=hby.db, lax=True)
        hby.kvy.registerReplyRoutes(rvy.rtr)
        self.psr = Parser(kvy=hby.kvy, tvy=rgy.tvy, rvy=rvy, vry=verifier, exc=self.exc,
                          version=version)

        mux = Multiplexor(hby=hby, notifier=self.notifier)
        loadHandlers(exc=self.exc, mux=mux)
        counselor = Counselor.start(hby=hby).proxy()
        registrar = Registrar.start(hby=hby, rgy=rgy, counselor=counselor).proxy()
        Credentialer.start(hby=hby, rgy=rgy, registrar=registrar, verifier=verifier)
        MailboxDirector.start(hby=hby, exc=self.exc,
                              topics=['/receipt', '/multisig', '/replay', '/delegate'])
        self.postman = Poster.start(hby=hby, version=version).proxy()

    def proposals(self):
        """ Returns list of (keys, exn, pathed) of each IPEX message proposed so far """
        found = []
        for keys, notice in self.notifier.noter.notes.getTopItemIter():
            attrs = notice.attrs
            if attrs['r'] == '/multisig/exn':
                exn, pathed = cloneMessage(self.hby, said=attrs["d"])
                if exn.ked['e']['exn']['r'].startswith("/ipex"):
                    found.append((keys, exn, pathed))
        return found

    def join(self):
        """ Wait for proposals and handle those that there are then """
        print("Waiting for group ipex events...")

        for keys, exn, pathed in self.hby.until(self.proposals):
            if self.ipex(exn, pathed):
                self.notifier.noter.notes.rem(keys=keys)

            else:
                delete = input(f"\nDelete event [Y|n]? ")
                if delete in ("Y", "y"):
                    self.notifier.noter.notes.rem(keys=keys)

    def ipex(self, exn, pathed):
        """  Handle exn messages for ipex

        Parameters:
            exn (SerderKERI): exn message
            pathed (dict): pathed attachments dict

        Returns:
            bool: True when the IPEX message is approved and processed,
                otherwise False
            """
        embeds = exn.ked['e']
        sender = exn.ked['i']

        contact = self.org.get(sender)
        senderAlias = contact['alias']

        eexn = embeds['exn']

        route = eexn['r']

        group = eexn["i"]
        hab = self.hby.habs[group] if group in self.hby.habs else None
        if hab is None:
            raise ValueError(f"message sender not a valid AID={group}")

        print()
        print(f"Group IPEX Message proposal (from {senderAlias}):")
        print(f"    Message Type: {eexn['r']}")
        print(f"    Message SAID: {eexn['d']}")
        print(f"    Sending From: {hab.name} ({hab.pre})")

        match route:
            case "/ipex/admit":
                recp = self.getAdmitRecp(eexn)
            case "/ipex/agree":
                recp = self.getAgreeRecp(eexn)
            case "/ipex/apply":
                recp = self.getApplyRecp(eexn)
            case "/ipex/grant":
                recp = self.getGrantRecp(eexn)
            case "/ipex/offer":
                recp = self.getOfferRecp(eexn)
            case "/ipex/spurn":
                recp = self.getSpurnRecp(eexn)
            case _:
                return False

        contact = self.org.get(recp)
        if contact is not None and "alias" in contact:
            print(f"    Sending To: {contact['alias']} ({recp})")
        else:
            print(f"    Sending To: Unknown AID ({recp})")

        if self.auto:
            approve = True
        else:
            yn = input(f"\nApprove [Y|n]? ")
            approve = yn in ('', 'y', 'Y')

        if approve:
            eserder = SerderKERI(sad=eexn)
            anc = bytearray(eserder.raw) + pathed["exn"]
            self.psr.parseOne(ims=bytes(anc))

            msg = hab.endorse(serder=eserder, last=False, framed=True)
            msg = msg + pathed["exn"]
            self.psr.parseOne(ims=bytes(msg))

            smids = hab.db.signingMembers(pre=hab.pre)
            smids.remove(hab.mhab.pre)

            rexn, atc = multisigExn(ghab=hab, exn=msg, version=Vrsn_1_0)
            # this goes to other participants only as a signaling mechanism
            delivered(*[self.postman.send(src=hab.mhab.pre, dest=smid, topic="multisig",
                                          serder=rexn, attachment=atc) for smid in smids])

            # MailboxDirector processes the escrows of exc
            self.hby.until(lambda: self.exc.complete(said=eserder.said))

            if self.exc.lead(hab, said=exn.said):
                print(f"Sending message {eserder.said} to {recp}")
                atc = serializeMessage(self.hby, eserder.said, framed=True)
                del atc[:eserder.size]
                delivered(self.postman.send(src=hab.mhab.pre, dest=recp, topic="credential",
                                            serder=eserder, attachment=atc))

                print("... ipex message sent")
                return True

            return True
        return False

    def getAdmitRecp(self, exn):
        grant, pathed = cloneMessage(self.hby, exn['p'])
        if grant is None:
            raise ValueError(f"exn message said={exn['p']} not found")

        embeds = grant.ked['e']
        acdc = embeds["acdc"]
        for label in ("anc", "iss", "acdc"):
            ked = embeds[label]
            sadder = Sadder(ked=ked)
            ims = bytearray(sadder.raw) + pathed[label]
            self.psr.parseOne(ims=ims)

        said = acdc["d"]
        self.hby.until(lambda: self.rgy.reger.saved.get(keys=said))

        return acdc['i']

    def getAgreeRecp(self, exn):
        pass

    def getApplyRecp(self, exn):
        return exn['a']['i']

    def getGrantRecp(self, exn):
        return exn['a']['i']

    def getOfferRecp(self, exn):
        pass

    def getSpurnRecp(self, exn):
        pass
