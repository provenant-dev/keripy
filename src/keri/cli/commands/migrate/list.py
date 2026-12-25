# -*- encoding: utf-8 -*-
"""
keri.kli.commands.migrate.list module

"""
import argparse

from ....help import ogler
from prettytable import PrettyTable

from ...common import Parsery, setupHby, closing


logger = ogler.getLogger()


def handler(args):
    """
    List local LMDB database migrations and their completion status

    Parameters:
        args(Namespace): arguments object from command line
    """
    listMigrations(args)


parser = argparse.ArgumentParser(description='Lists the local LMDB migrations and their completion status', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=handler)
parser.add_argument('--temp', '-t', help='create a temporary keystore, used for testing', default=False)


def listMigrations(args):
    """ Print a table of migrations and when they were done """
    tab = PrettyTable()
    tab.field_names = ["Num", "Name", "Date Completed"]
    tab.align["Name"] = "l"

    with closing(setupHby(name=args.name, base=args.base, bran=args.bran, temp=args.temp)) as hby:
        for idx, (name, dater) in enumerate(hby.db.complete()):
            print(name, dater)
            date = dater.datetime.strftime("%Y-%m-%d %H:%M") if dater is not None else "Not Run"
            tab.add_row((f"{idx + 1}", f"{name}", date))

    print(tab)
