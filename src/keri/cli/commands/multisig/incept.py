# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands.multisig module

"""

import argparse
import json
from json import JSONDecodeError
from ordered_set import OrderedSet as oset

import sys
from ....help import ogler

from ....kering import ConfigurationError, Kinds, Version, Versionage, Vrsn_1_0
from ....app import (Notifier, MailboxDirector, Multiplexor, Counselor, Poster,
                     multisigInceptExn)
from ....app.grouping import loadHandlers
from ...common import (Parsery, setupHby, printIdentifier, parseVersion, closing, delivered,
                       flush, propose)
from ....core import Prefixer, Number, Diger
from ....peer import Exchanger

logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Initialize a group identifier prefix',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: inceptMultisig(args))
parser.add_argument('--alias', '-a', help='human readable alias for the local identifier prefix', required=True)
parser.add_argument("--wait", "-w", help="number of seconds to wait for other multisig events, defaults to 10",
                    default=10)

parser.add_argument('--group', '-g', help="Human readable environment reference for group identifier", required=True)
parser.add_argument('--file', '-f', help='Filename to use to create the identifier', default="", required=True)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the group inception event, such as 1.0 or 2.0')


def normalizeOptions(opts):
    """
    Normalize JSON-loaded multisig inception options.
    """
    if isinstance(opts.get("version"), (list, tuple)):
        opts["version"] = Versionage(*opts["version"])
    return opts


def inceptMultisig(args):
    """ Command line handler for proposing the inception of a group identifier

    Parameters:
        args (Namespace): parsed arguments from command line
    """
    try:
        with open(args.file) as f:
            opts = normalizeOptions(json.load(f))
    except FileNotFoundError:
        print("config file", args.file, "not found")
        sys.exit(-1)
    except JSONDecodeError:
        print("config file", args.file, "not valid JSON")
        sys.exit(-1)

    if args.version is not None:
        opts["version"] = args.version

    inceptGroup(name=args.name, base=args.base, alias=args.alias, bran=args.bran,
                group=args.group, wait=args.wait, **opts)


def inceptGroup(name, base, alias, bran, group, wait, aids, rmids=None, version=None, **inits):
    """ Create a group identifier and wait until the other members have signed too

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        alias (str): of the local member of the group
        bran (str): passcode of the keystore
        group (str): alias for the group identifier
        wait (int): not used
        aids (list): qb64 identifier prefixes of the signing members
        rmids (list|None): qb64 identifier prefixes of the rotation members. None means
            the signing members
        version (Versionage|None): protocol version of messages
        inits: other arguments of Habery.makeGroupHab
    """
    kind = inits.get("kind", Kinds.json)
    if version is not None:
        inits["version"] = version

    topics = ['/receipt', '/multisig', '/replay']
    if "delpre" in inits:
        topics.append('/delegate')

    with closing(setupHby(name=name, base=base, bran=bran, version=version)) as hby:
        mux = Multiplexor(hby, notifier=Notifier(hby))
        exc = Exchanger(hby=hby, handlers=[])
        loadHandlers(exc, mux)

        kwa = dict(version=version, gvrsn=version, kind=kind) if version is not None else {}
        counselor = Counselor.start(hby=hby, version=version, kind=kind).proxy()
        postman = Poster.start(hby=hby, version=version, kind=kind).proxy()

        hab = hby.habByName(name=alias)
        if hab is None:
            raise ConfigurationError(f"invalid alias {alias} "
                                     f"specified for database {name}")

        sendings = []
        ghab = hby.habByName(name=group)
        if ghab is None:
            ghab = hby.makeGroupHab(group=group, mhab=hab, smids=aids, rmids=rmids, **inits)

            # Match attachment genus to the event body so v1 group members can parse
            icp = ghab.msgOwnInception(allowPartiallySigned=True,
                                       gvrsn=version if version is not None else Version)

            # Create a notification EXN message to send to the other agents
            exn, ims = multisigInceptExn(ghab.mhab,
                                         smids=ghab.smids,
                                         rmids=ghab.rmids,
                                         icp=icp,
                                         version=Vrsn_1_0,
                                         kind=kind)

            propose(mux, exn, ims)
            # only now, so that proposals of the others for the same event count as approved
            MailboxDirector.start(hby=hby, topics=topics, exc=exc, **kwa)

            others = list(oset(aids + (rmids or [])))
            others.remove(ghab.mhab.pre)

            for recpt in others:  # this goes to other participants only as a signaling mechanism
                sendings.append(postman.send(src=ghab.mhab.pre,
                                             dest=recpt,
                                             topic="multisig",
                                             serder=exn,
                                             attachment=ims))

            logger.info(f"Group identifier inception initialized for {ghab.pre}")
            prefixer = Prefixer(qb64=ghab.pre)
            number = Number(sn=0)
            diger = Diger(qb64=prefixer.qb64)
            counselor.counsel(prefixer=prefixer, number=number, diger=diger, ghab=ghab).get()

        else:  # already proposed, so only wait
            MailboxDirector.start(hby=hby, topics=topics, exc=exc, **kwa)
            prefixer = Prefixer(qb64=ghab.pre)
            number = Number(sn=0)

        hby.until(lambda: hby.db.cgms.get(keys=(prefixer.qb64, number.qb64)))

        if ghab.kever.delpre:
            delivered(postman.sendEventToDelegator(hab=ghab, sender=ghab.mhab,
                                                   fn=ghab.kever.sn))
        flush(*sendings)

        print()
        printIdentifier(hby, ghab.pre)
