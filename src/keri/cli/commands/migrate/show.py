# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse

from ....help import ogler

from ...common import Parsery, setupHby, closing


logger = ogler.getLogger()


def handler(args):
    """
    Launch KERI database initialization

    Parameters:
        args(Namespace): arguments object from command line
    """
    show(args)


parser = argparse.ArgumentParser(description='Cleans and migrates a database and keystore', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=handler)
parser.add_argument('--temp', '-t', help='create a temporary keystore, used for testing', default=False)
parser.add_argument('--migration', '-m', help='migration name', required=True)

def show(args):
    """ Print when a migration was done """
    with closing(setupHby(name=args.name, base=args.base, bran=args.bran, temp=args.temp)) as hby:
        [(name, dater)] = hby.db.complete(name=args.migration)
        date = dater.datetime.strftime("%Y-%m-%d %H:%M") if dater is not None else "Not Run"
        print(f"{args.migration} -> {date}")
