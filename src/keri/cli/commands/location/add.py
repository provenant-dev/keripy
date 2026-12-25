# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse
from urllib.parse import urlparse

from ....help import ogler

from ...common import Parsery, setupHby, parseVersion, closing, flush

from .... import ConfigurationError, Kinds, Version, Vrsn_1_0

from ....app import (GroupHab, Multiplexor, WitnessPublisher, Notifier, multisigRpyExn,
                     MailboxDirector, Poster)
from ....app.grouping import loadHandlers

from ....core import Parser
from ....peer import Exchanger


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Add new endpoint location record.', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: add_loc(args))
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument("--url", "-u", help="Location URL",
                    required=True)
parser.add_argument("--eid", "-e", help="qualified base64 of AID to associate a location with, defaults to alias aid ",
                    required=False, default=None)
parser.add_argument("--time", help="timestamp for the end auth", required=False, default=None)
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for the endpoint location reply, such as 1.0 or 2.0')


def add_loc(args):
    """ Command line tool for adding location scheme records """
    addLocation(name=args.name, base=args.base, alias=args.alias, bran=args.bran, url=args.url,
                eid=args.eid, timestamp=args.time, version=args.version)


def addLocation(name, base, alias, bran, url, eid, timestamp=None, version=None):
    """ Create a signed location scheme reply, wait until it is accepted and send it to
    the witnesses

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        alias (str): of the local identifier
        bran (str): passcode of the keystore
        url (str): location
        eid (str|None): qb64 identifier prefix of the endpoint provider. None means that
            of alias
        timestamp (str|None): not used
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
        MailboxDirector.start(hby=hby, topics=["/receipt", "/multisig", "/replay"], exc=exc,
                              **replyKwargs)

        up = urlparse(url)
        eid = eid if eid is not None else hab.pre
        msg = hab.makeLocScheme(url=url, eid=eid, scheme=up.scheme, **replyKwargs)

        parser = Parser(version=version if version is not None else Version)
        parser.parse(ims=bytes(msg), kvy=hab.kvy, rvy=hab.rvy)

        sendings = []
        if isinstance(hab, GroupHab):
            smids = hab.db.signingMembers(pre=hab.pre)
            smids.remove(hab.mhab.pre)

            for recp in smids:  # this goes to other participants only as a signaling mechanism
                exn, atc = multisigRpyExn(ghab=hab, rpy=msg,
                                          version=Vrsn_1_0, kind=Kinds.json)
                sendings.append(postman.send(src=hab.mhab.pre,
                                             dest=recp,
                                             topic="multisig",
                                             serder=exn,
                                             attachment=atc))

        hby.until(lambda: hab.loadLocScheme(scheme=up.scheme, eid=eid, gvrsn=version))

        witpub.publish(pre=hab.pre, msg=bytes(msg)).get()
        flush(*sendings)

        print(f"Location {url} added for aid {eid} with scheme {up.scheme}")
