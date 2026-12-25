# -*- encoding: utf-8 -*-
"""
keri.app.cli.commands module

"""
import argparse
import secrets

import string


parser = argparse.ArgumentParser(description='Print a new random salt')
parser.set_defaults(handler=lambda args: handler(args))

PASSCODE_SIZE = 21
PASSCODE_CHARS = string.ascii_lowercase + string.ascii_uppercase + '123456789'


def handler(_):
    salt()


def salt():
    """ Command line version handler
    """

    code = []
    for x in range(PASSCODE_SIZE):
        code.append(PASSCODE_CHARS[secrets.randbelow(len(PASSCODE_CHARS))])

    print("".join(code))

