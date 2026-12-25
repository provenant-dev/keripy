# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse

from ....help import ogler

from ...common import Parsery, existingHab

from ....kering import Roles
from ....app import Organizer, GroupHab, StreamPoster
from ....core import SerderKERI


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Add AID or Alias to list of AIDs for a watcher to watch',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: add(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to whom the credential was issued',
                    required=True)
parser.add_argument("--watcher", '-w', help="the watcher AID or alias to add to", required=True)
parser.add_argument("--watched", '-W', help="the watched AID or alias to add")


def add(args):
    """ Command line handler for adding an identifier to those a watcher watches """
    addWatched(name=args.name, alias=args.alias, base=args.base, bran=args.bran,
               watcher=args.watcher, watched=args.watched)


def addWatched(name, alias, base, bran, watcher, watched):
    """ Authorize a watcher and ask it to watch an identifier

    Parameters:
        name (str): name of the keystore
        alias (str): of the local identifier
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        watcher (str): contact alias or qb64 identifier prefix of the watcher
        watched (str): contact alias or qb64 identifier prefix to watch
    """
    with existingHab(name=name, alias=alias, base=base, bran=bran) as (hby, hab):
        wat = _find(hby, watcher)
        if not wat:
            raise ValueError(f"unknown watcher {watcher}")

        watd = _find(hby, watched)
        if not watd:
            raise ValueError(f"unknown watched {watched}")

        oobi = None
        for (key,), obr in hby.db.roobi.getTopItemIter():
            if obr.cid == watd:
                oobi = key

        if not oobi:
            raise ValueError(f"no valid oobi for watched {watd}")

        if isinstance(hab, GroupHab):
            raise ValueError("watchers for multisig AIDs not currently supported")

        ender = hab.db.ends.get(keys=(hab.pre, Roles.watcher, wat))
        if not ender or not ender.allowed:
            msg = hab.reply(route="/end/role/add",
                            data=dict(cid=hab.pre, role=Roles.watcher, eid=wat))
            hab.psr.parseOne(ims=msg)

        postman = StreamPoster(hby=hby, hab=hab, recp=wat, topic="reply")
        for msg in hab.db.cloneDelegation(hab.kever):
            serder = SerderKERI(raw=msg)
            postman.send(serder=serder, attachment=msg[serder.size:])

        for msg in hab.db.clonePreIter(pre=hab.pre, gvrsn=postman.version):
            serder = SerderKERI(raw=msg)
            postman.send(serder=serder, attachment=msg[serder.size:])

        data = dict(cid=hab.pre,
                    oid=watd,
                    oobi=oobi)

        msg = hab.reply(route=f"/watcher/{wat}/add", data=data)
        hab.psr.parseOne(ims=bytes(msg))
        rpy = SerderKERI(raw=msg)
        postman.send(serder=rpy, attachment=msg[rpy.size:])

        postman.deliver()

        print(f"Request to add {watd} to watcher {wat} submitted.")


def _find(hby, name):
    """Returns qb64 identifier prefix of a known identifier or contact, else None"""
    if name in hby.kevers:
        return name
    contacts = Organizer(hby=hby).findExact("alias", name)
    return contacts[0]['id'] if len(contacts) == 1 else None
