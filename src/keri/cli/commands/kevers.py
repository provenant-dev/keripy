# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse
import time
import datetime

import sys
from ...help import ogler

from ..common import Parsery, printExternal, existingHby

from ...app import MailboxDirector
from ...core import SerderKERI
from ...help import helping


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Poll events at controller for prefix', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--prefix', help='qb64 identifier prefix to display', required=True)
parser.add_argument("--poll", "-P", help="Poll mailboxes for any events", action="store_true")

parser.add_argument("--verbose", "-V", help="print JSON of all current events", action="store_true")


def handler(args):
    """ Command line handler for printing the key state of an identifier """
    kevers(name=args.name, base=args.base, bran=args.bran, prefix=args.prefix, poll=args.poll,
           verbose=args.verbose)


def kevers(name, base, bran, prefix, poll=False, verbose=False):
    """ Print the key state of an identifier

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        prefix (str): qb64 identifier prefix to print
        poll (bool): True means check mailboxes for events first
        verbose (bool): True means print the events of the identifier too
    """
    with existingHby(name=name, base=base, bran=bran) as hby:
        mbx = MailboxDirector.start(hby=hby,
                                    topics=["/receipt", "/replay", "/multisig", "/credential",
                                            "/delegate", "/challenge", "/oobi"]).proxy()
        # as the original, look only after the escrows have been processed once
        mbx.processEscrows().get()

        if poll:
            end = helping.nowUTC() + datetime.timedelta(seconds=5)
            sys.stdout.write("Checking mailboxes for any events")
            sys.stdout.flush()
            while helping.nowUTC() < end:
                sys.stdout.write(".")
                sys.stdout.flush()
                time.sleep(1.0)
            print("\n")

        if prefix not in hby.kevers:
            print(f"identifier prefix {prefix} is not known locally")
            return

        printExternal(hby, prefix)

        if verbose:
            kever = hby.kevers[prefix]
            print("\nWitnesses:\t")
            for idx, wit in enumerate(kever.wits):
                print(f'\t{idx + 1}. {wit}')
            print()

            cloner = hby.db.clonePreIter(pre=prefix, fn=0)  # create iterator at 0
            for msg in cloner:
                srdr = SerderKERI(raw=msg)
                print(srdr.pretty())
                print()
