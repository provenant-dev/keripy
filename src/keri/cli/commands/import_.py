# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse

from ... import help

from ..common import Parsery, existingHby

from ...kering import Vrsn_1_0
from ...core import Parser


logger = help.ogler.getLogger()

parser = argparse.ArgumentParser(description='Import key events in CESR stream format', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: export(args))
parser.add_argument("--file", help="File of streamed CESR events to import", required=True)


def export(args):
    """ Command line handler for importing a KEL from a file """
    with existingHby(name=args.name, base=args.base, bran=args.bran) as hby:
        importFile(hby, args.file)


def importFile(hby, file):
    """ Process the key event messages in a file

    Parameters:
        hby (Habery): to import into
        file (str): path of the file
    """
    with open(file, 'rb') as f:
        ims = f.read()

    Parser(kvy=hby.kvy, rvy=hby.rvy, local=False, version=Vrsn_1_0).parse(ims=ims)
    hby.kvy.processEscrows()
