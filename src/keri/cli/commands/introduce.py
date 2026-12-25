# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse

from ..common import Parsery, contactPrefix, delivered, existingHab

from ...core import SerderKERI
from ...app import Organizer, Poster


parser = argparse.ArgumentParser(description='Send an rpy /introduce message to recipient with OOBI',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: introduce(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument('--recipient', help='alias or contact to send the introduction to', required=True)
parser.add_argument('--introducee', help='alias or contact of the OOBI to send', required=True)
parser.add_argument("--role", "-r", help="role of oobi to send", required=True)


def introduce(args):
    """ Command line handler for sending an OOBI of one identifier to another """
    sendIntroduction(name=args.name, base=args.base, alias=args.alias, bran=args.bran,
                     introducee=args.introducee, recipient=args.recipient, role=args.role)


def sendIntroduction(name, base, bran, alias, introducee, recipient, role):
    """ Send an introduction with the OOBI of introducee to recipient

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        alias (str): of the local identifier that sends
        introducee (str): local or contact alias, or qb64 identifier prefix, to introduce
        recipient (str): contact alias or qb64 identifier prefix to introduce to
        role (str): of the OOBI to send
    """
    with existingHab(name=name, alias=alias, base=base, bran=bran) as (hby, hab):
        postman = Poster.start(hby=hby).proxy()

        recp = contactPrefix(hby, recipient)

        if (ihab := hby.habByName(introducee)) is not None:
            pre = ihab.pre
        elif introducee in hby.habs or introducee in hby.kevers:
            pre = introducee
        else:
            results = Organizer(hby=hby).findExact("alias", introducee)
            if len(results) != 1:
                raise ValueError(f"invalid introducee {introducee}")
            pre = results[0]['id']

        oobi = None
        for (key,), obr in hby.db.roobi.getTopItemIter():
            if obr.cid == pre and obr.role == role:
                oobi = key

        if oobi is None:
            raise ValueError(f"Unable to find OOBI with role {role} for {pre}")

        msg = hab.reply(route="/introduce", data=dict(
            cid=hab.pre,
            oobi=oobi
        ))
        serder = SerderKERI(raw=msg)
        atc = msg[serder.size:]

        delivered(postman.send(src=hab.pre, dest=recp, topic="credential", serder=serder,
                               attachment=atc))

        print(f"Introduction with OOBI {oobi} sent for {introducee} sent to {recipient}")
