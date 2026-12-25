import argparse
import sys
import json
from typing import Optional

from ....help import ogler

from ...common import closing, contactPrefix, flush, setupHby
from ...common.parsing import Parsery

from ....kering import ConfigurationError, Vrsn_1_0

from ....app import (MailboxDirector, GroupHab, Counselor, Multiplexor, Poster, Notifier,
                     serialize, multisigIssueExn)
from ....app.grouping import loadHandlers

from ....core import (Prefixer, Number, Diger, SealEvent,
                      SerderKERI, SerderACDC, NumDex)

from ....help import helping
from ....peer import Exchanger
from ....vdr import Regery, Registrar, Credentialer, Verifier
from ....acting import Sweeper
from ....vdr.credentialing import credentialed


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Issue a verifiable credential',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: issueCredential(args))
parser.add_argument('--registry-name', '-r', help='Human readable name for registry, defaults to name of Habitat',
                    default=None)
parser.add_argument('--schema', '-s', help='qb64 SAID of Schema to issue',
                    default=None, required=False)
parser.add_argument('--edges', '-e', help='AC/DC Edge links',
                    default=None)
parser.add_argument('--rules', help='AC/DC Rules Section',
                    default=None)
parser.add_argument('--recipient', '-R', help='alias or qb64 identifier prefix of the recipient of the credential',
                    default=None)
parser.add_argument('--data', '-d', help='Credential data, \'@\' allowed', default=None, action="store", required=False)
parser.add_argument('--credential', help='Full credential, \'@\' allowed', default=None, action="store",
                    required=False)
parser.add_argument('--alias', '-a', help='human readable alias for issuer of the new credential', required=True)
parser.add_argument("--private", help="flag to indicate if this credential needs privacy preserving features",
                    action="store_true")
parser.add_argument("--private-credential-nonce", help="nonce for vc",
                    action="store")
parser.add_argument("--private-subject-nonce", help="nonce for subject",
                    action="store")
parser.add_argument("--time", help="timestamp for the credential creation", required=False, default=None)


def issueCredential(args):
    name = args.name
    data = None
    rules = None
    edges = None
    credential = None
    if args.data is not None:
        try:
            if args.data.startswith("@"):
                f = open(args.data[1:], "r")
                data = json.load(f)
            else:
                data = json.loads(args.data)
        except json.JSONDecodeError:
            raise ConfigurationError("data supplied must be value JSON to issue in a credential")

        if args.edges is not None:
            try:
                if args.edges.startswith("@"):
                    f = open(args.edges[1:], "r")
                    edges = json.load(f)
                else:
                    edges = json.loads(args.edges)
            except json.JSONDecodeError:
                raise ConfigurationError("edges supplied must be value JSON to issue in a credential")
        if args.rules is not None:
            try:
                if args.rules.startswith("@"):
                    f = open(args.rules[1:], "r")
                    rules = json.load(f)
                else:
                    rules = json.loads(args.rules)
            except json.JSONDecodeError:
                raise ConfigurationError("rules supplied must be value JSON to issue in a credential")
    elif args.credential is not None:
        try:
            if args.credential.startswith("@"):
                f = open(args.credential[1:], "r")
                credential = json.load(f)
            else:
                credential = json.loads(args.credential)
        except json.JSONDecodeError:
            raise ConfigurationError("data supplied must be value JSON to issue in a credential")
    else:
        raise ConfigurationError("credential or data supplied must be value JSON to issue in a credential")

    issue(name=name,
          alias=args.alias,
          base=args.base,
          bran=args.bran,
          registryName=args.registry_name,
          schema=args.schema,
          recipient=args.recipient,
          data=data,
          edges=edges,
          rules=rules,
          credential=credential,
          timestamp=args.time,
          private=args.private,
          private_credential_nonce=args.private_credential_nonce,
          private_subject_nonce=args.private_subject_nonce)


