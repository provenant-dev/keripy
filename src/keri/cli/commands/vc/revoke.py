# -*- encoding: utf-8 -*-
"""
keri.kli.commands module

"""
import argparse

from ...common import Parsery, setupHby, closing, contactPrefix, delivered, flush

from ....kering import ValidationError, Ilks, Vrsn_1_0
from ....app import (MailboxDirector, Counselor, Multiplexor, Poster, Notifier, GroupHab,
                     multisigRevokeExn)
from ....app.grouping import loadHandlers

from ....core import SealEvent, Seqner, SerderKERI
from ....peer import Exchanger
from ....vdr import Regery, Registrar, Verifier
from ....vdr.credentialing import registered


parser = argparse.ArgumentParser(description='Revoke a verifiable credential',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: revokeCredential(args))
parser.add_argument('--registry-name', '-r', help='Human readable name for registry, defaults to name of Habitat',
                    default=None)
parser.add_argument('--alias', '-a', help='human readable alias for the new identifier prefix', required=True)
parser.add_argument('--said', help='is SAID vc content qb64')
parser.add_argument('--send', help='alias of contact to send the revocation events to (can be repeated)',
                    required=False, action="append")
parser.add_argument("--time", help="timestamp for the revocation", required=False, default=None)


def revokeCredential(args):
    """ Command line handler for revoking a credential """
    revoke(name=args.name, alias=args.alias, said=args.said, base=args.base, bran=args.bran,
           registryName=args.registry_name, timestamp=args.time, send=args.send)


def revoke(name, alias, said, base, bran, registryName, send, timestamp):
    """ Revoke a credential, wait until that is complete and tell the issuee

    Parameters:
        name (str): name of the keystore
        alias (str): of the local identifier that issued the credential
        said (str): qb64 SAID of the credential
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        registryName (str): local name of the registry of the credential
        send (list|None): contact aliases or qb64 identifier prefixes to tell too
        timestamp (str|None): ISO 8601 datetime of the revocation. None means now
    """
    hby = setupHby(name=name, base=base, bran=bran)
    rgy = Regery(hby=hby, name=name, base=base)
    with closing(hby, rgy):
        issuer = hby.habByName(alias)
        counselor = Counselor.start(hby=hby).proxy()
        registrar = Registrar.start(hby=hby, rgy=rgy, counselor=counselor).proxy()
        verifier = Verifier(hby=hby, reger=rgy.reger)
        postman = Poster.start(hby=hby).proxy()

        mux = Multiplexor(hby, notifier=Notifier(hby))
        exc = Exchanger(hby=hby, handlers=[])
        loadHandlers(exc, mux)
        MailboxDirector.start(hby=hby, topics=["/receipt", "/multisig", "/credential"],
                              verifier=verifier, exc=exc)

        registry = rgy.registryByName(registryName)
        if registry is None:
            print(f"invalid registry name {registryName}")
            return

        creder = verifier.reger.creds.get(keys=(said,))
        if creder is None:
            print(f"invalid credential SAID {said}")
            return

        kwargs = dict()
        if timestamp is not None:
            kwargs['dt'] = timestamp

        hab = registry.hab
        state = registry.tever.vcState(vci=creder.said)
        if state is None or state.et not in (Ilks.iss, Ilks.rev):
            raise ValidationError(f"credential {creder.said} not is correct state for revocation")

        rserder = registry.revoke(said=creder.said, **kwargs)

        rseal = SealEvent(rserder.ked["i"], Seqner(snh=rserder.ked["s"]).snh, rserder.said)
        rseal = dict(i=rseal.i, s=rseal.s, d=rseal.d)

        if registry.estOnly:
            anc = hab.rotate(data=[rseal], framed=True)
        else:
            anc = hab.interact(data=[rseal], framed=True)

        aserder = SerderKERI(raw=bytes(anc))
        registrar.revoke(creder, rserder, aserder).get()

        sendings = []
        if isinstance(issuer, GroupHab):
            smids = issuer.db.signingMembers(pre=issuer.pre)
            smids.remove(issuer.mhab.pre)

            for recp in smids:  # this goes to other participants only as a signaling mechanism
                exn, atc = multisigRevokeExn(ghab=issuer, said=creder.said, rev=rserder.raw,
                                             anc=anc, version=Vrsn_1_0)
                sendings.append(postman.send(src=issuer.mhab.pre,
                                             dest=recp,
                                             topic="multisig",
                                             serder=exn,
                                             attachment=atc))

        hby.until(lambda: registered(rgy, creder.said, sn=1))

        recps = [creder.iseaid] if creder.iseaid is not None else []
        if send is not None:
            recps.extend(send)

        senderHab = issuer.mhab if isinstance(issuer, GroupHab) else issuer

        if len(recps) > 0:
            msgs = []
            for cloner in (hby.db.clonePreIter(pre=creder.israid),
                           rgy.reger.clonePreIter(pre=creder.said)):
                for msg in cloner:
                    serder = SerderKERI(raw=msg)
                    msgs.append((serder, msg[serder.size:]))

            tellings = []
            for contact in recps:
                recp = contactPrefix(hby, contact)
                for (serder, atc) in msgs:
                    tellings.append(postman.send(src=senderHab.pre, dest=recp,
                                                 topic="credential", serder=serder,
                                                 attachment=atc))
            delivered(*tellings)

        flush(*sendings)
