# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.witness module

Witness command line interface
"""

import argparse
import logging
import os

from ....help import ogler

from ....app import Habery, Configer, setupWitness, runController
from ....core import Salter
from ...common import parseVersion


parser = argparse.ArgumentParser(description="Run a demo collection of witnesses")
parser.add_argument("--loglevel", action="store", required=False, default=os.getenv("KERI_LOG_LEVEL", "CRITICAL"),
                    help="Set log level to DEBUG | INFO | WARNING | ERROR | CRITICAL. Default is CRITICAL")
parser.add_argument('--base', '-b', help='additional optional prefix to file location of KERI keystore',
                    required=False, default="")
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the demo witness identifiers, such as 1.0 or 2.0')
parser.set_defaults(handler=lambda args: demo(args))

logger = ogler.getLogger()

def demo(args):
    """
    Run six witnesses for demos and tests until interrupted

    Parameters:
        args (Namespace): arguments object from command line
    """

    base_formatter = logging.Formatter(
        '%(asctime)s [keri] %(module)s.%(funcName)s-%(lineno)s %(levelname)-8s %(message)s')
    base_formatter.default_msec_format = None
    ogler.baseConsoleHandler.setFormatter(base_formatter)
    ogler.level = logging.getLevelName(args.loglevel.upper())
    logger.setLevel(ogler.level)
    ogler.reopen(name="keri", temp=True, clear=True)

    kwa = dict(version=args.version) if args.version is not None else {}
    hbys = []
    try:
        for alias, salt, tcpPort, httpPort in (("wan", b'wann-the-witness', 5632, 5642),
                                               ("wil", b'will-the-witness', 5633, 5643),
                                               ("wes", b'wess-the-witness', 5634, 5644),
                                               ("wit", b'witn-the-witness', 5635, 5645),
                                               ("wub", b'wubl-the-witness', 5636, 5646),
                                               ("wyz", b'wyzs-the-witness', 5637, 5647)):
            cf = Configer(name=alias, headDirPath="scripts", temp=False, reopen=True, clear=False)
            hby = Habery(name=alias, salt=Salter(raw=salt).qb64, temp=False, cf=cf,
                         base=args.base, **kwa)
            hbys.append(hby)
            setupWitness(alias=alias, hby=hby, tcpPort=tcpPort, httpPort=httpPort, **kwa)

        runController(hbys)
    finally:
        for hby in hbys:
            hby.close()
