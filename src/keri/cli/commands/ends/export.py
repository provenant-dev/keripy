# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse

from ....help import ogler

from ...common import Parsery, existingHby

from ....kering import Schemes
from ....core import messagize


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Export end points',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: export_ends(args))
parser.add_argument("--aid", "-a", help="qualified base64 of AID to export rpy messages for all endpoints.",
                    required=True)


def export_ends(args):
    """ Command line tool for exporting endpoint records of an identifier """
    with existingHby(name=args.name, base=args.base, bran=args.bran) as hby:
        exportEnds(hby, args.aid)


def exportEnds(hby, aid):
    """ Print the location scheme replies of aid

    Parameters:
        hby (Habery): database to read
        aid (str): qb64 identifier prefix of the endpoint provider
    """
    for scheme in Schemes:
        keys = (aid, scheme)
        said = hby.db.lans.get(keys=keys)
        if said is not None:
            serder = hby.db.rpys.get(keys=(said.qb64,))
            cigars = hby.db.scgs.get(keys=(said.qb64,))
            sigers = hby.db.tsgs.get(keys=(said.qb64,))

            if len(cigars) == 1:
                (verfer, cigar) = cigars[0]
                cigar.verfer = verfer
            else:
                cigar = None

            print(messagize(serder=serder,
                            cigars=[cigar],
                            sigers=sigers,
                            framed=False))
