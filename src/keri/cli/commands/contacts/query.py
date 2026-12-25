# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands.contacts.query module

"""
import argparse
import json

import pykka

from ....help import ogler, Cues

from ...common import printExternal, existingHab

from ....app import Organizer, MailboxDirector, KeyStateNoticer


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Query witnesses for latest key state of a contact')
parser.set_defaults(handler=lambda args: handler(args),
                    transferable=True)
parser.add_argument('--name', '-n', help='keystore name and file location of KERI keystore', required=True)
parser.add_argument('--base', '-b', help='additional optional prefix to file location of KERI keystore',
                    required=False, default="")
parser.add_argument('--passcode', '-p', help='22 character encryption passcode for keystore (is not saved)',
                    dest="bran", default=None)  # passcode => bran
parser.add_argument('--alias', '-a', help='alias of your local identifier for querying', required=True)
parser.add_argument('--contact-aid', dest='contact_aid', help='contact AID prefix to query',
                    required=False, default=None)
parser.add_argument('--contact-alias', dest='contact_alias', help='contact alias to lookup',
                    required=False, default=None)


def handler(args):
    """ command line method for querying the key state of a contact

    Parameters:
        args(Namespace): parse args namespace object

    """
    if args.contact_aid is None and args.contact_alias is None:
        print("Either --contact-aid or --contact-alias is required")
        return

    query(name=args.name, base=args.base, bran=args.bran, alias=args.alias,
          contact_aid=args.contact_aid, contact_alias=args.contact_alias)


def query(name, base, bran, alias, contact_aid, contact_alias):
    """ Query the key state of a contact, wait at most 10 seconds and print the contact

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        alias (str): of the local identifier that asks
        contact_aid (str|None): qb64 identifier prefix of the contact
        contact_alias (str|None): of the contact. Used when contact_aid is None
    """
    with existingHab(name=name, alias=alias, base=base, bran=bran) as (hby, hab):
        if hab is None:
            print(f"Local identifier '{alias}' not found")
            return

        org = Organizer(hby=hby)

        pre = None
        if contact_aid:
            pre = contact_aid
        elif contact_alias:
            contacts = org.findExact('alias', contact_alias)
            if len(contacts) == 0:
                print(f"Contact with alias '{contact_alias}' not found")
                return
            if len(contacts) > 1:
                print(f"Multiple contacts match alias '{contact_alias}'")
                return
            pre = contacts[0]['id']

        if pre is None:
            print("Contact not found")
            return

        cues = Cues()  # of key state notices
        MailboxDirector.start(hby=hby, topics=["/replay", "/receipt", "/reply"], cues=cues)
        noticer = KeyStateNoticer.start(hby=hby, hab=hab, pre=pre, cues=cues).proxy()
        try:
            noticer.query().get(timeout=10.0)
        except pykka.Timeout:
            pass  # print what is known

        printExternal(hby, pre)

        contact = org.get(pre)
        if contact:
            print(json.dumps(contact, indent=2))
