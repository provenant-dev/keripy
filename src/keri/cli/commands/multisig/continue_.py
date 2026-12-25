# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse

from ....help import ogler

from ...common import Parsery, setupHby, printIdentifier, parseVersion, closing, flush

from ....app import (GroupHab, MailboxDirector,
                     Counselor, WitnessInquisitor)
from ....kering import Kinds


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Process any incoming events that will progress local pending multisig '
                                             'events.',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args) )
parser.add_argument('--alias', '-a', help='human readable alias for the local identifier prefix', required=True)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for mailbox recovery and follow-up queries, such as 1.0 or 2.0')


def handler(args):
    """
    Wait for the approval of the last delegated event of a group identifier

    Parameters:
        args(Namespace): arguments object from command line
    """
    resume(name=args.name, base=args.base, bran=args.bran, alias=args.alias, version=args.version)


def resume(name, base, bran, alias, version=None):
    """ Query for the anchor of an escrowed group event and wait until the event is complete

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        alias (str): of the group identifier
        version (Versionage|None): protocol version of messages
    """
    kwa = dict(version=version, gvrsn=version, kind=Kinds.json) if version is not None else {}

    with closing(setupHby(name=name, base=base, bran=bran, version=version)) as hby:
        Counselor.start(hby=hby, version=version, kind=Kinds.json)
        witq = WitnessInquisitor.start(hby=hby).proxy()
        MailboxDirector.start(hby=hby,
                              topics=["/receipt", "/replay", "/multisig", "/credential", "/delegate",
                                      "/challenge", "/oobi"],
                              **kwa)

        hab = hby.habByName(alias)
        if hab is None:
            raise ValueError(f"no AID with alias {alias}")

        esc = hby.db.gdee.get(keys=(hab.pre,))
        if not esc:
            raise ValueError(f"no escrowed events for {alias} ({hab.pre})")

        (number, diger) = esc[0]
        src = hab.mhab.pre if isinstance(hab, GroupHab) else hab.pre
        anchor = dict(i=hab.pre, s=number.numh, d=diger.qb64)
        asking = witq.query(src=src, pre=hab.kever.delpre, anchor=anchor, **kwa)

        print("Checking mailboxes for any events to process")
        hby.until(lambda: hby.db.cgms.get(keys=(hab.pre, number.qb64)))
        flush(asking)

        print()
        printIdentifier(hby, hab.pre)
