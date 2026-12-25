# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse

from ....help import ogler

from ...common import setupHby, closing

from ....core import Parser
from ....vdr import Tevery, Verifier, Regery
from ....acting import Sweeper


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Import an ACDC credential in CESR stream format')
parser.set_defaults(handler=lambda args: imprt(args),
                    transferable=True)
parser.add_argument('--name', '-n', help='keystore name and file location of KERI keystore', required=True)
parser.add_argument('--base', '-b', help='additional optional prefix to file location of KERI keystore',
                    required=False, default="")
parser.add_argument('--passcode', '-p', help='21 character encryption passcode for keystore (is not saved)',
                    dest="bran", default=None)  # passcode => bran
parser.add_argument("--file", help="File of streamed CESR credential to import", required=True)
parser.add_argument("--said", "-s", help="SAID of the credential to expect.", required=False, default=None)


def imprt(args):
    """ Command line handler for importing credentials from a file """
    hby = setupHby(name=args.name, base=args.base, bran=args.bran)
    rgy = Regery(hby=hby, name=args.name, base=args.base)
    with closing(hby, rgy):
        importFile(hby, rgy, args.file, said=args.said)


def importFile(hby, rgy, file, said=None):
    """ Process the messages in a file

    Parameters:
        hby (Habery): to import key events into
        rgy (Regery): to import registry events and credentials into
        file (str): path of the file
        said (str|None): qb64 SAID of credential to wait for
    """
    tvy = Tevery(db=hby.db, reger=rgy.reger)
    vry = Verifier(hby=hby, reger=rgy.reger)

    with open(file, 'rb') as f:
        ims = f.read()

    Parser(kvy=hby.kvy, tvy=tvy, vry=vry, local=False).parse(ims=ims)
    for processor in (tvy, vry, hby.kvy):
        processor.processEscrows()

    if said:
        if rgy.reger.creds.get(keys=said) is None:
            Sweeper.start(tvy, vry, hby.kvy, db=hby.db)
            hby.until(lambda: rgy.reger.creds.get(keys=said) is not None)

        print("Credential successfully imported.")
