# -*- encoding: utf-8 -*-
"""
keri.kli.commands.multisig module

"""

import argparse
from ordered_set import OrderedSet as oset

from ....help import ogler

from ...common import (Parsery, config, addRotationArgs, setupHby, printIdentifier,
                       parseVersion, closing, delivered, flush, propose)

from ....kering import ConfigurationError, Kinds, Vrsn_1_0
from ....app import (Notifier, Multiplexor, Counselor, MailboxDirector, Poster,
                     multisigRotateExn)
from ....app.grouping import loadHandlers

from ....core import Prefixer, Number, Diger, SerderKERI
from ....db import dgKey
from ....peer import Exchanger


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Begin or join a rotation of a group identifier',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: rotateGroupIdentifier(args))
parser.add_argument('--alias', '-a', help='human readable alias for the local identifier prefix', required=True)
parser.add_argument("--smids", "-s", help="List of other participant qb64 identifiers with signing authority in "
                                          "rotation event",
                    action="append", required=False, default=None)
parser.add_argument("--rmids", help="List of other participant qb64 identifiers with rotation authority in rotation "
                                    "event",
                    action="append", required=False, default=None)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the group rotation event, such as 1.0 or 2.0')

addRotationArgs(parser)


def rotateGroupIdentifier(args):
    """
    Performs a rotation on the group identifier specified as an argument.  The identifier prefix of the environment
    represented by the name parameter must be a member of the group identifier.  This command will perform a rotation
    of the local identifier if the sequence number of the local identifier is the same as the group identifier sequence
    number.  It will wait for all other members of the group to achieve the same sequence number (group + 1) and then
    publish the signed rotation event for the group identifier to all witnesses and wait for receipts.

    Parameters:
        args (parseargs):  command line parameters

    """

    data = config.parseData(args.data) if args.data is not None else None
    hby = setupHby(name=args.name, base=args.base, bran=args.bran, version=args.version)
    with closing(hby):
        rotateGroup(hby=hby, alias=args.alias, smids=args.smids, rmids=args.rmids,
                    wits=args.witnesses, cuts=args.cuts, adds=args.witness_add,
                    isith=args.isith, nsith=args.nsith, toad=args.toad, data=data,
                    version=args.version)


