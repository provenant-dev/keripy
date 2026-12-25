# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse

from ...help import ogler

from ..common import Parsery, setupHby, closing


logger = ogler.getLogger()


def handler(args):
    """
    Launch KERI database initialization

    Parameters:
        args(Namespace): arguments object from command line
    """
    clean(args)


parser = argparse.ArgumentParser(description='Cleans and migrates a database and keystore', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=handler)
parser.add_argument('--temp', '-t', help='create a temporary keystore, used for testing', default=False)

def clean(args):
    """ Clear the escrows of a database, migrate it and then rebuild it without what does
    not verify """
    with closing(setupHby(name=args.name, base=args.base, bran=args.bran, temp=args.temp)) as hby:
        print("Clearing escrows...")
        hby.db.clearEscrows()
        print("Finished")

        print("Migrating...")
        hby.db.migrate()
        print("Finished")

    with closing(setupHby(name=args.name, base=args.base, bran=args.bran, temp=args.temp)) as hby:
        print("Database open, performing clean...")
        hby.db.clean()
        print("Finished")
