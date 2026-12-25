# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse

from ....help import ogler

from ...common import Parsery, printIdentifier, existingHby

from ....app import Receiptor, WitnessReceiptor, MailboxDirector
from ....help import helping


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Submit current event to witnesses for receipting', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument("--config", "-c", help="directory override for configuration data")

# Authentication for keystore
parser.add_argument('--aeid', help='qualified base64 of non-transferable identifier prefix for  authentication '
                                   'and encryption of secrets in keystore', default=None)
parser.add_argument('--force', action="store_true", required=False,
                    help='True means to send witnesses all receipts even if we have a full complement of receipts for '
                         'the current event')
parser.add_argument("--receipt-endpoint", help="Attempt to connect to witness receipt endpoint for witness receipts.",
                    dest="endpoint", action='store_true')
parser.add_argument("--authenticate", '-z', help="Prompt the controller for authentication codes for each witness",
                    action='store_true')


def handler(args):
    """
    Submit KERI identifier prefix to its witnesses for receipts.

    Parameters:
        args(Namespace): arguments object from command line
    """
    submit(name=args.name, base=args.base, alias=args.alias, bran=args.bran, force=args.force,
           endpoint=args.endpoint, authenticate=args.authenticate)


def submit(name, base, alias, bran, force, endpoint=False, authenticate=False):
    """ Submit the latest event of an identifier to its witnesses and wait for receipts

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        alias (str): of the identifier
        bran (str): passcode of the keystore
        force (bool): True means send all receipts to witnesses even when complete
        endpoint (bool): True means use the receipts endpoint of witnesses
        authenticate (bool): True means ask for an authentication code per witness
    """
    with existingHby(name=name, base=base, bran=bran) as hby:
        MailboxDirector.start(hby=hby, topics=['/receipt', "/replay", "/reply"])

        hab = hby.habByName(name=alias)
        auths = {}
        if authenticate:
            for wit in hab.kever.wits:
                code = input(f"Entire code for {wit}: ")
                auths[wit] = f"{code}#{helping.nowIso8601()}"

        if endpoint:
            receiptor = Receiptor.start(hby=hby).proxy()
            receiptor.receipt(hab.pre, sn=hab.kever.sn, auths=auths).get()

        elif hab.kever.wits:
            print("Waiting for witness receipts...")
            receiptor = WitnessReceiptor.start(hby=hby, force=force, auths=auths).proxy()
            receiptor.receipt(hab.pre).get()

        printIdentifier(hby, hab.pre)
