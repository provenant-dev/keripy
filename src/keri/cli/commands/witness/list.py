# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse

from ....help import ogler

from ....kering import ConfigurationError
from ...common import Parsery, existingHby, aliasInput


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='List AIDs of witness for the provided AID', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', default=None)


def handler(args):
    listWitnesses(args)


def listWitnesses(args):
    """ Command line status handler

    """
    name = args.name
    alias = args.alias
    base = args.base
    bran = args.bran

    try:
        with existingHby(name=name, base=base, bran=bran) as hby:
            if alias is None:
                alias = aliasInput(hby)

            hab = hby.habByName(alias)
            for idx, wit in enumerate(hab.kever.wits):
                print(f'{wit}')

    except ConfigurationError as e:
        print(f"identifier prefix for {name} does not exist, incept must be run first", )
        return -1
