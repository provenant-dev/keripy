# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse
import sys

from ....help import ogler

from ...common import Parsery, setupHby, closing

from ....app import serialize
from ....vdr import Regery
from ....vdr.eventing import edgesOf


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Export credential from store and any related material',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: export_credentials(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to whom the credential was issued',
                    required=True)
parser.add_argument("--said", "-s", help="SAID of the credential to export.", required=False, default=None)
parser.add_argument("--tels", help="export the transaction event logs for the credential and any chained credentials",
                    action="store_true")
parser.add_argument("--kels", help="export the key event logs for the issuer's of the credentials", action="store_true")
parser.add_argument("--chains", help="export any chained credentials", action="store_true")
parser.add_argument("--full", help="export credential, signatures, tels, kels and full chains", action="store_true")
parser.add_argument("--files", help="export artifacts to individual files keyed off of AIDs or SAIDS, default is "
                                    "stdout", action="store_true")


def export_credentials(args):
    """ Command line handler for exporting credentials with what they depend on """
    hby = setupHby(name=args.name, base=args.base, bran=args.bran)
    rgy = Regery(hby=hby, name=args.name, base=args.base)
    with closing(hby, rgy):
        exporter = Exporter(rgy=rgy,
                            tels=args.full or args.tels,
                            kels=args.full or args.kels,
                            chains=args.full or args.chains,
                            files=args.files)

        if args.said is None:
            for (said,), _ in rgy.reger.creds.getTopItemIter():
                exporter.outputCred(said=said)
        else:
            exporter.outputCred(said=args.said)


class Exporter:
    """ Writes credentials to stdout or to files """

    def __init__(self, rgy, tels, kels, chains, files):
        """
        Parameters:
            rgy (Regery): with the credentials
            tels (bool): True means export the TELs of each credential too
            kels (bool): True means export the KEL of each issuer too
            chains (bool): True means export chained credentials too
            files (bool): True means write to files in the current directory
        """
        self.rgy = rgy
        self.tels = tels
        self.kels = kels
        self.chains = chains
        self.files = files

    def outputCred(self, said):
        """ Write credential and all it depends on

        Parameters:
            said (str): qb64 SAID of the credential"""
        creder, *_ = self.rgy.reger.cloneCred(said=said)

        if self.kels:
            self.output(f"{creder.israid}-kel.cesr",
                        self.rgy.hby.db.clonePreIter(pre=creder.israid))

        if self.tels and creder.regid is not None:
            for regk in (creder.regid, creder.said):
                self.output(f"{regk}-tel.cesr", self.rgy.reger.clonePreIter(pre=regk))

        if self.chains:
            chains = creder.edge if creder.edge is not None else {}
            for _, edge in edgesOf(chains):
                self.outputCred(edge['n'])

        (prefixer, number, diger) = self.rgy.reger.cancs.get(keys=(creder.said,))
        self.output(f"{creder.said}-acdc.cesr", [serialize(creder, prefixer, number, diger)])
        sys.stdout.flush()

    def output(self, path, msgs):
        """ Write messages

        Parameters:
            path (str): of the file, when exporting to files
            msgs (Iterable): bytes of each message"""
        if self.files:
            with open(path, "w") as f:
                for msg in msgs:
                    f.write(msg.decode("utf-8"))
        else:
            for msg in msgs:
                sys.stdout.write(msg.decode("utf-8"))
