# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse
import json

from ....help import ogler

from ...common import Parsery, existingHby

from ....app import Notifier


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Display notifications for an identifier',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', default=None)
parser.add_argument("--verbose", "-V", help="print JSON of all current events", action="store_true")


def handler(args):
    """ Command line method for listing notifications

    Parameters:
        args(Namespace): parse args namespace object

    """
    with existingHby(name=args.name, base=args.base, bran=args.bran) as hby:
        listNotes(hby, verbose=args.verbose)


def listNotes(hby, verbose=False):
    """ Wait until there is a notification and then print all of them

    Parameters:
        hby (Habery): whose notifications to list
        verbose (bool): True means print each notification in full
    """
    notifier = Notifier(hby=hby)

    print("Waiting for notifications...")
    hby.until(lambda: notifier.noter.notes.cnt() > 0)

    for keys, notice in notifier.noter.notes.getTopItemIter():
        if verbose:
            print(keys)
            print(json.dumps(notice.pad, indent=4))
        else:
            print(keys, notice.attrs.get('r', 'no route'))
