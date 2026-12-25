# -*- encoding: utf-8 -*-
"""
keri.kli.common.passcode.remove module

"""
import argparse

from ....help import ogler

from ...common import Parsery, existingHby

from ....kering import ConfigurationError


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Initialize a prefix', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: remove(args))


def handler(args):
    """ Command line passcode remove handler

    """
    remove(args)


def remove(args):
    """ Command line status handler

    """
    name = args.name
    base = args.base
    bran = args.bran

    try:
        with existingHby(name=name, base=base, bran=bran) as hby:
            hby.mgr.updateAeid(None, None)
            print("Passcode removed and keystore unencrypted.")

    except ConfigurationError as e:
        print(f"identifier prefix for {name} does not exist, incept must be run first", )
        return -1
