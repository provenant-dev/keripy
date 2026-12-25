# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse

from ....help import ogler

from ...common import Parsery, existingHby

from ....app import Notifier


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Display notifications for an identifier', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', default=None)
parser.add_argument("--rid", '-r', help='notification SAID to mark as read', default=None)
parser.add_argument("--all", help="mark all notifications as read", action="store_true")


def handler(args):
    """ Command line method for marking notifications as read

    Parameters:
        args(Namespace): parse args namespace object

    """
    with existingHby(name=args.name, base=args.base, bran=args.bran) as hby:
        mark(hby, rid=args.rid, all=args.all)


def mark(hby, rid, all):
    """ Mark notifications as read

    Parameters:
        hby (Habery): whose notifications to mark
        rid (str|None): qb64 SAID of the notification to mark
        all (bool): True means mark all, after confirmation
    """
    notifier = Notifier(hby=hby)

    if all:
        print()
        print("This command will mark all notifications as read")
        print()
        yn = input("Are you sure you want to continue? [y|N]: ")

        if yn not in ("y", "Y"):
            print("...exiting")
        else:
            for n in notifier.getNotes():
                print(f"marking {n.rid} as read")
                notifier.mar(rid=n.rid)

    elif rid is not None:
        print(f"marking {rid} as read")
        notifier.mar(rid=rid)
    else:
        print("Must specify one of --rid or --all")
