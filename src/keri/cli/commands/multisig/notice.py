# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse
from ordered_set import OrderedSet as oset

from ....help import ogler

from ...common import Parsery, delivered, existingHby

from ....kering import Ilks, Vrsn_1_0
from ....app import Poster, multisigRotateExn, multisigInceptExn, multisigInteractExn

from ....core import SerderKERI


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Notify other participants of the last event in a group multisig AID',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handler(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument("--config", "-c", help="directory override for configuration data")
parser.add_argument('--aeid', help='qualified base64 of non-transferable identifier prefix for  authentication '
                                   'and encryption of secrets in keystore', default=None)


def handler(args):
    """
    Notify the other participants of the last event of a group identifier

    Parameters:
        args(Namespace): arguments object from command line
    """
    notice(name=args.name, base=args.base, alias=args.alias, bran=args.bran)


def notice(name, base, alias, bran):
    """ Send the last event of a group identifier to the other participants

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        alias (str): of the group identifier
        bran (str): passcode of the keystore
    """
    with existingHby(name=name, base=base, bran=bran) as hby:
        postman = Poster.start(hby=hby).proxy()

        hab = hby.habByName(name=alias)
        if not hab.group:
            return

        (smids, rmids) = hab.members()
        serder = hab.kever.serder
        # Match attachment genus to the event body so v1 group members can parse
        msg = hab.msgOwnEvent(sn=hab.kever.sn, framed=True, gvrsn=serder.pvrsn)
        eserder = SerderKERI(raw=msg)
        atc = bytearray(msg)
        del atc[:eserder.size]
        ilk = serder.ked['t']

        others = list(oset(smids + (rmids or [])))
        others.remove(hab.mhab.pre)

        if ilk in (Ilks.rot,):
            print(f"Sending rot event to {len(others)} participants.")
            exn, ims = multisigRotateExn(ghab=hab, smids=smids, rmids=rmids, rot=msg,
                                         version=Vrsn_1_0)
        elif ilk in (Ilks.icp,):
            print(f"Sending icp event to {len(others)} participants.")
            exn, ims = multisigInceptExn(hab=hab.mhab, smids=smids, rmids=rmids, icp=msg,
                                         version=Vrsn_1_0)
        elif ilk in (Ilks.ixn,):
            print(f"Sending ixn event to {len(others)} participants.")
            exn, ims = multisigInteractExn(ghab=hab, aids=smids, ixn=msg,
                                           version=Vrsn_1_0)
        else:
            raise ValueError(f"unsupport event type={ilk}")

        sendings = []
        for recpt in others:
            sendings.append(postman.send(src=hab.mhab.pre, dest=recpt, topic="multisig",
                                         serder=eserder, attachment=atc))
            sendings.append(postman.send(src=hab.mhab.pre, dest=recpt, topic="multisig",
                                         serder=exn, attachment=ims))
        delivered(*sendings)

        print(f"Notice for event #{serder.sn} ({serder.ked['t']}) sent.")
