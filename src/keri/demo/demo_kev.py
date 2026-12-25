# -*- encoding: utf-8 -*-
"""
KERI
keri.demo.demoing module

Utilities for demos
"""
import argparse
import logging

from .. import help
from ..acting import engage
from ..app import apping
from ..db import Baser

logger = help.ogler.getLogger()


def parseArgs():
    p = argparse.ArgumentParser(description="Demo")

    p.add_argument('-n', '--name',
                   action='store',
                   default='',
                   help="A name")

    args = p.parse_args()

    return args


def main():
    args = parseArgs()

    help.ogler.level = logging.INFO
    help.ogler.reopen(name=args.name, temp=True, clear=True)

    logger = help.ogler.getLogger()

    logger.info("\n******* Starting Demo ******")

    db = Baser()
    scribe = engage(db)
    try:
        apping.Consoler.start(db=db)
        scribe.faulted.wait()
        raise scribe.fault
    except KeyboardInterrupt:
        pass
    finally:
        db.close()


if __name__ == "__main__":
    main()