def issue(name, alias, base, bran, registryName=None, schema=None, edges=None, recipient=None,
          data=None, rules=None, credential=None, timestamp=None, private: bool = False,
          private_credential_nonce: Optional[str] = None,
          private_subject_nonce: Optional[str] = None):
    """ Create a credential, or take one that is given, anchor its issuance and wait until
    that is complete

    Parameters:
        name (str): name of the keystore
        alias (str): of the local identifier that issues
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        registryName (str): local name of the registry to issue from
        schema (str): qb64 SAID of the schema
        edges (dict|None): edge section
        recipient (str|None): contact alias or qb64 identifier prefix of the issuee
        data (dict|None): credential data
        rules (dict|None): rule section
        credential (dict|None): full credential to issue when joining a multisig issuance
        timestamp (str|None): ISO 8601 datetime of issuance. None means now
        private (bool): apply nonce used for privacy preserving ACDC
        private_credential_nonce (Optional[str]): nonce used for privacy vc
        private_subject_nonce (Optional[str]): nonce used for subject

    """
    if schema is not None and schema == "":
        raise ConfigurationError("--schema value must not be empty.  Provide a valid qb64 SAID.")

    hby = setupHby(name=name, base=base, bran=bran)
    rgy = Regery(hby=hby, name=name, base=base)
    with closing(hby, rgy):
        issuer = hby.habByName(alias)
        if issuer is None:
            raise ValueError(f"invalid alias {alias}")

        counselor = Counselor.start(hby=hby).proxy()
        registrar = Registrar.start(hby=hby, rgy=rgy, counselor=counselor).proxy()
        postman = Poster.start(hby=hby).proxy()

        mux = Multiplexor(hby, notifier=Notifier(hby))
        exc = Exchanger(hby=hby, handlers=[])
        loadHandlers(exc, mux)

        verifier = Verifier(hby=hby, reger=rgy.reger)
        MailboxDirector.start(hby=hby, topics=["/receipt", "/multisig", "/credential"],
                              verifier=verifier, exc=exc)
        credentialer = Credentialer.start(hby=hby, rgy=rgy, registrar=registrar,
                                          verifier=verifier).proxy()

        try:
            if credential is None:
                recp = contactPrefix(hby, recipient) if recipient is not None else None

                if timestamp is not None:
                    data["dt"] = timestamp

                creder = credentialer.create(regname=registryName,
                                             recp=recp,
                                             schema=schema,
                                             source=edges,
                                             rules=rules,
                                             data=data,
                                             private=private,
                                             private_credential_nonce=private_credential_nonce,
                                             private_subject_nonce=private_subject_nonce).get()
            else:
                creder = SerderACDC(sad=credential)
                credentialer.validate(creder=creder).get()

        except ConfigurationError as e:
            print(f"error issuing credential {e}")
            sys.exit(-1)

        registry = rgy.registryByName(registryName)
        hab = registry.hab

        dt = creder.attrib["dt"] if "dt" in creder.attrib else helping.nowIso8601()
        iserder = registry.issue(said=creder.said, dt=dt)

        rseal = SealEvent(iserder.pre, iserder.snh, iserder.said)
        rseal = dict(i=rseal.i, s=rseal.s, d=rseal.d)

        if registry.estOnly:
            anc = hab.rotate(data=[rseal], framed=True)

        else:
            anc = hab.interact(data=[rseal], framed=True)

        aserder = SerderKERI(raw=anc)
        credentialer.issue(creder, iserder).get()
        registrar.issue(creder, iserder, aserder).get()

        acdc = serialize(creder, Prefixer(qb64=iserder.pre),
                         Number(num=iserder.sn, code=NumDex.Huge),
                         Diger(qb64=iserder.said))

        sendings = []
        if isinstance(issuer, GroupHab):
            smids = issuer.db.signingMembers(pre=issuer.pre)
            smids.remove(issuer.mhab.pre)

            exn, atc = multisigIssueExn(ghab=issuer, acdc=acdc, iss=iserder.raw, anc=anc,
                                        version=Vrsn_1_0)
            # this goes to other participants only as a signaling mechanism
            sendings = [postman.send(src=issuer.mhab.pre, dest=recp, topic="multisig",
                                     serder=exn, attachment=atc) for recp in smids]

        Sweeper.start(rgy, db=hby.db)
        hby.until(lambda: credentialed(rgy, creder.said))
        flush(*sendings)

        print(f"{creder.said} has been created.")
