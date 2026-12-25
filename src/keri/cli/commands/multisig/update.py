# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse

import pykka

from ....help import ogler

from ...common import Parsery, printIdentifier, existingHab

from ....kering import ConfigurationError
from ....app import GroupHab, WitnessInquisitor, MailboxDirector, messenger


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Request KEL for local multisig AID from witness', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: update(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument('--witness', '-w', help='QB64 identifier of witness to query', default="", required=True)

parser.add_argument('--aeid', help='qualified base64 of non-transferable identifier prefix for  authentication '
                                   'and encryption of secrets in keystore', default=None)

parser.add_argument('--sn', help="Serial number of the event expected on witness", default=0, required=True)
parser.add_argument('--said', help="Said of the event expected on witness", default=None, required=True)


def update(args):
    """ Command line handler for updating a group identifier from a witness """
    updateGroup(name=args.name, alias=args.alias, base=args.base, bran=args.bran,
                wit=args.witness, sn=args.sn, said=args.said)


def updateGroup(name, alias, base, bran, wit, sn, said):
    """ Get the KEL of a group identifier from a witness, provided that its key state there
    is as requested

    Parameters:
        name (str): name of the keystore
        alias (str): of the group identifier
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        wit (str): qb64 identifier prefix of the witness
        sn (int): requested sequence number
        said (str): qb64 SAID of the requested event
    """
    with existingHab(name=name, alias=alias, base=base, bran=bran) as (hby, hab):
        if not isinstance(hab, GroupHab):
            raise ConfigurationError("only group habs can be updated from witnesses.")

        MailboxDirector.start(hby=hby, topics=["/replay", "/receipt", "/reply"])
        witq = WitnessInquisitor.start(hby=hby).proxy()

        keys = (hab.pre, wit)

        print(f"Querying witness {wit}")
        # Check for Key State from this Witness and remove if exists
        saider = hab.db.knas.get(keys)
        if saider is not None:
            hab.db.knas.rem(keys)
            hab.db.ksns.rem((saider.qb64,))

        witer = messenger(hab, wit)
        try:
            msg = hab.query(pre=hab.pre, src=wit, route="ksn")
            witer.send(bytearray(msg)).get()
        finally:
            witer.linger.defer()

        try:
            saider = hby.until(lambda: hab.db.knas.get(keys), timeout=10.0)
        except pykka.Timeout:
            print("No response received from witness, exiting.")
            return

        print("")
        witstate = hab.db.ksns.get((saider.qb64,))
        if int(witstate.s, 16) != sn and witstate.d != said:
            print(f"Witness state ({witstate.s}, {witstate.d}) does not match requested state.")
            return

        print("Witness at requested state, updating now...")
        witq.query.defer(src=hab.pre, pre=hab.pre, r="logs")
        hby.until(lambda: hab.kever.serder.said == said)

        print("")
        printIdentifier(hby, hab.pre)
