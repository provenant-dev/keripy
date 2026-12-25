# -*- encoding: utf-8 -*-
"""
keri.app.cli.commands module

"""
import argparse

from ....core import Salter


parser = argparse.ArgumentParser(description='Reply to IPEX offer message acknowledged willingness to accept offered '
                                             'credential')
parser.set_defaults(handler=lambda args: handler(args))


def handler(_):
    nonce()


def nonce():
    """ nonce
    """

    print(Salter().qb64)
