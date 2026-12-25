# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse
import json

from ..common import Parsery, setupHby, parseVersion, closing, witnessCodes

from ...kering import ConfigurationError, Kinds
from ...app import Receiptor, WitnessReceiptor, MailboxDirector

parser = argparse.ArgumentParser(description='Create and publish an interaction event',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: interact(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument('--data', '-d', help='Anchor data, \'@\' allowed', default=None, action="store", required=False)
parser.add_argument("--receipt-endpoint", help="Attempt to connect to witness receipt endpoint for witness receipts.",
                    dest="endpoint", action='store_true')
parser.add_argument("--authenticate", '-z', help="Prompt the controller for authentication codes for each witness",
                    action='store_true')
parser.add_argument('--code', help='<Witness AID>:<code> formatted witness auth codes.  Can appear multiple times',
                    default=[], action="append", required=False)
parser.add_argument('--code-time', help='Time the witness codes were captured.', default=None, required=False)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the interaction event, such as 1.0 or 2.0')


def interact(args):
    """
    Performs an interaction event of the identifier represented by the name and alias

    Parameters:
        args (parseargs): Command line argument
    """
    if args.data is not None:
        try:
            if args.data.startswith("@"):
                with open(args.data[1:], "r") as f:
                    data = json.load(f)
            else:
                data = json.loads(args.data)
        except json.JSONDecodeError:
            raise ConfigurationError("data supplied must be value JSON to anchor in a seal")

        if not isinstance(data, list):
            data = [data]

    else:
        data = None

    anchor(name=args.name, base=args.base, alias=args.alias, bran=args.bran, data=data,
           authenticate=args.authenticate, endpoint=args.endpoint, codes=args.code,
           codeTime=args.code_time, version=args.version)


def anchor(name, base, bran, alias, version=None, data: list = None, endpoint=False,
           authenticate=False, codes=None, codeTime=None):
    """ Create an interaction event and wait for witness receipts

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        alias (str): of the identifier
        version (Versionage|None): protocol version of messages
        data (list|None): of dicts to anchor
        endpoint (bool): True means use the receipts endpoint of witnesses
        authenticate (bool): True means send an authentication code to each witness
        codes (list|None): codes of the form witness:code. Asks for those of others
        codeTime (str|None): ISO 8601 datetime of codes. None means now
    """
    kwa = dict(version=version, gvrsn=version) if version is not None else {}

    with closing(setupHby(name=name, base=base, bran=bran, version=version)) as hby:
        MailboxDirector.start(hby=hby, topics=['/receipt', "/replay", "/reply"],
                              **(dict(kwa, kind=Kinds.json) if kwa else {}))

        hab = hby.habByName(name=alias)
        hab.interact(data=data, framed=True, **kwa)

        auths = witnessCodes(hab.kever.wits, codes, codeTime) if authenticate else {}

        if endpoint:
            receiptor = Receiptor.start(hby=hby).proxy()
            receiptor.receipt(hab.pre, sn=hab.kever.sn, auths=auths).get()
        else:
            receiptor = WitnessReceiptor.start(hby=hby, auths=auths).proxy()
            receiptor.receipt(hab.pre).get()

        print(f'Prefix  {hab.pre}')
        print(f'New Sequence No.  {hab.kever.sn}')
        for idx, verfer in enumerate(hab.kever.verfers):
            print(f'\tPublic key {idx + 1}:  {verfer.qb64}')
