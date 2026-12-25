# -*- encoding: utf-8 -*-
"""
keri.kli.commands.multisig module

"""

import argparse
from ordered_set import OrderedSet as oset

from ....help import ogler

from ...common import (Parsery, config, setupHby, printIdentifier, parseVersion, closing,
                       flush, propose)

from ....kering import ConfigurationError, Kinds, Vrsn_1_0
from ....app import (Notifier, Multiplexor, Counselor, MailboxDirector, Poster,
                     multisigInteractExn)
from ....app.grouping import loadHandlers

from ....core import Prefixer, Number, Diger, SerderKERI
from ....peer import Exchanger


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Begin or join a rotation of a group identifier',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: interactGroupIdentifier(args))
parser.add_argument('--alias', '-a', help='human readable alias for the local identifier prefix', required=True)
parser.add_argument('--data', '-d', help='Anchor data, \'@\' allowed', default=[], action="store", required=True)
parser.add_argument("--aids", "-g", help="List of other participant qb64 identifiers to include in interaction event",
                    action="append", required=False, default=None)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the group interaction event, such as 1.0 or 2.0')


def interactGroupIdentifier(args):
    """ Command line handler for proposing an interaction event of a group identifier

    Parameters:
        args(Namespace): parsed command line arguments

    """
    data = config.parseData(args.data) if args.data is not None else None

    interactGroup(name=args.name, alias=args.alias, aids=args.aids, base=args.base,
                  bran=args.bran, data=data, version=args.version)


def interactGroup(name, alias, aids, base, bran, data, version=None):
    """ Create an interaction event of a group identifier and wait for the other members

    Parameters:
        name (str): name of the keystore
        alias (str): of the group identifier
        aids (list|None): qb64 identifier prefixes of the members. None means all signers
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        data (list|None): of dicts to anchor
        version (Versionage|None): protocol version of messages
    """
    kwa = dict(version=version, gvrsn=version) if version is not None else {}

    with closing(setupHby(name=name, base=base, bran=bran, version=version)) as hby:
        postman = Poster.start(hby=hby, version=version, kind=Kinds.json).proxy()
        mux = Multiplexor(hby, notifier=Notifier(hby))
        exc = Exchanger(hby=hby, handlers=[])
        loadHandlers(exc, mux)

        counselor = Counselor.start(hby=hby, version=version, kind=Kinds.json).proxy()

        ghab = hby.habByName(name=alias)
        if ghab is None:
            raise ConfigurationError(f"invalid alias {alias} specified for database {hby.name}")

        aids = aids if aids is not None else ghab.smids
        ixn = ghab.interact(data=data, framed=True, **kwa)
        serder = SerderKERI(raw=ixn)

        exn, ims = multisigInteractExn(ghab=ghab, aids=aids, ixn=ixn,
                                       version=Vrsn_1_0, kind=Kinds.json)

        propose(mux, exn, ims)
        # only now, so that proposals of the others for the same event count as approved
        MailboxDirector.start(hby=hby, topics=['/receipt', '/multisig'], exc=exc,
                              **(dict(kwa, kind=Kinds.json) if kwa else {}))

        others = list(oset(ghab.smids + (ghab.rmids or [])))
        others.remove(ghab.mhab.pre)
        # send notification to other participants as a signalling mechanism
        sendings = [postman.send(src=ghab.mhab.pre, dest=recpt, topic="multisig", serder=exn,
                                 attachment=ims) for recpt in others]

        prefixer = Prefixer(qb64=ghab.pre)
        number = Number(sn=serder.sn)
        diger = Diger(qb64b=serder.saidb)
        counselor.counsel(prefixer=prefixer, number=number, diger=diger, ghab=ghab).get()

        hby.until(lambda: hby.db.cgms.get(keys=(prefixer.qb64, number.qb64)))
        flush(*sendings)

        print()
        printIdentifier(hby, ghab.pre)
