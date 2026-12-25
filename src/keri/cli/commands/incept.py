# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse
from dataclasses import dataclass

from ...help import ogler

from ..common import Parsery, config, setupHby, parseVersion, closing, delivered

from ...app import WitnessReceiptor, Receiptor, MailboxDirector, Configer, Anchorer, Poster

from ...core import Number, NumDex
from ...kering import Kinds, Version, Versionage
from ...app.delegating import delegated


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Initialize a prefix', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument("--config", "-c", help="directory override for configuration data")
parser.add_argument("--receipt-endpoint", help="Attempt to connect to witness receipt endpoint for witness receipts.",
                    dest="endpoint", action='store_true')
parser.add_argument("--proxy", help="alias for delegation communication proxy", default="")

parser.add_argument('--file', '-f', help='Filename to use to create the identifier', default="", required=False)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the inception event, such as 1.0 or 2.0')

parser.add_argument('--aeid', help='qualified base64 of non-transferable identifier prefix for  authentication '
                                   'and encryption of secrets in keystore', default=None)
parser.add_argument('--transferable', '-tf', action="store_true",
                    help='Whether the prefix is transferable or non-transferable')
parser.add_argument('--wits',         '-w', default=[], required=False, action="append", metavar="<prefix>",
                    help='New set of witnesses, replaces all existing witnesses.  Can appear multiple times')
parser.add_argument('--toad',         '-t', default=None, required=False, type=int,
                    help='int or str hex of witness threshold (threshold of accountable duplicity)',)
parser.add_argument('--icount',       '-ic', default=None, required=False,
                    help='incepting key count for number of keys used for inception')
parser.add_argument('--isith',        '-s', default=None, required=False,
                    help='signing threshold for the inception event')
parser.add_argument('--ncount',       '-nc', default=None, required=False,
                    help='next key count for number of next keys used on first rotation')
parser.add_argument('--nsith',        '-x', default=None, required=False,
                    help='signing threshold for the next rotation event',)
parser.add_argument('--est-only',     '-e', type=bool, default=None,
                    help='only allow establishment events in KEL for this prefix')
parser.add_argument('--data',         '-d', default=None, required=False, action="store",
                    help='Anchor data, \'@\' allowed',)
parser.add_argument('--delpre',       '-di', default=None, required=False, action="store",
                    help='Delegator AID for delegated identfiers',)


@dataclass
class InceptOptions:
    """ Options loaded from file parameter.

    """
    transferable: bool | None
    wits: list | None
    icount: int | None
    isith: int | str | list | None
    ncount: int | None
    nsith: int | str | list | None = '0'
    toad: int = 0
    delpre: str = None
    estOnly: bool = False
    data: list = None
    version: Versionage = Version
    kind: str = Kinds.json


def handler(args):
    """
    Create KERI identifier prefix in specified key store with alias

    Parameters:
        args(Namespace): arguments object from command line
    """

    inceptIdentifier(name=args.name, base=args.base, alias=args.alias, bran=args.bran,
                     endpoint=args.endpoint, proxy=args.proxy, cnfg=args.config,
                     **mergeArgsWithFile(args).__dict__)


def emptyOptions():
    """
    Initializes an empty inception options to be used only when required values are passed in at the command line
    """
    return InceptOptions(
        transferable=None, wits=None, icount=None, isith=None, ncount=None, nsith=None
    )


def mergeArgsWithFile(args):
    """
    Merge options specified with command line arguments with any specified config file
    with command line arguments taking precedence.
    """
    required_args = ['transferable', 'wits', 'icount', 'isith', 'ncount', 'nsith', 'toad']
    if args.file is None or args.file == '':
        config.checkRequiredArgs(args, required_args)

    incept_opts = config.loadFileOptions(args.file, InceptOptions) if args.file != '' else emptyOptions()

    if isinstance(incept_opts.version, (list, tuple)):
        incept_opts.version = Versionage(*incept_opts.version)

    incept_opts.transferable = True if args.transferable else incept_opts.transferable
    if len(args.wits) > 0:
        incept_opts.wits = args.wits
    if args.icount is not None:
        incept_opts.icount = int(args.icount)
    if args.toad is not None:
        incept_opts.toad = int(args.toad)
    if args.icount is not None:
        incept_opts.icount = int(args.icount)
    if args.isith is not None:
        incept_opts.isith = args.isith
    if args.ncount is not None:
        incept_opts.ncount = int(args.ncount)
    if args.nsith is not None:
        incept_opts.nsith = args.nsith
    if args.est_only is not None:
        incept_opts.estOnly = args.est_only
    if args.data is not None:
        incept_opts.data = config.parseData(args.data)
    if args.delpre is not None:
        incept_opts.delpre = args.delpre
    if args.version is not None:
        incept_opts.version = args.version

    return incept_opts


def inceptIdentifier(name, base, alias, bran, endpoint, proxy=None, cnfg=None, **inits):
    """ Create an identifier and wait for witness receipts, or in case of a delegated
    identifier for the approval of the delegator

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        alias (str): for the identifier
        bran (str): passcode of the keystore
        endpoint (bool): True means use the receipts endpoint of witnesses
        proxy (str|None): alias of local identifier that talks to the delegator
        cnfg (str|None): directory override for configuration data
        inits: other arguments of Habery.makeHab
    """
    version = inits.get("version")
    kind = inits.get("kind", Kinds.json)
    cf = Configer(name=name, base="", headDirPath=cnfg, temp=False, reopen=True, clear=False)

    with closing(setupHby(name=name, base=base, bran=bran, cf=cf, version=version)) as hby:
        proxyHab = hby.habByName(proxy) if proxy is not None else None
        swain = Anchorer.start(hby=hby, proxy=proxyHab, version=version, kind=kind).proxy()
        postman = Poster.start(hby=hby, version=version, kind=kind).proxy()
        kwa = dict(version=version, gvrsn=version, kind=kind) if version is not None else {}
        MailboxDirector.start(hby=hby, topics=['/receipt', "/replay", "/reply"], **kwa)

        hab = hby.makeHab(name=alias, **inits)

        if hab.kever.delpre:
            swain.delegation(pre=hab.pre, sn=0, version=version).get()
            print("Waiting for delegation approval...")
            number = Number(num=hab.kever.sn, code=NumDex.Huge)
            hby.until(lambda: delegated(hby, hab.kever.prefixer, number))

        elif hab.kever.wits:
            print("Waiting for witness receipts...")
            if endpoint:
                Receiptor.start(hby=hby).proxy().receipt(hab.pre, sn=0).get()
            else:
                WitnessReceiptor.start(hby=hby).proxy().receipt(hab.pre).get()

        if hab.kever.delpre:
            sender = proxyHab if proxyHab is not None else hab
            delivered(postman.sendEventToDelegator(hab=hab, sender=sender, fn=hab.kever.sn))

        print(f'Prefix  {hab.pre}')
        for idx, verfer in enumerate(hab.kever.verfers):
            print(f'\tPublic key {idx + 1}:  {verfer.qb64}')
        print()
