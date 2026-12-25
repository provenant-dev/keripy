# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse
from dataclasses import dataclass

from ..common import (Parsery, config, addRotationArgs, setupHby, parseVersion, closing,
                      delivered, witnessCodes)

from ...kering import ConfigurationError, Kinds
from ...core import Number, NumDex
from ...app import Receiptor, WitnessReceiptor, MailboxDirector, Anchorer, Poster
from ...app.delegating import delegated


parser = argparse.ArgumentParser(description='Rotate keys',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: rotate(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument('--file', '-f', help='file path of config options (JSON) for rotation', default="", required=False)
parser.add_argument('--next-count', '-C', help='Count of pre-rotated keys (signing keys after next rotation).',
                    default=None, type=int, required=False)
parser.add_argument("--receipt-endpoint", help="Attempt to connect to witness receipt endpoint for witness receipts.",
                    dest="endpoint", action='store_true')
parser.add_argument("--authenticate", '-z', help="Prompt the controller for authentication codes for each witness",
                    action='store_true')
parser.add_argument('--code', help='<Witness AID>:<code> formatted witness auth codes.  Can appear multiple times',
                    default=[], action="append", required=False)
parser.add_argument('--code-time', help='Time the witness codes were captured.', default=None, required=False)

parser.add_argument("--proxy", help="alias for delegation communication proxy", default=None)

parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the rotation event, such as 1.0 or 2.0')

addRotationArgs(parser)


@dataclass
class RotateOptions:
    """
    Configurable options for a rotation performed at the command line.
    Each of the defaults is depended on by the option merge_args_with_file function.
    """
    isith: int | str | list | None
    ncount: int | None
    nsith: int | str | list = '0'
    toad: int = None
    wits: list = None
    witsCut: list = None
    witsAdd: list = None
    data: list = None


def rotate(args):
    """
    Performs a rotation of the identifier of the name and alias

    Parameters:
        args (parseargs): Command line argument
    """
    opts = mergeArgsWithFile(args)

    rotateIdentifier(name=args.name, base=args.base, alias=args.alias, endpoint=args.endpoint,
                     bran=args.bran, wits=opts.wits,
                     cuts=opts.witsCut, adds=opts.witsAdd,
                     isith=opts.isith, nsith=opts.nsith,
                     count=opts.ncount, toad=opts.toad,
                     data=opts.data, proxy=args.proxy, authenticate=args.authenticate,
                     codes=args.code, codeTime=args.code_time, version=args.version)


def emptyOptions():
    """
    Empty rotation options to be used when no file is specified.
    """
    return RotateOptions(
        isith=None, ncount=None
    )


def mergeArgsWithFile(args):
    """
    Combine command line arguments with file based rotation options. Arguments win.

    Parameters:
        args (parseargs): command line arguments

    Returns:
        RotateOptions: combined values
    """
    rotate_opts = config.loadFileOptions(args.file, RotateOptions) if args.file != '' else emptyOptions()

    if args.isith is not None:
        rotate_opts.isith = args.isith
    if args.nsith is not None:
        rotate_opts.nsith = args.nsith
    else:
        rotate_opts.nsith = '1'
    if args.next_count is not None:
        rotate_opts.ncount = int(args.next_count)
    else:
        rotate_opts.ncount = 1
    if args.toad is not None:
        rotate_opts.toad = int(args.toad)

    if len(args.witnesses) > 0:
        rotate_opts.wits = args.witnesses
    if len(args.cuts) > 0:
        rotate_opts.witsCut = args.cuts
    if len(args.witness_add) > 0:
        rotate_opts.witsAdd = args.witness_add

    if args.data is not None:
        rotate_opts.data = config.parseData(args.data)

    return rotate_opts


def rotateIdentifier(name, base, bran, alias, version=None, endpoint=False, isith=None,
                     nsith=None, count=None, toad=None, wits=None, cuts=None, adds=None,
                     data: list = None, proxy=None, authenticate=False, codes=None,
                     codeTime=None):
    """ Rotate the keys of an identifier and wait for witness receipts, or in case of a
    delegated identifier for the approval of the delegator

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        alias (str): of the identifier
        version (Versionage|None): protocol version of messages
        endpoint (bool): True means use the receipts endpoint of witnesses
        isith (str|None): signing threshold
        nsith (str|None): next signing threshold
        count (int|None): number of next keys
        toad (int|None): threshold of witness receipts
        wits (list|None): qb64 identifier prefixes of all witnesses after the rotation.
            Can not be combined with cuts and adds
        cuts (list|None): qb64 identifier prefixes of witnesses to remove
        adds (list|None): qb64 identifier prefixes of witnesses to add
        data (list|None): of dicts to anchor
        proxy (str|None): alias of local identifier that talks to the delegator
        authenticate (bool): True means send an authentication code to each witness
        codes (list|None): codes of the form witness:code. Asks for those of others
        codeTime (str|None): ISO 8601 datetime of codes. None means now
    """
    cuts = cuts if cuts is not None else []
    adds = adds if adds is not None else []
    kwa = dict(version=version, gvrsn=version) if version is not None else {}

    with closing(setupHby(name=name, base=base, bran=bran, version=version)) as hby:
        proxyHab = hby.habByName(proxy) if proxy is not None else None
        swain = Anchorer.start(hby=hby, proxy=proxyHab, version=version, kind=Kinds.json).proxy()
        postman = Poster.start(hby=hby, version=version, kind=Kinds.json).proxy()
        mbx = MailboxDirector.start(hby=hby, topics=['/receipt', "/replay", "/reply"],
                                    **(dict(kwa, kind=Kinds.json) if kwa else {})).proxy()
        receiptor = Receiptor.start(hby=hby).proxy()

        hab = hby.habByName(name=alias)
        if hab is None:
            raise ConfigurationError(f"Alias {alias} is invalid")

        if wits:
            if adds or cuts:
                raise ConfigurationError("you can only specify witnesses or cuts and add")
            ewits = hab.kever.wits

            # wits= [a,b,c]  wits=[b, z]
            cuts = set(ewits) - set(wits)
            adds = set(wits) - set(ewits)

            if endpoint:
                for wit in adds:
                    receiptor.catchup(hab.pre, wit).get()

        hab.rotate(isith=isith, nsith=nsith, ncount=count, toad=toad,
                   cuts=list(cuts), adds=list(adds),
                   data=data, framed=True, **kwa)

        auths = witnessCodes(hab.kever.wits, codes, codeTime) if authenticate else {}

        if hab.kever.delpre:
            swain.delegation(pre=hab.pre, sn=hab.kever.sn, auths=auths, proxy=proxyHab).get()
            print("Waiting for delegation approval...")
            number = Number(num=hab.kever.sn, code=NumDex.Huge)
            hby.until(lambda: delegated(hby, hab.kever.prefixer, number))

        elif hab.kever.wits:
            if endpoint:
                receiptor.receipt(hab.pre, sn=hab.kever.sn, auths=auths).get()
            else:
                for wit in adds:
                    mbx.addPoller(hab, witness=wit).get()

                print("Waiting for witness receipts...")
                witReceiptor = WitnessReceiptor.start(hby=hby, auths=auths).proxy()
                witReceiptor.receipt(hab.pre).get()

        if hab.kever.delpre:
            sender = proxyHab if proxyHab is not None else hab
            delivered(postman.sendEventToDelegator(hab=hab, sender=sender, fn=hab.kever.sn))

        print(f'Prefix  {hab.pre}')
        print(f'New Sequence No.  {hab.kever.sn}')
        for idx, verfer in enumerate(hab.kever.verfers):
            print(f'\tPublic key {idx + 1}:  {verfer.qb64}')
