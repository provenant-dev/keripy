# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse
import time
import datetime
import json
import sys

from ....help import ogler

from ...common import Parsery, Colors, Symbols, setupHby, aliasInput, closing

from ....kering import ConfigurationError
from ....app import MailboxDirector
from ....core import Schemer
from ....help import helping
from ....vdr import Regery, Verifier


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='List credentials and check mailboxes for any newly issued credentials',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: list_credentials(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to whom the credential was issued',
                    default=None)
parser.add_argument("--verbose", "-V", help="print full JSON of all credentials", action="store_true")
parser.add_argument("--poll", "-P", help="Poll mailboxes for any issued credentials", action="store_true")
parser.add_argument("--issued", "-i", help="Display credentials that this AID has issued.",
                    action="store_true")
parser.add_argument("--said", "-s", help="Display only the SAID of found credentials, one per line.",
                    action="store_true")
parser.add_argument("--schema", help="Display only credentials with the given schema SAID.",
                    action="store", default=None)


def list_credentials(args):
    """ Command line handler for listing credentials """
    if args.schema is not None and args.schema == "":
        raise ConfigurationError("--schema value must not be empty.  Provide a valid qb64 SAID.")

    listCredentials(name=args.name, alias=args.alias, base=args.base, bran=args.bran,
                    verbose=args.verbose, poll=args.poll, said=args.said, issued=args.issued,
                    schema=args.schema)


def listCredentials(name, alias, base, bran, verbose=False, poll=False, said=False, issued=False,
                    schema=None):
    """ Print received or issued credentials

    Parameters:
        name (str): name of the keystore
        alias (str|None): of the local identifier. None means ask
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        verbose (bool): True means print credentials in full
        poll (bool): True means check mailboxes for credentials first
        said (bool): True means print only the SAID of each credential
        issued (bool): True means list issued instead of received credentials
        schema (str|None): qb64 SAID of schema to list credentials of. None means any
    """
    hby = setupHby(name=name, base=base, bran=bran)
    rgy = Regery(hby=hby, name=name, base=base)
    with closing(hby, rgy):
        if alias is None:
            alias = aliasInput(hby)

        hab = hby.habByName(alias)
        vry = Verifier(hby=hby, reger=rgy.reger)
        mbx = MailboxDirector.start(hby=hby, topics=['/credential'], verifier=vry).proxy()
        # as the original, look only after the escrows have been processed once
        mbx.processEscrows().get()
        kind = 'issued' if issued else 'received'

        if poll:
            times = mbx.times.get()
            end = helping.nowUTC() + datetime.timedelta(seconds=5)
            sys.stdout.write(f"Checking mailboxes for any {kind} credentials")
            sys.stdout.flush()
            while helping.nowUTC() < end:
                sys.stdout.write(".")
                sys.stdout.flush()
                if "/credential" in times:
                    end = times['/credential'] + datetime.timedelta(seconds=5)
                time.sleep(1.0)
            print("\n")

        if issued:
            saids = rgy.reger.issus.get(keys=hab.pre)
        else:
            saids = rgy.reger.subjs.get(keys=hab.pre)

        if schema is not None:
            scads = [saider.qb64 for saider in rgy.reger.schms.get(keys=schema)]
            saids = [saider for saider in saids if saider.qb64 in scads]

        if said:
            for saider in saids:
                print(saider.qb64)
            return

        print(f"Current {kind} credentials for {hab.name} ({hab.pre}):\n")
        creds = rgy.reger.cloneCreds(saids, hab.db)
        for idx, cred in enumerate(creds):
            sad = cred['sad']
            status = cred["status"]
            scraw = vry.resolver.resolve(sad['s'])
            if not scraw:
                raise ConfigurationError("Credential schema {} not found".format(sad['s']))

            schemer = Schemer(raw=scraw)
            print(f"Credential #{idx+1}: {sad['d']}")
            print(f"    Type: {schemer.sed['title']}")
            if status['et'] == 'iss' or status['et'] == 'bis':
                print(f"    Status: Issued {Colors.OKGREEN}{Symbols.CHECKMARK}{Colors.ENDC}")
            elif status['et'] == 'rev' or status['et'] == 'brv':
                print(f"    Status: Revoked {Colors.FAIL}{Symbols.FAILED}{Colors.ENDC}")
            else:
                print("    Status: Unknown")
            print(f"    Issued by {sad['i']}")
            print(f"    Issued on {status['dt']}")

            if verbose:
                bsad = json.dumps(sad, indent=2)
                print("    Full Credential:")
                for line in bsad.splitlines():
                    print(f"\t{line}")
