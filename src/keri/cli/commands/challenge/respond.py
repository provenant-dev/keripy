# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse

from ...common import (Parsery, setupHby, aliasInput, parseVersion, closing, contactPrefix,
                       delivered)

from ....app import Poster, GroupHab
from ....core import exchange
from ....kering import Version, Kinds


parser = argparse.ArgumentParser(description='Respond to a list of challenge words by signing and sending an EXN '
                                             'response',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: respond(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to use for responding', default=None)
parser.add_argument('--words', '-d', help='JSON formatted array of words to sign, \'@\' allowed to load from a file',
                    action="store", required=True)
parser.add_argument('--recipient', '-r', help='Contact alias of the AID to send the signed words to',
                    action="store", required=True)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the challenge response EXN, such as 1.0 or 2.0')


def respond(args):
    """ Command line handler for responding to a challenge

    Parameters:
        args(Namespace): parsed command line arguments

    """
    if args.words.startswith("@"):
        with open(args.words[1:], "r") as f:
            words = f.read()
    else:
        words = args.words

    sendResponse(name=args.name, base=args.base, alias=args.alias, bran=args.bran,
                 words=words.split(" "), recp=args.recipient, version=args.version)


def sendResponse(name, base, bran, alias, words: list, recp: str, version=None):
    """ Send signed challenge words to the identifier that gave them

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        alias (str|None): of the local identifier that responds. None means ask
        words (list): of the challenge
        recp (str): contact alias of the recipient
        version (Versionage|None): protocol version of messages
    """
    with closing(setupHby(name=name, base=base, bran=bran, version=version)) as hby:
        postman = Poster.start(hby=hby, version=version, kind=Kinds.json).proxy()

        if alias is None:
            alias = aliasInput(hby)

        hab = hby.habByName(name=alias)
        if hab is None:
            raise ValueError(f"invalid alias {alias}")

        dest = contactPrefix(hby, recp, known=False)

        pvrsn = version if version is not None else Version
        payload = dict(i=hab.pre, words=words)
        exn = exchange(route="/challenge/response", attributes=payload,
                       sender=hab.pre, pvrsn=pvrsn,
                       gvrsn=pvrsn, kind=Kinds.json)
        ims = hab.endorse(serder=exn, last=False, framed=True,
                          gvrsn=pvrsn)
        del ims[:exn.size]

        senderHab = hab.mhab if isinstance(hab, GroupHab) else hab
        delivered(postman.send(src=senderHab.pre, dest=dest, topic="challenge", serder=exn,
                               attachment=ims))