def rotateGroup(hby, alias, smids=None, rmids=None, isith=None, nsith=None, toad=None, wits=None,
                cuts=None, adds=None, data: list = None, version=None):
    """ Create a rotation event of a group identifier and wait for the other members

    Parameters:
        hby (Habery): with the group identifier
        alias (str): of the group identifier
        smids (list|None): signing members, each qb64 identifier prefix with optional
            :sn of the event that has the key to use. None means the current ones
        rmids (list|None): rotation members, given as in smids. None means smids
        isith (str|None): signing threshold
        nsith (str|None): next signing threshold
        toad (int|None): threshold of witness receipts
        wits (list|None): qb64 identifier prefixes of all witnesses after the rotation.
            Can not be combined with cuts and adds
        cuts (list|None): qb64 identifier prefixes of witnesses to remove
        adds (list|None): qb64 identifier prefixes of witnesses to add
        data (list|None): of dicts to anchor
        version (Versionage|None): protocol version of messages
    """
    cuts = cuts if cuts is not None else []
    adds = adds if adds is not None else []
    kwa = dict(version=version, gvrsn=version) if version is not None else {}

    mux = Multiplexor(hby, notifier=Notifier(hby))
    exc = Exchanger(hby=hby, handlers=[])
    loadHandlers(exc, mux)
    counselor = Counselor.start(hby=hby, version=version, kind=Kinds.json).proxy()
    postman = Poster.start(hby=hby, version=version, kind=Kinds.json).proxy()

    ghab = hby.habByName(name=alias)
    if ghab is None:
        raise ConfigurationError(f"Alias {alias} is invalid")

    signers = smids if smids is not None else ghab.smids
    rotators = rmids if rmids is not None else signers

    if wits:
        if adds or cuts:
            raise ConfigurationError("you can only specify witnesses or cuts and add")
        ewits = ghab.kever.wits

        # wits= [a,b,c]  wits=[b, z]
        cuts = set(ewits) - set(wits)
        adds = set(wits) - set(ewits)

    smids = []
    merfers = []
    for smid in signers:
        match smid.split(':'):
            case [mid]:  # Only prefix provided, assume latest event
                if mid not in hby.kevers:
                    raise ConfigurationError(f"unknown signing member {mid}")

                mkever = hby.kevers[mid]  # get key state for given member
                merfers.append(mkever.verfers[0])
                smids.append(mid)

            case [mid, sn]:
                if mid not in hby.kevers:
                    raise ConfigurationError(f"unknown signing member {mid}")

                dig = hby.db.kels.getLast(keys=mid, on=int(sn))
                if dig is None:
                    raise ConfigurationError(f"non-existant event {sn} for signing member {mid}")
                dig = dig.encode("utf-8")  # convert it from str to bytes because we're calling bytes(dig)
                if (serder := hby.db.evts.get(keys=(mid, bytes(dig)))) is None or not serder.estive:
                    raise ConfigurationError(f"invalid event {sn} for signing member {mid}")

                merfers.append(serder.verfers[0])
                smids.append(mid)

            case _:
                raise ConfigurationError(f"invalid smid representation {smid}")

    migers = []
    rmids = []
    for rmid in rotators:
        match rmid.split(':'):
            case [mid]:  # Only prefix provided, assume latest event
                if mid not in hby.kevers:
                    raise ConfigurationError(f"unknown rotation member {mid}")

                mkever = hby.kevers[mid]  # get key state for given member
                migers.append(mkever.ndigers[0])
                rmids.append(mid)

            case [mid, sn]:
                if mid not in hby.kevers:
                    raise ConfigurationError(f"unknown rotation member {mid}")

                dig = hby.db.kels.getLast(keys=mid, on=int(sn))
                if dig is None:
                    raise ConfigurationError(f"non-existant event {sn} for rotation member {mid}")
                dig = dig.encode("utf-8")
                if (serder := hby.db.evts.get(keys=dgKey(mid, bytes(dig)))) is None or not serder.estive:
                    raise ConfigurationError(f"invalid event {sn} for rotation member {mid}")

                migers.append(serder.ndigers[0])
                rmids.append(mid)

            case _:
                raise ConfigurationError(f"invalid rmid representation {rmid}")

    if ghab.mhab.pre not in smids:
        raise ConfigurationError(f"{ghab.mhab.pre} not in signing members {smids} for this event")

    prefixer = Prefixer(qb64=ghab.pre)
    number = Number(sn=ghab.kever.sn+1)
    rot = ghab.rotate(isith=isith, nsith=nsith,
                      toad=toad, cuts=list(cuts), adds=list(adds), data=data,
                      verfers=merfers, digers=migers, framed=True, **kwa)

    rserder = SerderKERI(raw=rot)
    # Create a notification EXN message to send to the other agents
    exn, ims = multisigRotateExn(ghab=ghab,
                                 smids=smids,
                                 rmids=rmids,
                                 rot=bytearray(rot),
                                 version=Vrsn_1_0,
                                 kind=Kinds.json)
    propose(mux, exn, ims)
    # only now, so that proposals of the others for the same event count as approved
    MailboxDirector.start(hby=hby, topics=['/receipt', '/multisig', '/replay'], exc=exc,
                          **(dict(kwa, kind=Kinds.json) if kwa else {}))

    others = list(oset(smids + (rmids or [])))

    others.remove(ghab.mhab.pre)

    # Send event AND notification message to others
    sendings = [postman.send(src=ghab.mhab.pre, dest=recpt, topic="multisig", serder=exn,
                             attachment=bytearray(ims)) for recpt in others]

    counselor.counsel(ghab=ghab, prefixer=prefixer, number=number,
                      diger=Diger(qb64=rserder.said)).get()
    hby.until(lambda: hby.db.cgms.get(keys=(ghab.pre, number.qb64)))

    if ghab.kever.delpre:
        delivered(postman.sendEventToDelegator(hab=ghab, sender=ghab.mhab, fn=ghab.kever.sn))
    flush(*sendings)

    print()
    printIdentifier(hby, ghab.pre)
