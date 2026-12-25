# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands.escrow module

"""
import argparse

from ....help import ogler

from ...common import existingHby, Parsery


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Clear escrows', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--force', action="store_true", required=False,
                    help='True means perform clear without prompting the user')


def handler(args):
    if not args.force:
        print()
        print("This command will clear all escrows and is not reversible.")
        print()
        yn = input("Are you sure you want to continue? [y|N]: ")

        if yn not in ("y", "Y"):
            print("...exiting")
            return

    clear(args)


def clear(args):
    """ Command line clear handler
    """
    name = args.name
    base = args.base
    bran = args.bran

    with existingHby(name=name, base=base, bran=bran) as hby:
        hby.db.clearEscrows()
