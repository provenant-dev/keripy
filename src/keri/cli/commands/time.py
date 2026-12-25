# -*- encoding: utf-8 -*-
"""
keri.app.cli.commands module

"""
import argparse

from ...help import helping


parser = argparse.ArgumentParser(description='Print a new time')
parser.set_defaults(handler=lambda args: handler(args))


def handler(_):
    time()


def time():
    """ time
    """

    print(helping.nowIso8601())
