# -*- encoding: utf-8 -*-
"""
keri.app.cli.commands module

"""
import argparse

from ....core import Salter


parser = argparse.ArgumentParser(description='Request a credential from another party by initiating an IPEX exchange')
parser.set_defaults(handler=lambda args: handler(args))


def handler(_):
    nonce()


def nonce():
    """ nonce
    """

    print(Salter().qb64)
