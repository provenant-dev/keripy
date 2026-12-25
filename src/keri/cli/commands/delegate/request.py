# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands.delegate module

"""
import argparse

from ....help import ogler

from ...common import setupHby, Parsery, parseVersion, closing, delivered

from ....app import Counselor, GroupHab, Poster, delegateRequestExn
from ....core import SerderKERI
from ....kering import Kinds


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Resend a delegation request message to a delegator that has not '
                                             'approved a previous delegation.',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: request(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the resent delegation request, such as 1.0 or 2.0')

def request(args):
    """ Command line handler for sending a delegation request again """
    resend(name=args.name, base=args.base, alias=args.alias, bran=args.bran,
           version=args.version)


def resend(name, base, alias, bran, version=None):
    """ Send the escrowed event of a delegated group identifier to its delegator again

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        alias (str): of the delegated identifier
        bran (str): passcode of the keystore
        version (Versionage|None): protocol version of messages
    """
    with closing(setupHby(name=name, base=base, bran=bran, version=version)) as hby:
        Counselor.start(hby=hby, version=version, kind=Kinds.json)
        postman = Poster.start(hby=hby, version=version, kind=Kinds.json).proxy()

        hab = hby.habByName(alias)
        if hab is None:
            raise ValueError(f"no AID with alias {alias}")

        esc = hby.db.gdee.get(keys=(hab.pre,))
        if not esc:
            raise ValueError(f"no escrowed events for {alias} ({hab.pre})")

        (seqner, _) = esc[0]
        evt = hab.msgOwnEvent(sn=seqner.sn)

        delpre = hab.kever.delpre  # get the delegator identifier
        if isinstance(hab, GroupHab):
            phab = hab.mhab
        else:
            phab = hby.habByName(f"{alias}-proxy")

        exn, atc = delegateRequestExn(hab.mhab, delpre=delpre, evt=bytes(evt), aids=hab.smids,
                                      version=version if version is not None else hby.version,
                                      kind=Kinds.json)

        srdr = SerderKERI(raw=evt)
        del evt[:srdr.size]
        delivered(postman.send(src=phab.pre, dest=delpre, topic="delegate", serder=srdr,
                               attachment=evt),
                  postman.send(src=phab.pre, dest=delpre, topic="delegate", serder=exn,
                               attachment=atc))
        print("Delegation request resent")
