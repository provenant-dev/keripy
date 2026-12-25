# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse
import json

from ....help import ogler

from ...common import Parsery, existingHab

from ....kering import ConfigurationError


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Add new endpoint role authorization.', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: add_end(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument("--aid", help="qualified base64 of AID to export rpy messages for all endpoints.",
                    required=True)


def add_end(args):
    """ Command line handler for listing the endpoint roles of an identifier """
    with existingHab(name=args.name, alias=args.alias, base=args.base, bran=args.bran) as (_, hab):
        if hab is None:
            raise ConfigurationError(f"unknown alias={args.alias}")

        print(json.dumps(hab.endsFor(args.aid), indent=1))
