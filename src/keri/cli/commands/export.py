# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse
import sys

from ...help import ogler

from ..common import Parsery, existingHab



logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Export key events in CESR stream format', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: export(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to whom the credential was issued',
                    required=True)
parser.add_argument("--files", help="export artifacts to individual files keyed off of AIDs or SAIDS, default is "
                                    "stdout", action="store_true")
parser.add_argument("--ends", help="export service end points", action="store_true")


def export(args):
    """ Command line handler for exporting the KEL of an identifier """
    with existingHab(name=args.name, alias=args.alias, base=args.base, bran=args.bran) as (_, hab):
        exportKEL(hab, files=args.files)
        if args.ends:
            exportEnds(hab, files=args.files)
        sys.stdout.flush()


def exportKEL(hab, files):
    """ Write the KEL of hab to stdout, or to a file

    Parameters:
        hab (Hab): whose KEL to export
        files (bool): True means write to file named after the identifier prefix
    """
    msgs = hab.db.clonePreIter(pre=hab.pre)
    if files:
        with open(f"{hab.pre}-kel.cesr", "w") as f:
            for msg in msgs:
                f.write(msg.decode("utf-8"))
    else:
        for msg in msgs:
            sys.stdout.write(msg.decode("utf-8"))


def exportEnds(hab, files):
    """ Write the endpoint records of hab to stdout, or to a file

    Parameters:
        hab (Hab): whose endpoint records to export
        files (bool): True means write to file named after the identifier prefix
    """
    msgs = hab.replyToOobi(aid=hab.pre, role="controller")
    if files:
        with open(f"{hab.pre}-ends.cesr", "w") as f:
            f.write(msgs.decode("utf-8"))
    else:
        sys.stdout.write(msgs.decode("utf-8"))
