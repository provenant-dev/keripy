# -*- encoding: utf-8 -*-
"""
keri.app.cli.commands module

"""
import argparse

from ...common import existing, Parsery

from ....kering import Vrsn_1_0
from ....app import (Notifier, GroupHab, Multiplexor, MailboxDirector, WitnessInquisitor,
                     StreamPoster, multisigExn)
from ....app.grouping import loadHandlers

from ....core import Parser, Sadder, Kevery
from ....peer import Exchanger, cloneMessage, serializeMessage
from ....vc import ipexAdmitExn
from ....vc.protocoling import loadHandlers as loadHandlersProtocoling
from ....vdr import Regery, Verifier, Tevery


parser = argparse.ArgumentParser(description='Accept a credential being issued or presented in response to an IPEX '
                                             'grant',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to whom the credential was issued',
                    required=True)

parser.add_argument("--said", "-s", help="SAID of the exn grant message to admit", required=True)
parser.add_argument("--message", "-m", help="optional human readable message to "
                                            "send to recipient", required=False, default="")
parser.add_argument("--time", help="timestamp", required=False, default=None)


def handler(args):
    """ Command line handler for accepting a credential granted by way of IPEX """
    admit(name=args.name, alias=args.alias, base=args.base, bran=args.bran, said=args.said,
          message=args.message, timestamp=args.time)


def admit(name, alias, base, bran, said, message, timestamp):
    """ Accept a credential that was granted

    Parameters:
        name (str): name of the keystore
        alias (str): of the local identifier
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        said (str): qb64 SAID of the grant message
        message (str): human readable text to send along
        timestamp (str|None): ISO 8601 datetime of the message. None means now
    """
    hby = existing.setupHby(name=name, base=base, bran=bran)
    rgy = Regery(hby=hby, name=name, base=base)
    with existing.closing(hby, rgy):
        hab = hby.habByName(alias)

        witq = WitnessInquisitor.start(hby=hby).proxy()

        kvy = Kevery(db=hby.db)
        tvy = Tevery(db=hby.db, reger=rgy.reger)
        vry = Verifier(hby=hby, reger=rgy.reger)
        psr = Parser(kvy=kvy, tvy=tvy, vry=vry)

        notifier = Notifier(hby)
        mux = Multiplexor(hby, notifier=notifier)
        exc = Exchanger(hby=hby, handlers=[])
        loadHandlers(exc, mux)
        loadHandlersProtocoling(hby, exc=exc, notifier=notifier)

        MailboxDirector.start(hby=hby,
                              topics=["/receipt", "/multisig", "/replay", "/credential"],
                              exc=exc, kvy=kvy, tvy=tvy, verifier=vry)

        grant, pathed = cloneMessage(hby, said)
        if grant is None:
            raise ValueError(f"exn message said={said} not found")

        route = grant.ked['r']
        if route != "/ipex/grant":
            raise ValueError(f"exn said={said} is not a grant message, route={route}")

        embeds = grant.ked['e']
        acdc = embeds["acdc"]
        issr = acdc['i']

        # Lets get the latest KEL and Registry if needed
        witq.query.defer(src=hab.pre, pre=issr)
        if "ri" in acdc:
            witq.telquery.defer(src=hab.pre, pre=issr, ri=acdc["ri"], i=acdc["d"])

        for label in ("anc", "iss", "acdc"):
            sadder = Sadder(ked=embeds[label])
            psr.parseOne(ims=bytearray(sadder.raw) + pathed[label])

        hby.until(lambda: rgy.reger.saved.get(keys=acdc["d"]))

        recp = grant.ked['i']
        exn, atc = ipexAdmitExn(hab=hab, message=message, grant=grant, dt=timestamp)
        msg = bytearray(exn.raw)
        msg.extend(atc)

        Parser().parseOne(ims=bytes(msg), exc=exc)

        sender = hab
        sendings = []
        if isinstance(hab, GroupHab):
            sender = hab.mhab
            wexn, watc = multisigExn(hab, exn=msg, version=Vrsn_1_0)

            smids = hab.db.signingMembers(pre=hab.pre)
            smids.remove(hab.mhab.pre)

            for part in smids:  # this goes to other participants only as a signaling mechanism
                postman = StreamPoster.start(hby=hby, hab=hab.mhab, recp=part,
                                             topic="multisig").proxy()
                postman.send(serder=wexn, attachment=watc, gvrsn=Vrsn_1_0).get()
                sendings.append(postman.deliver())

            hby.until(lambda: exc.complete(said=exn.said))

        if exc.lead(hab, said=exn.said):
            print(f"Sending admit message to {recp}")
            postman = StreamPoster.start(hby=hby, hab=sender, recp=recp, topic="credential").proxy()

            atc = serializeMessage(hby, exn.said, framed=True)
            del atc[:exn.size]
            postman.send(serder=exn, attachment=atc, gvrsn=exn.gvrsn or exn.pvrsn).get()
            postman.deliver().get()

            print("... admit message sent")

        for sending in sendings:
            sending.get()
