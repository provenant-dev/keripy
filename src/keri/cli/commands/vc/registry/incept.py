import argparse
import sys

from .....help import ogler

from ....common import Parsery, setupHby, closing, flush

from .....app import (GroupHab, Notifier, MailboxDirector, Multiplexor, Counselor, Poster,
                      multisigRegistryInceptExn)
from .....app.grouping import loadHandlers

from .....kering import Vrsn_1_0, Kinds
from .....core import SerderKERI, SealEvent
from .....peer import Exchanger
from .....vdr import Regery, Registrar
from .....acting import Sweeper
from .....vdr.credentialing import registered


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Initialize a new credential registry',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: registryIncept(args))
parser.add_argument('--registry-name', '-r', help='Human readable name for registry, defaults to name of Habitat',
                    default=None)
parser.add_argument('--nonce', help='Unique random value to seed the credential registry',
                    default=None, required=False)
parser.add_argument("--no-backers", "-nb", help="do not allow setting up backers different from the anchoring KEL "
                                                "witnesses", default=True, action="store")
parser.add_argument('--backers', help='New set of backers different from the anchoring KEL witnesses.  Can '
                                      'appear multiple times', metavar="<prefix>", default=[], action="append",
                    required=False)
parser.add_argument("--establishment-only", "-eo", help="Only allow establishment events for the anchoring events of "
                                                        "this registry", default=False, action="store")
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument('--usage', '-u', help='For multisig issuers, a message to other participants about how this'
                                          ' registry is to be used',
                    default=None)


def registryIncept(args):
    """ Command line handler for creating a credential registry """
    if args.no_backers and args.backers:
        print("--no-backers and --backers can not both be provided")
        sys.exit(-1)

    registryName = args.registry_name if args.registry_name is not None else args.alias
    inceptRegistry(name=args.name, base=args.base, alias=args.alias, bran=args.bran,
                   registryName=registryName, nonce=args.nonce,
                   estOnly=args.establishment_only, noBackers=args.no_backers,
                   baks=args.backers, usage=args.usage)


def inceptRegistry(name, base, alias, bran, registryName, nonce, estOnly, noBackers, baks, usage,
                   toad=None, vcp=None):
    """ Create a credential registry, anchor it and wait until that is complete

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        alias (str): of the local identifier that controls the registry
        bran (str): passcode of the keystore
        registryName (str): local name for the registry
        nonce (str|None): qb64 random salt. None means make one
        estOnly (bool): True means anchor in rotation instead of interaction events
        noBackers (bool): True means the registry has no backers of its own
        baks (list): qb64 identifier prefixes of backers
        usage (str|None): description of the registry for the members of a group
            identifier. None means ask
        toad (int|None): threshold of backers
        vcp (SerderKERI|None): registry inception event. None means make one
    """
    hby = setupHby(name=name, base=base, bran=bran)
    rgy = Regery(hby=hby, name=name, base=base)
    with closing(hby, rgy):
        counselor = Counselor.start(hby=hby).proxy()
        postman = Poster.start(hby=hby).proxy()

        mux = Multiplexor(hby, notifier=Notifier(hby))
        exc = Exchanger(hby=hby, handlers=[])
        loadHandlers(exc, mux)
        MailboxDirector.start(hby=hby, topics=["/receipt", "/multisig", "/replay"], exc=exc,
                              kind=Kinds.json)
        registrar = Registrar.start(hby=hby, rgy=rgy, counselor=counselor).proxy()

        hab = hby.habByName(alias)
        if hab is None:
            raise ValueError(f"{alias} is not a valid AID alias")

        registry = rgy.makeRegistry(name=registryName, prefix=hab.pre, nonce=nonce,
                                    noBackers=noBackers, baks=baks, estOnly=estOnly, toad=toad,
                                    vcp=vcp)

        rseal = SealEvent(registry.regk, "0", registry.regd)
        rseal = dict(i=rseal.i, s=rseal.s, d=rseal.d)
        if estOnly:
            anc = hab.rotate(data=[rseal], framed=True)
        else:
            anc = hab.interact(data=[rseal], framed=True)

        aserder = SerderKERI(raw=bytes(anc))
        registrar.incept(iserder=registry.vcp, anc=aserder).get()

        sendings = []
        if isinstance(hab, GroupHab):
            if usage is None:
                usage = input("Please enter a description of the credential registry: ")

            smids = hab.db.signingMembers(pre=hab.pre)
            smids.remove(hab.mhab.pre)

            for recp in smids:  # this goes to other participants only as a signaling mechanism
                exn, atc = multisigRegistryInceptExn(ghab=hab, vcp=registry.vcp.raw, anc=anc,
                                                     usage=usage, version=Vrsn_1_0)
                sendings.append(postman.send(src=hab.mhab.pre,
                                             dest=recp,
                                             topic="multisig",
                                             serder=exn,
                                             attachment=atc))

        Sweeper.start(rgy, db=hby.db)
        hby.until(lambda: registered(rgy, registry.regk, sn=0))
        flush(*sendings)

        print("Registry:  {}({}) \n\tcreated for Identifier Prefix:  {}".format(registryName,
                                                                                registry.regk,
                                                                                hab.pre))
