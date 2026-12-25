# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse

from ...help import ogler

from ..common import Parsery, existingHby, aliasInput

from ...kering import ConfigurationError


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Print the AID for a given alias', parents=[Parsery.keystore()]) 
parser.set_defaults(handler=lambda args: handler(args))

parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', default=None,
                    required=True)


def handler(args):
    status(args)


def status(args):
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
            if hab is None:
                print(f"{alias} is not a valid alias for an identifier")

            print(hab.pre)

    except ConfigurationError as e:
        print(f"identifier prefix for {name} does not exist, incept must be run first", )
        return -1
