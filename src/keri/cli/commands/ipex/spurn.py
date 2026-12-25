# -*- encoding: utf-8 -*-
"""
keri.app.cli.commands module

"""
import argparse
import os

from ...common import Parsery, setupHby, closing

from ....kering import Vrsn_1_0
from ....app import Notifier, StreamPoster, GroupHab, Multiplexor, MailboxDirector, multisigExn
from ....app.grouping import loadHandlers

from ....core import Parser
from ....peer import Exchanger, cloneMessage
from ....vc import Ipex, ipexSpurnExn
from ....vc.protocoling import loadHandlers as loadHandlersProtocoling
from ....vdr import Regery


parser = argparse.ArgumentParser(description='Reject an IPEX apply, offer, agree or grant message', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to whom the credential was issued',
                    required=True)

parser.add_argument("--said", "-s", help="SAID of the exn IPEX message to spurn", required=True)
parser.add_argument("--message", "-m", help="optional human readable message to "
                                            "send to recipient", required=False, default="")


def handler(args):
    """ Command line handler for spurning an IPEX message """
    spurn(name=args.name, alias=args.alias, base=args.base, bran=args.bran, said=args.said,
          message=args.message)


def spurn(name, alias, base, bran, said, message):
    """ Reject an IPEX apply, offer, agree or grant message

    Parameters:
        name (str): name of the keystore
        alias (str): of the local identifier
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        said (str): qb64 SAID of the message to spurn
        message (str): human readable text to send along
    """
    hby = setupHby(name=name, base=base, bran=bran)
    rgy = Regery(hby=hby, name=name, base=base)
    with closing(hby, rgy):
        hab = hby.habByName(alias)

        notifier = Notifier(hby)
        mux = Multiplexor(hby, notifier=notifier)
        exc = Exchanger(hby=hby, handlers=[])
        loadHandlers(exc, mux)
        loadHandlersProtocoling(hby, exc=exc, notifier=notifier)

        MailboxDirector.start(hby=hby,
                              topics=["/receipt", "/multisig", "/replay", "/credential"],
                              exc=exc)

        ipex, _ = cloneMessage(hby, said)
        if ipex is None:
            raise ValueError(f"exn message said={said} not found")

        route = ipex.ked['r']
        verb = os.path.basename(os.path.normpath(route))

        if verb not in (Ipex.apply, Ipex.offer, Ipex.agree, Ipex.grant):
            raise ValueError(f"exn said={said} is not a spurnable message, route={route}")

        recp = ipex.ked['i']
        gvrsn = hab.kever.serder.pvrsn
        exn, atc = ipexSpurnExn(hab=hab, message=message, spurned=ipex, gvrsn=gvrsn)
        msg = bytearray(exn.raw)
        msg.extend(atc)

        Parser().parseOne(ims=bytes(msg), exc=exc)

        saved, _ = cloneMessage(hby, exn.said)
        if saved is None:
            raise ValueError(f"Invalid spurn evt={exn.ked}, not saved")

        sendings = []
        if isinstance(hab, GroupHab):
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
            print("Sending spurn message...")
            postman = StreamPoster.start(hby=hby, hab=hab, recp=recp, topic="credential").proxy()
            postman.send(serder=exn, attachment=atc, gvrsn=gvrsn).get()
            sendings.append(postman.deliver())

        for sending in sendings:
            sending.get()
