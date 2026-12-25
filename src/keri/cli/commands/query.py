# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse
import json

import pykka

from ...help import ogler

from ..common import Parsery, printExternal, setupHby, parseVersion, closing

from ...app import MailboxDirector, AnchorQuerier, KeyStateNoticer
from ...kering import Kinds
from ...help import Cues


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Request KEL from Witness', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: query(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument('--prefix', help='QB64 identifier to query', default="", required=True)
parser.add_argument('--anchor', help='JSON file containing the anchor to search for', default=None, required=False)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the query event, such as 1.0 or 2.0')


def query(args):
    """ Command line handler for querying the KEL of an identifier """
    launch(name=args.name, alias=args.alias, base=args.base, bran=args.bran, pre=args.prefix,
           anchor=args.anchor, version=args.version)


def launch(name, alias, base, bran, pre, anchor, version=None):
    """ Query witnesses for a KEL, wait at most 20 seconds and print the resulting key state

    Parameters:
        name (str): name of the keystore
        alias (str): of the local identifier that asks
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        pre (str): qb64 identifier prefix to query
        anchor (str|None): path of JSON file with a seal to look for in the KEL
        version (Versionage|None): protocol version of messages
    """
    kwa = dict(version=version, gvrsn=version, kind=Kinds.json) if version is not None else {}

    with closing(setupHby(name=name, base=base, bran=bran, version=version)) as hby:
        hab = hby.habByName(alias)
        cues = Cues()  # of key state notices
        MailboxDirector.start(hby=hby, topics=["/replay", "/receipt", "/reply"], cues=cues, **kwa)

        if anchor is not None:
            with open(anchor) as f:
                seal = json.load(f)
            print(f"Checking for anchor {seal}...")
            querier = AnchorQuerier.start(hby=hby, hab=hab, pre=pre, anchor=seal, **kwa)
        else:
            print("Checking for updates...")
            querier = KeyStateNoticer.start(hby=hby, hab=hab, pre=pre, cues=cues, **kwa)

        try:
            querier.proxy().query().get(timeout=20.0)
        except pykka.Timeout:
            pass  # print what is known

        print("\n")
        printExternal(hby, pre)
