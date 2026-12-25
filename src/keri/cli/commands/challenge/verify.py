# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse
import time
import datetime
import sys

from ....help import ogler

from ....app import MailboxDirector, Signaler
from ....kering import Kinds
from ....app.challenging import loadHandlers
from ....help import helping
from ....peer import Exchanger

from ...common import setupHby, Parsery, parseVersion, closing, contactPrefix
from .generate import generateWords


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Check mailbox for EXN challenge response messages and verify their '
                                             'signatures and data against provided words and signer',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: verify(args))
parser.add_argument('--alias', '-a', help='Unused, kept for backwards compatibility', default=None)
parser.add_argument('--words', '-d', help='JSON formatted array of words to verfiy, \'@\' allowed to load from a file',
                    action="store", required=False)
parser.add_argument('--generate', '-g', help="Generate words, print to stdout and wait for verification",
                    action="store_true")
parser.add_argument('--strength', help='Cryptographic strength in bits.  Defaults to 128.  Only applies with '
                                       '--generate', default=128, required=False)
parser.add_argument("--out", "-o", help="Output type [words|string|json] of phrase.  Default is json.  Only applies "
                                        "with --generate", choices=["words", "string", "json"], default="json",
                    required=False)

parser.add_argument('--signer', '-s', help='Contact alias of the AID to verify',
                    action="store", required=True)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for mailbox queries while verifying, such as 1.0 or 2.0')


def verify(args):
    """ Command line handler for waiting for the response to a challenge """
    verifyResponse(name=args.name, base=args.base, bran=args.bran, words=args.words,
                   generate=args.generate, strength=args.strength, out=args.out,
                   signer=args.signer, version=args.version)


def verifyResponse(name, base, bran, words, generate, strength, out, signer, version=None):
    """ Wait at most five minutes for signed challenge words

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        words (str|None): of the challenge separated by spaces
        generate (bool): True means generate and print the words
        strength (int): bits of strength of words to generate
        out (str): format to print generated words in
        signer (str): contact alias or qb64 identifier prefix of who has to respond
        version (Versionage|None): protocol version of messages
    """
    kwa = dict(version=version, gvrsn=version, kind=Kinds.json) if version is not None else {}

    with closing(setupHby(name=name, base=base, bran=bran, version=version)) as hby:
        exc = Exchanger(hby=hby, handlers=[])
        loadHandlers(db=hby.db, signaler=Signaler(), exc=exc)
        MailboxDirector.start(hby=hby, topics=['/challenge'], exc=exc, **kwa)

        sig = contactPrefix(hby, signer)

        if generate:
            words = generateWords(strength, out)
        else:
            words = words.split(" ")

        end = helping.nowUTC() + datetime.timedelta(seconds=300)
        sys.stdout.write("Checking mailboxes for any challenge responses")
        sys.stdout.flush()

        found = False
        while helping.nowUTC() < end:
            sys.stdout.write(".")
            sys.stdout.flush()

            for diger in hby.db.reps.get(keys=(sig,)):
                exn = hby.db.exns.get(keys=(diger.qb64,))
                if words == exn.ked['a']['words']:
                    found = True
                    hby.db.chas.add(keys=(sig,), val=diger)
                    break

            if found:
                break

            time.sleep(2.0)

        print("\n")

        if found:
            print(f"Signer {signer} successfully responded to challenge words: '{words}'")
        else:
            print(f"No response found from {signer}")

        print()
