# -*- encoding: utf-8 -*-
"""
keri.kli.commands.migrate.run module

"""
import argparse

from ....help import ogler

from ....kering import DatabaseError

from ...common import Parsery
from ....db import Baser

logger = ogler.getLogger()


def handler(args):
    """
    Launch KERI database migrator

    Parameters:
        args(Namespace): arguments object from command line
    """
    migrate(args)


parser = argparse.ArgumentParser(description='Migrates a database and keystore', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=handler)
parser.add_argument('--temp', '-t', help='create a temporary keystore, used for testing', default=False)


def migrate(args):
    """ Migrate the database of a keystore """
    db = Baser(name=args.name,
               base=args.base,
               temp=args.temp,
               reopen=False)

    try:
        db.reopen()
    except DatabaseError:
        pass

    try:
        print(f"Migrating {args.name}...")
        db.migrate()
        print(f"Finished migrating {args.name}")
    finally:
        db.close()
