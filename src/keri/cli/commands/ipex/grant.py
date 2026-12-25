# -*- encoding: utf-8 -*-
"""
keri.app.cli.commands module

"""
import argparse

from ...common import Parsery, setupHby, closing, contactPrefix

from ....kering import Vrsn_1_0
from ....app import (Notifier, StreamPoster, GroupHab, Multiplexor, MailboxDirector,
                     serialize, multisigExn)
from ....app.grouping import loadHandlers as loadGroupingHandlers

from ....core import coring, parsing, serdering
from ....peer import exchanging

from ....vc import ipexGrantExn
from ....vc.protocoling import loadHandlers as loadProtocolingHandlers

from ....vdr import credentialing


parser = argparse.ArgumentParser(description='Reply to IPEX agree message or initiate an IPEX exchange with a '
                                             'credential issuance or presentation',
                                parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to whom the credential was issued',
                    required=True)

parser.add_argument("--recipient", "-r", help="alias or qb64 identifier prefix of the self.recp of "
                                              "the credential", required=True)
parser.add_argument("--said", "-s", help="SAID of the credential to grant", required=True)
parser.add_argument("--message", "-m", help="optional human readable message to "
                                            "send to recipient", required=False, default="")
parser.add_argument("--time", help="timestamp for the revocation", required=False, default=None)


def handler(args):
    """ Command line handler for granting a credential by way of IPEX """
    grant(name=args.name, alias=args.alias, base=args.base, bran=args.bran, said=args.said,
          recp=args.recipient, message=args.message, timestamp=args.time)


def grant(name, alias, base, bran, said, recp, message, timestamp):
    """ Issue or present a credential to a recipient

    Parameters:
        name (str): name of the keystore
        alias (str): of the local identifier
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        said (str): qb64 SAID of the credential
        recp (str|None): contact alias or qb64 identifier prefix of the recipient. None
            means the issuee of the credential
        message (str): human readable text to send along
        timestamp (str|None): ISO 8601 datetime of the message. None means now
    """
    hby = setupHby(name=name, base=base, bran=bran)
    rgy = credentialing.Regery(hby=hby, name=name, base=base)
    with closing(hby, rgy):
        hab = hby.habByName(alias)

        notifier = Notifier(hby)
        mux = Multiplexor(hby, notifier=notifier)
        exc = exchanging.Exchanger(hby=hby, handlers=[])
        loadGroupingHandlers(exc, mux)
        loadProtocolingHandlers(hby, exc=exc, notifier=notifier)

        MailboxDirector.start(hby=hby,
                              topics=["/receipt", "/multisig", "/replay", "/credential"],
                              exc=exc)

        creder, prefixer, seqner, saider = rgy.reger.cloneCred(said=said)
        if creder is None:
            raise ValueError(f"invalid credential SAID to grant={said}")

        acdc = serialize(creder, prefixer, seqner, saider)

        recp = creder.iseaid if recp is None else contactPrefix(hby, recp)
        if recp is None:
            raise ValueError("unable to find recipient")

        iss = rgy.reger.cloneTvtAt(creder.said)

        iserder = serdering.SerderKERI(raw=bytes(iss))
        seqner = coring.Seqner(sn=iserder.sn)

        serder = hby.db.fetchLastSealingEventByEventSeal(creder.sad['i'],
                                                         seal=dict(i=iserder.pre, s=seqner.snh,
                                                                   d=iserder.said))
        anc = hby.db.cloneEvtMsg(pre=serder.pre, fn=0, dig=serder.said)

        exn, atc = ipexGrantExn(hab=hab, recp=recp, message=message, acdc=acdc, iss=iss, anc=anc,
                                dt=timestamp)
        msg = bytearray(exn.raw)
        msg.extend(atc)

        parsing.Parser(version=Vrsn_1_0).parseOne(ims=bytes(msg), exc=exc)

        sender = hab
        sendings = []
        if isinstance(hab, GroupHab):
            sender = hab.mhab
            wexn, watc = multisigExn(hab, exn=msg, version=Vrsn_1_0)

            smids = hab.db.signingMembers(pre=hab.pre)
            smids.remove(hab.mhab.pre)

            for part in smids:  # this goes to other participants
                postman = StreamPoster.start(hby=hby, hab=hab.mhab, recp=part,
                                             topic="multisig").proxy()
                postman.send(serder=wexn, attachment=watc, gvrsn=Vrsn_1_0).get()
                sendings.append(postman.deliver())

            hby.until(lambda: exc.complete(said=exn.said))

        if exc.lead(hab, said=exn.said):
            print(f"Sending message {exn.said} to {recp}")
            postman = StreamPoster(hby=hby, hab=sender, recp=recp, topic="credential")

            sources = rgy.reger.sources(hby.db, creder)
            credentialing.sendArtifacts(hby, rgy.reger, postman, creder, recp)
            for source, atc in sources:
                credentialing.sendArtifacts(hby, rgy.reger, postman, source, recp)
                postman.send(serder=source, attachment=atc, gvrsn=source.pvrsn)

            atc = exchanging.serializeMessage(hby, exn.said, framed=True)
            del atc[:exn.size]
            postman.send(serder=exn, attachment=atc, gvrsn=Vrsn_1_0)
            postman.deliver()

            print("... grant message sent")

        for sending in sendings:
            sending.get()
