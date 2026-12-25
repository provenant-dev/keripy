# -*- encoding: utf-8 -*-
"""
keri.app.cli.commands module

"""
import argparse

import pysodium

from ...core import Salter


parser = argparse.ArgumentParser(description='Print a new random passcode')
parser.set_defaults(handler=lambda args: handler(args))


def handler(_):
    passcode()


def passcode():
    """ Command line version handler
    """

    print(Salter(raw=pysodium.randombytes(pysodium.crypto_sign_SEEDBYTES)).qb64)
