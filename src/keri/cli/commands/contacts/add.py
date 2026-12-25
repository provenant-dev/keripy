# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands.contacts.add module

"""
import argparse
import json

from ....help import ogler

from ...common import existingHby

from ....help import helping
from ....app import Oobiery, Authenticator, Organizer
from ....recording import OobiRecord

logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Add a contact via OOBI resolution')
parser.set_defaults(handler=lambda args: handler(args),
                    transferable=True)
parser.add_argument('--name', '-n', help='keystore name and file location of KERI keystore', required=True)
parser.add_argument('--base', '-b', help='additional optional prefix to file location of KERI keystore',
                    required=False, default="")
parser.add_argument('--passcode', '-p', help='22 character encryption passcode for keystore (is not saved)',
                    dest="bran", default=None)  # passcode => bran
parser.add_argument('--oobi', '-o', help='OOBI URL to resolve for contact', required=True)
parser.add_argument('--alias', help='alias to set for contact', required=False, default=None)
parser.add_argument('--field', '-f', help='field in key=value format', action='append', dest='fields', default=None)


def handler(args):
    """ command line method for adding a contact via OOBI resolution

    Parameters:
        args(Namespace): parse args namespace object

    """
    add(name=args.name, base=args.base, bran=args.bran, oobi=args.oobi, alias=args.alias,
        fields=args.fields)


def add(name, base, bran, oobi, alias, fields):
    """ Resolve an OOBI, add its identifier to the contacts and print the contact

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        oobi (str): URL to resolve
        alias (str|None): alias for the contact
        fields (list[str]|None): of the form key=value to add to the contact
    """
    with existingHby(name=name, base=base, bran=bran) as hby:
        obr = OobiRecord(date=helping.nowIso8601())
        if alias:
            obr.oobialias = alias

        hby.db.oobis.put(keys=(oobi,), val=obr)

        Oobiery.start(hby=hby)
        Authenticator.start(hby=hby)

        cid = hby.until(lambda: hby.db.roobi.get(keys=(oobi,))).cid

        org = Organizer(hby=hby)

        data = {}
        if alias:
            data['alias'] = alias
        for field in fields or []:
            if '=' not in field:
                print(f"Invalid field format: {field}. Use key=value")
                return
            key, val = field.split('=', 1)
            data[key] = val

        org.update(cid, data)

        print(json.dumps(org.get(cid), indent=2))
