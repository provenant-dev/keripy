# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse

from ....help import ogler

from ...common import Parsery, existingHab

from ....kering import MissingEntryError

from ....app import GroupHab
from ....acting import clock
from ....app.indirecting import mailboxSource


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Display mailbox status for an identifier and witness', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', default=None)
parser.add_argument('--witness', '-w', help='The qualified b64 AID of the witness to poll', required=True)
parser.add_argument("--verbose", "-V", help="print JSON of all current events", action="store_true")


def handler(args):
    """ Command line handler for printing the messages in a mailbox """
    read(name=args.name, base=args.base, alias=args.alias, bran=args.bran, witness=args.witness,
         verbose=args.verbose)


def read(name, base, alias, bran, witness, verbose):
    """ Print the local index of each topic and the messages in the mailbox at a witness

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        alias (str): of the local identifier
        bran (str): passcode of the keystore
        witness (str): qb64 identifier prefix of the witness or mailbox
        verbose (bool): True means print messages in full
    """
    with existingHab(name=name, alias=alias, base=base, bran=bran) as (_, hab):
        topics = {"/receipt": 0, "/replay": 0, "/multisig": 0, "/credential": 0, "/delegate": 0,
                  "/challenge": 0, "/oobi": 0, "/reply": 0}
        asker = hab.mhab if isinstance(hab, GroupHab) else hab
        msg = asker.query(pre=hab.pre, src=witness, route="mbx",
                          query=dict(pre=hab.pre, topics=topics))
        try:
            source = mailboxSource(hab, witness, msg, timeout=30.0)
        except MissingEntryError as e:
            raise ValueError(f"error connecting to witness {witness}: {e}")

        print("Local Index per Topic")
        witrec = hab.db.tops.get((hab.pre, witness))
        if witrec:
            for topic in witrec.topics:
                print(f"   Topic {topic}:   {witrec.topics[topic]}")
        else:
            print("\tNo local index")
        print()

        events = []
        for evt in source:
            if not events:
                clock.after(1.0, source.close)  # collect what arrives within a second
            events.append(evt)

        print("Messages:")
        for evt in events:
            if "id" not in evt or "data" not in evt or "name" not in evt:
                print(f"bad mailbox event: {evt}")
                continue
            idx = evt["id"]
            msg = evt["data"]
            tpc = evt["name"]

            if not verbose:
                print(f"Topic {tpc}: {idx}: {msg[0:20]}")
            else:
                print(f"  Topic: {tpc}")
                print(f"  Index: {idx}")
                print(f"  {msg}")
                print()
