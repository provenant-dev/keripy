# -*- encoding: utf-8 -*-
"""
keri.kli.commands.oobi module

"""
import argparse

from ....help import ogler

from ...common import Parsery, setupHby, parseVersion, closing

from ....app import Authenticator, Oobiery
from ....help import helping
from ....recording import OobiRecord
from ....acting import Sweeper

logger = ogler.getLogger()

parser = argparse.ArgumentParser(description="Resolve the provided OOBI", 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: resolve(args))
parser.add_argument("--oobi", "-o", help="out-of-band introduciton to load", required=True)
parser.add_argument("--oobi-alias", dest="oobiAlias", help="alias for AID resolved from out-of-band introduciton",
                    required=False, default=None)
parser.add_argument('--force', action="store_true", required=False,
                    help='True means to resolve OOBI even if it has already been previously resolved')
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for OOBI parsing, such as 1.0 or 2.0')


def resolve(args):
    """ Command line handler for resolving an OOBI

    Parameters:
        args(Namespace): parse args namespace object

    """
    resolveOobi(name=args.name, oobi=args.oobi, bran=args.bran, base=args.base,
                oobiAlias=args.oobiAlias, force=args.force, version=args.version)


def resolveOobi(name, oobi, oobiAlias, force=False, bran=None, base=None, version=None):
    """ Resolve an OOBI and wait until that is done

    Parameters:
        name (str): name of the keystore
        oobi (str): URL to resolve
        oobiAlias (str|None): alias for the identifier of the OOBI
        force (bool): True means resolve again when already resolved
        bran (str): passcode of the keystore
        base (str): optional prefix to file location of the keystore
        version (Versionage|None): protocol version of messages
    """
    with closing(setupHby(name=name, base=base, bran=bran, version=version)) as hby:
        obr = OobiRecord(date=helping.nowIso8601())
        if oobiAlias is not None:
            obr.oobialias = oobiAlias

        hby.db.oobis.put(keys=(oobi,), val=obr)

        if force:  # if --force specified, remove previous record of OOBI resolution
            hby.db.roobi.rem(keys=(oobi,))

        Oobiery.start(hby=hby, version=version)
        Authenticator.start(hby=hby)

        obr = hby.until(lambda: hby.db.roobi.get(keys=(oobi,)))
        if force:
            Sweeper.start(hby.kvy, db=hby.db, period=0.25)
            hby.until(lambda: obr.cid in hby.kevers)

        print(oobi, obr.state)
