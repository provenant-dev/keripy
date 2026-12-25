# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse

from ....help import ogler

from ...common import setupHby, Parsery, parseVersion, closing, flush

from ....kering import ConfigurationError, Kinds, Version, Vrsn_1_0
from ....app import (GroupHab, Multiplexor, MailboxDirector,
                     Poster, WitnessPublisher, Notifier,
                     multisigRpyExn)
from ....app.grouping import loadHandlers

from ....core import Parser
from ....peer import Exchanger


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Add new endpoint role authorization.', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: add_end(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument("--role", "-r", help="KERI enpoint authorization role.",
                    required=True)
parser.add_argument("--eid", "-e", help="qualified base64 of AID to authorize with new role for the AID identified "
                                        "by alias",
                    required=True)
parser.add_argument("--time", help="timestamp for the end auth", required=False, default=None)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the endpoint role reply, such as 1.0 or 2.0')


def add_end(args):
    """ Command line tool for adding endpoint role authorizations """
    addRole(name=args.name, base=args.base, alias=args.alias, bran=args.bran, role=args.role,
            eid=args.eid, timestamp=args.time, version=args.version)


def addRole(name, base, alias, bran, role, eid, timestamp=None, version=None):
    """ Create a signed endpoint role authorization, wait until it is accepted and send
    it to the witnesses

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        alias (str): of the local identifier that authorizes
        bran (str): passcode of the keystore
        role (str): to authorize eid in
        eid (str): qb64 identifier prefix of the endpoint provider
        timestamp (str|None): ISO 8601 datetime of the authorization. None means now
        version (Versionage|None): protocol version of messages
    """
    replyKwargs = dict(version=version, gvrsn=version, kind=Kinds.json) if version is not None else {}

    with closing(setupHby(name=name, base=base, bran=bran, version=version)) as hby:
        hab = hby.habByName(alias)
        if hab is None:
            raise ConfigurationError(f"unknown alias={alias}")

        witpub = WitnessPublisher.start(hby=hby).proxy()
        postman = Poster.start(hby=hby, version=version, kind=Kinds.json).proxy()
        mux = Multiplexor(hby, notifier=Notifier(hby))
        exc = Exchanger(hby=hby, handlers=[])
        loadHandlers(exc, mux)

        data = dict(cid=hab.pre, role=role, eid=eid)
        msg = hab.reply(route="/end/role/add", data=data, stamp=timestamp, **replyKwargs)

        parser = Parser(version=version if version is not None else Version)
        parser.parse(ims=bytes(msg), kvy=hab.kvy, rvy=hab.rvy)

        sendings = []
        if isinstance(hab, GroupHab):
            smids = hab.db.signingMembers(pre=hab.pre)
            smids.remove(hab.mhab.pre)

            for recp in smids:  # this goes to other participants only as a signaling mechanism
                exn, atc = multisigRpyExn(ghab=hab, rpy=msg,
                                          version=Vrsn_1_0, kind=Kinds.json)

                # log own proposal so that it counts with those of the others
                local = Parser(version=exn.pvrsn).parse(ims=bytearray(exn.raw + atc),
                                                        framed=True,
                                                        processive=False)[0]
                exc.logEvent(serder=local.serder, pathed=local.ptds,
                             tsgs=local.tsgs, cigars=local.cigars,
                             essrs=local.essrs)
                mux.add(local.serder)
                sendings.append(postman.send(src=hab.mhab.pre,
                                             dest=recp,
                                             topic="multisig",
                                             serder=exn,
                                             attachment=atc))

        # only now, so that proposals of the others for the same event count as approved
        MailboxDirector.start(hby=hby, topics=["/receipt", "/multisig", "/replay"], exc=exc,
                              **replyKwargs)

        hby.until(lambda: hab.loadEndRole(cid=hab.pre, role=role, eid=eid, gvrsn=version))

        witpub.publish(pre=hab.pre, msg=bytes(msg)).get()
        flush(*sendings)

        print(f"End role authorization added for role {role}")
