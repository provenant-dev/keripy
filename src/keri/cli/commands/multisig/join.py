# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands.multisig module

"""
import argparse
import json
from ordered_set import OrderedSet as oset

from ....help import ogler
from prettytable import PrettyTable

from ...common import (Parsery, setupHby, printIdentifier, parseVersion, closing, delivered,
                       propose)

from ....kering import (TraitCodex, ConfigurationError,
                        Kinds, MissingAnchorError, Version, Vrsn_1_0)
from ....app import (MailboxDirector, Notifier, Multiplexor, Counselor, Organizer, Poster,
                     multisigInceptExn, multisigInteractExn, multisigRotateExn,
                     multisigRpyExn, multisigRegistryInceptExn, multisigIssueExn,
                     multisigRevokeExn)
from ....app.grouping import loadHandlers

from ....core import (Prefixer, Number, Diger, Tholder,
                      Schemer, Parser, Revery, SerderKERI,
                      SerderACDC, TraitDex, messagize)

from ....peer import Exchanger, cloneMessage
from ....vdr import Verifier, Regery, Credentialer, Registrar
from ....acting import Sweeper
from ....vdr.credentialing import credentialed, registered


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Join group multisig inception, rotation or interaction event.',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: join(args))
parser.add_argument('--group', '-g', help='human-readable name for the multisig group identifier prefix', required=False, default=None)
parser.add_argument("--auto", "-Y", help="auto approve any delegation request non-interactively", action="store_true")
parser.add_argument('--version', default=None, required=False, type=parseVersion,
                    help='KERI protocol version for mailbox queries while joining, such as 1.0 or 2.0')

def join(args):
    """ Wait for and provide interactive confirmation of group multisig inception, rotation or interaction events

    Parameters:
        args(Namespace): parsed arguments namespace object

    """
    hby = setupHby(name=args.name, base=args.base, bran=args.bran, version=args.version)
    rgy = Regery(hby=hby, name=args.name, base=args.base)
    with closing(hby, rgy):
        Joiner(hby, rgy, group=args.group, auto=args.auto, version=args.version).join()


class Joiner:
    """ Prompts user for each proposed event of a group and takes part in those that
    the user approves

    """

    def __init__(self, hby, rgy, group=None, auto=False, version=None):
        """ Start the actors that take part

        Parameters:
            hby (Habery): with the local member
            rgy (Regery): for registry events and credentials
            group (str|None): human-readable name for the multisig identifier prefix
            auto (bool): non-interactively auto approve any inception, rotation, interaction, or other event
                         while using the default group of "default-group"
            version (Versionage|None): protocol version of messages
        """
        self.hby = hby
        self.rgy = rgy
        self.group = group
        self.auto = auto
        self.version = version
        self.sweeper = None

        self.org = Organizer(hby=hby)
        self.notifier = Notifier(hby=hby)
        self.exc = Exchanger(hby=hby, handlers=[])
        self.verifier = Verifier(hby=hby, reger=rgy.reger)
        rvy = Revery(db=hby.db, lax=True)
        hby.kvy.registerReplyRoutes(rvy.rtr)

        self.psr = Parser(kvy=hby.kvy, tvy=rgy.tvy, rvy=rvy, vry=self.verifier, exc=self.exc,
                          **(dict(version=version) if version is not None else {}))

        self.mux = Multiplexor(hby=hby, notifier=self.notifier)
        loadHandlers(exc=self.exc, mux=self.mux)
        self.counselor = Counselor.start(hby=hby, version=version, kind=Kinds.json).proxy()
        self.registrar = Registrar.start(hby=hby, rgy=rgy, counselor=self.counselor).proxy()
        self.credentialer = Credentialer.start(hby=hby, rgy=rgy, registrar=self.registrar,
                                               verifier=self.verifier).proxy()

        kwa = dict(version=version, gvrsn=version, kind=Kinds.json) if version is not None else {}
        MailboxDirector.start(hby=hby, exc=self.exc,
                              topics=['/receipt', '/multisig', '/replay', '/delegate'], **kwa)
        self.postman = Poster.start(hby=hby, version=version, kind=Kinds.json).proxy()

    def join(self):
        """ Wait for proposals and handle those that there are then """
        print("Waiting for group multisig events...")

        self.hby.until(lambda: self.notifier.noter.notes.cnt() > 0)

        for keys, notice in self.notifier.noter.notes.getTopItemIter():
            attrs = notice.attrs
            route = attrs['r']

            match route:
                case '/multisig/icp':
                    done = self.incept(attrs)
                case '/multisig/ixn':
                    done = self.interact(attrs)
                case '/multisig/rot':
                    done = self.rotate(attrs)
                case '/multisig/rpy':
                    done = self.rpy(attrs)
                case '/multisig/vcp':
                    done = self.vcp(attrs)
                case '/multisig/iss':
                    done = self.iss(attrs)
                case '/multisig/rev':
                    done = self.rev(attrs)
                case _:
                    continue

            if done:
                self.notifier.noter.notes.rem(keys=keys)

            else:
                delete = input(f"\nDelete event [Y|n]? ")
                if delete in ("Y", "y"):
                    self.notifier.noter.notes.rem(keys=keys)

    def sweep(self):
        """ Start processing the escrows of registries and credentials, unless done before """
        if self.sweeper is None:
            self.sweeper = Sweeper.start(self.rgy, self.verifier, db=self.hby.db)

    def tell(self, hab, others, exn, atc):
        """ Send a proposal to other members, as a signaling mechanism, and wait until sent

        Parameters:
            hab (GroupHab): of the group
            others (list): qb64 identifier prefixes to send to
            exn (SerderKERI): exchange message
            atc (bytes): attachments of exn
        """
        delivered(*[self.postman.send(src=hab.mhab.pre, dest=recp, topic="multisig", serder=exn,
                                      attachment=atc) for recp in others])

    def incept(self, attrs):
        """ Join a group multisig inception event

        """
        said = attrs["d"]
        exn, pathed = cloneMessage(self.hby, said=said)
        payload = exn.ked['a']

        smids = payload["smids"]
        rmids = payload["rmids"] if "rmids" in payload else None
        both = list(set(smids + (rmids or [])))

        mhab = None
        for mid in both:
            if mid in self.hby.habs:
                mhab = self.hby.habs[mid]
                break

        if mhab is None:
            print("Invalid multisig group inception request, aid list must contain a local identifier'")
            return False

        inits = dict()

        #original icp
        embeds = exn.ked['e']
        oicp = SerderKERI(sad=embeds["icp"])

        inits["version"] = oicp.pvrsn
        inits["kind"] = oicp.kind
        inits["isith"] = oicp.ked["kt"]
        inits["nsith"] = oicp.ked["nt"]

        inits["estOnly"] = TraitCodex.EstOnly in oicp.ked["c"]
        inits["DnD"] = TraitCodex.DoNotDelegate in oicp.ked["c"]

        inits["toad"] = oicp.ked["bt"]
        inits["wits"] = oicp.ked["b"]
        inits["delpre"] = oicp.ked["di"] if "di" in oicp.ked else None

        print()
        print("Group Multisig Inception proposed:")
        self.showEvent(mhab, both, oicp.ked)

        if self.auto:
            approve = True
        else:
            yn = input(f"\nJoin [Y|n]? ")
            approve = yn in ('', 'y', 'Y')

        if approve:
            if self.auto:
                if self.group is None:
                    group = "default-group"
                else:
                    group = self.group
            else:
                while True:
                    group = input(f"\nEnter group name for new AID: ")
                    if self.hby.habByName(group) is not None:
                        print(f"AID group name {group} is already in use, please try again")
                    else:
                        break

            def step():
                # one step, so that no proposal of another member gets in between
                try:
                    ghab = self.hby.makeGroupHab(group=group, mhab=mhab,
                                                 smids=smids, rmids=rmids, **inits)
                except ValueError as e:
                    return None

                icp = ghab.msgOwnInception(allowPartiallySigned=True,
                                           gvrsn=self.version if self.version is not None else Version)

                exn, ims = multisigInceptExn(ghab.mhab,
                                             smids=ghab.smids,
                                             rmids=ghab.rmids,
                                             icp=icp,
                                             version=Vrsn_1_0,
                                             kind=oicp.kind)
                propose(self.mux, exn, ims)
                return ghab, exn, ims

            if (made := self.hby.scribe.perform(step)) is None:
                return False
            ghab, exn, ims = made
            others = list(oset(smids + (rmids or [])))

            others.remove(ghab.mhab.pre)

            self.tell(ghab, others, exn, ims)

            prefixer = Prefixer(qb64=ghab.pre)
            number = Number(sn=0)
            diger = Diger(qb64=prefixer.qb64)
            self.counsel(ghab, prefixer, number, diger)

            print()
            printIdentifier(self.hby, ghab.pre)

            return True

    def interact(self, attrs):
        said = attrs["d"]
        exn, pathed = cloneMessage(self.hby, said=said)
        payload = exn.ked['a']

        pre = payload["gid"]
        smids = payload["smids"]
        rmids = payload["rmids"] if "rmids" in payload else None

        embeds = exn.ked['e']
        # original ixn
        oixn = SerderKERI(sad=embeds["ixn"])
        data = oixn.ked['a']

        if pre not in self.hby.habs:
            print(f"Invalid multisig group interaction request {pre} not in Habs")
            return False

        ghab = self.hby.habs[pre]

        both = list(set(smids + (rmids or [])))

        if ghab.mhab.pre not in both:
            print(f"Local AID {ghab.mhab.pre} not a requested signer in {both}")
            return False

        print(f"Group Multisig Interaction for {ghab.name} ({ghab.pre}) proposed:")
        print(f"Data:")
        print(json.dumps(data, indent=2))

        if self.auto:
            approve = True
        else:
            yn = input(f"\nJoin [Y|n]? ")
            approve = yn in ('', 'y', 'Y')

        if approve:
            event_version = oixn.pvrsn
            def step():
                # one step, so that no proposal of another member gets in between
                ixn = ghab.interact(data=data, framed=True, version=event_version, gvrsn=event_version)
                serder = SerderKERI(raw=ixn)

                ixn = ghab.msgOwnEvent(allowPartiallySigned=True, sn=oixn.sn, framed=True, gvrsn=event_version)

                exn, ims = multisigInteractExn(ghab, aids=ghab.smids, ixn=ixn,
                                               version=Vrsn_1_0,
                                               kind=oixn.kind)
                propose(self.mux, exn, ims)
                return serder, exn, ims

            serder, exn, ims = self.hby.scribe.perform(step)
            others = list(oset(smids + (rmids or [])))

            others.remove(ghab.mhab.pre)

            self.tell(ghab, others, exn, ims)

            prefixer = Prefixer(qb64=ghab.pre)
            number = Number(sn=serder.sn)
            diger = Diger(qb64b=serder.saidb)
            self.counsel(ghab, prefixer, number, diger)

            print()
            printIdentifier(self.hby, ghab.pre)

            return True

    def counsel(self, hab, prefixer, number, diger):
        """ Wait until the other members have signed the event and it is complete

        Parameters:
            hab (GroupHab): of the group
            prefixer (Prefixer): of the group identifier
            number (Number): sequence number of the event
            diger (Diger): of the event
        """
        self.counselor.counsel(prefixer=prefixer, number=number, diger=diger, ghab=hab).get()
        self.hby.until(lambda: self.hby.db.cgms.get(keys=(prefixer.qb64, number.qb64)))

    def showEvent(self, hab, mids, ked):
        print("Participants:")

        thold = Tholder(sith=ked["kt"])
        self.printMemberTable(mids, hab, thold)

        print()
        print("Configuration:")

        tab = PrettyTable()
        tab.field_names = ["Name", "Value"]
        tab.align["Name"] = "l"

        if "di" in ked:
            m = self.org.get(ked["di"])
            alias = m['alias'] if m else "Unknown Delegator"
            tab.add_row(["Delegator", f"{alias} ({ked['di']}))"])

        if not thold.weighted:
            tab.add_row(["Signature Threshold", thold.num])

        tab.add_row(["Establishment Only", TraitDex.EstOnly in ked["c"]])
        tab.add_row(["Do Not Delegate", TraitDex.DoNotDelegate in ked["c"]])
        tab.add_row(["Witness Threshold", ked["bt"]])
        tab.add_row(["Witnesses", "\n".join(ked["b"])])

        print(tab)

    def rotate(self, attrs):
        """ Rotate group multisig

        """
        said = attrs["d"]
        exn, pathed = cloneMessage(self.hby, said=said)

        payload = exn.ked['a']
        smids = payload["smids"]
        rmids = payload["rmids"]
        ked = exn.ked

        embeds = ked['e']
        orot = SerderKERI(sad=embeds["rot"])

        both = list(set(smids + (rmids or [])))

        mhab = None
        for mid in both:
            if mid in self.hby.habs:
                mhab = self.hby.habs[mid]
                break

        if mhab is None:
            print("Invalid multisig group rotation request, signing member list must contain a local identifier'")
            return False

        print()
        print("Group Multisig Rotation proposed:")
        self.showRotation(mhab, smids, rmids, orot.ked)

        if self.auto:
            approve = True
        else:
            yn = input(f"\nJoin [Y|n]? ")
            approve = yn in ('', 'y', 'Y')

        if approve:
            pre = orot.ked['i']
            if pre in self.hby.habs:
                ghab = self.hby.habs[pre]
            else:
                if self.auto:
                    if self.group is None:
                        group = "default-group"
                    else:
                        group = self.group
                else:
                    while True:
                        group = input(f"\nEnter group name for new AID: ")
                        if self.hby.habByName(group) is not None:
                            print(f"AID group name {group} is already in use, please try again")
                        else:
                            break

                ghab = self.hby.joinGroupHab(pre, group=group, mhab=mhab, smids=smids, rmids=rmids)

            def step():
                # one step, so that no proposal of another member gets in between
                try:
                    ghab.rotate(serder=orot, smids=smids, rmids=rmids, framed=True, gvrsn=orot.pvrsn)
                except ValueError:
                    return None

                rot = ghab.msgOwnEvent(allowPartiallySigned=True, sn=orot.sn, gvrsn=orot.pvrsn)

                exn, ims = multisigRotateExn(ghab,
                                             smids=ghab.smids,
                                             rmids=ghab.rmids,
                                             rot=rot,
                                             version=Vrsn_1_0,
                                             kind=orot.kind)
                propose(self.mux, exn, ims)
                return rot, exn, ims

            if (made := self.hby.scribe.perform(step)) is None:
                return False
            rot, exn, ims = made
            others = list(oset(smids + (rmids or [])))

            others.remove(ghab.mhab.pre)

            self.tell(ghab, others, exn, ims)

            serder = SerderKERI(raw=rot)
            prefixer = Prefixer(qb64=ghab.pre)
            number = Number(sn=serder.sn)

            self.counsel(ghab, prefixer, number, Diger(qb64=serder.said))

            print()
            printIdentifier(self.hby, ghab.pre)

            return True

    def showRotation(self, hab, smids, rmids, ked):
        print()
        print("Signing Members")
        thold = Tholder(sith=ked["kt"])
        self.printMemberTable(smids, hab, thold)

        print()
        print("Rotation Members")
        nthold = Tholder(sith=ked["nt"])
        self.printMemberTable(rmids, hab, nthold)

        print()
        print("Configuration:")

        tab = PrettyTable()
        tab.field_names = ["Name", "Value"]
        tab.align["Name"] = "l"

        if "di" in ked:
            m = self.org.get(ked["di"])
            alias = m['alias'] if m else "Unknown Delegator"
            tab.add_row(["Delegator", f"{alias} ({ked['di']}))"])

        if not thold.weighted:
            tab.add_row(["Signature Threshold", thold.num])

        tab.add_row(["Witness Threshold", ked["bt"]])
        if "ba" in ked and ked["ba"]:
            tab.add_row(["Added Witnesses", "\n".join(ked["ba"])])
        if "br" in ked and ked["br"]:
            tab.add_row(["Removed Witnesses", "\n".join(ked["br"])])

        print(tab)

    def printMemberTable(self, mids, hab, thold):
        tab = PrettyTable()
        fields = ["Local", "Name", "AID"]

        if thold.weighted:
            fields.append("Threshold")

        tab.field_names = fields
        tab.align["Name"] = "l"

        for idx, mid in enumerate(mids):
            if mid == hab.pre:
                row = ["*", hab.name, hab.pre]
                if thold.weighted:
                    row.append(thold.sith[idx])

                tab.add_row(row)
            else:
                m = self.org.get(mid)
                alias = m['alias'] if m else "Unknown Participant"
                row = [" ", alias, mid]
                if thold.weighted:
                    row.append(thold.sith[idx])
                tab.add_row(row)

        print(tab)

    def rpy(self, attrs):
        """  Handle reply messages

        Parameters:
            attrs (dict): attributes of the reply message

        Returns:
            bool: True when the reply is approved and processed, otherwise False
            """
        said = attrs["d"]
        exn, pathed = cloneMessage(self.hby, said=said)

        sender = exn.ked['i']
        payload = exn.ked['a']
        gid = payload["gid"]
        hab = self.hby.habs[gid] if gid in self.hby.habs else None
        if hab is None:
            raise ValueError(f"credential issuer not a valid AID={gid}")

        contact = self.org.get(sender)
        senderAlias = contact['alias']

        embeds = exn.ked['e']
        rpy = embeds['rpy']
        cid = rpy['a']['cid']
        eid = rpy['a']['eid']
        role = rpy['a']['role']

        if cid == gid:
            controller = hab.name
        else:
            raise ValueError(f"Endpoint role authorization request for wrong controller {gid} != {cid}")

        endpoint = self.org.get(eid)
        if endpoint is None or 'alias' not in endpoint:
            endpointAlias = "Unknown Endpoint"
        else:
            endpointAlias = endpoint['alias']

        print(f"\nEndpoint Role Authorization (from {senderAlias}):")
        print(f"    Controller: {controller} ({cid})")
        print(f"    Role: {role.capitalize()}")
        print(f"    Endpoint Provider: {endpointAlias} ({eid})")

        if self.auto:
            approve = True
        else:
            yn = input(f"\nApprove [Y|n]? ")
            approve = yn in ('', 'y', 'Y')

        if approve:
            # Create and parse the event with "their" signatures
            rserder = SerderKERI(sad=rpy)
            anc = bytearray(rserder.raw) + pathed["rpy"]
            self.psr.parseOne(ims=bytes(anc))

            # Now sign the event and parse it with our signatures
            anc = hab.endorse(rserder, framed=False)
            self.psr.parseOne(ims=bytes(anc))

            smids = hab.db.signingMembers(pre=hab.pre)
            smids.remove(hab.mhab.pre)

            exn, atc = multisigRpyExn(ghab=hab, rpy=anc,
                                      version=Vrsn_1_0,
                                      kind=rserder.kind)
            self.tell(hab, smids, exn, atc)

            self.sweep()
            self.hby.until(lambda: hab.loadEndRole(cid=cid, role=role, eid=eid))

            print(f"End role authorization added for role {role}")
            return True

        return False

    def vcp(self, attrs):
        """  Handle issue messages

        Parameters:
            attrs (dict): attributes of the reply message

        Returns:
            bool: True when the registry creation is approved and processed,
                otherwise False
            """
        said = attrs["d"]
        exn, pathed = cloneMessage(self.hby, said=said)

        sender = exn.ked['i']
        payload = exn.ked['a']
        usage = payload["usage"]
        gid = payload["gid"]
        hab = self.hby.habs[gid] if gid in self.hby.habs else None
        if hab is None:
            raise ValueError(f"credential issuer not a valid AID={gid}")

        contact = self.org.get(sender)
        senderAlias = contact['alias']

        embeds = exn.ked['e']
        print(f"\nGroup Credential Regitry Creation (from {senderAlias}):")
        print(f"Usage: {usage}:\n")

        if self.auto:
            approve = True
        else:
            yn = input(f"\nApprove [Y|n]? ")
            approve = yn in ('', 'y', 'Y')

        if approve:
            # Create and parse the event with "their" signatures
            registryName = input("Name for Registry: ")
            anc = embeds["anc"]
            aserder = SerderKERI(sad=anc)
            anc = bytearray(aserder.raw) + pathed["anc"]
            self.psr.parseOne(ims=bytes(anc))

            # Now sign the event and parse it with our signatures
            sigers = hab.sign(aserder.raw)
            anc = messagize(serder=aserder, sigers=sigers, framed=True)
            self.psr.parseOne(ims=bytes(anc))

            vcp = embeds["vcp"]
            vserder = SerderKERI(sad=vcp)
            try:
                self.rgy.tvy.processEvent(serder=vserder)
            except MissingAnchorError:
                pass

            self.rgy.makeRegistry(name=registryName, prefix=hab.pre, vcp=vserder)
            self.registrar.incept(vserder, aserder).get()

            smids = hab.db.signingMembers(pre=hab.pre)
            smids.remove(hab.mhab.pre)

            exn, atc = multisigRegistryInceptExn(
                ghab=hab,
                vcp=vserder.raw,
                anc=anc,
                usage=usage,
                version=Vrsn_1_0,
                kind=vserder.kind,
            )
            self.tell(hab, smids, exn, atc)

            self.sweep()
            self.hby.until(lambda: registered(self.rgy, vserder.pre, sn=0))

            print(f"Registry {vserder.pre} created.")
            return True

        return False

    def iss(self, attrs):
        """  Handle issue messages

        Parameters:
            attrs (dict): attributes of the reply message

        Returns:
            bool: True when the credential issuance is approved and processed,
                otherwise False
            """
        said = attrs["d"]
        exn, pathed = cloneMessage(self.hby, said=said)

        sender = exn.ked['i']

        contact = self.org.get(sender)
        senderAlias = contact['alias']

        embeds = exn.ked['e']
        acdc = embeds["acdc"]
        schema = acdc['s']
        scraw = self.verifier.resolver.resolve(schema)
        if not scraw:
            raise ConfigurationError("Credential schema {} not found".format(schema))

        schemer = Schemer(raw=scraw)

        issr = acdc["i"]
        hab = self.hby.habs[issr] if issr in self.hby.habs else None
        if hab is None:
            raise ValueError(f"credential issuer not a valid AID={issr}")

        print(f"\nGroup Credential Issuance Proposed (from {senderAlias}):")
        print(f"Credential {acdc['d']}:")
        print(f"    Type: {schemer.sed['title']}")
        print(f"    Issued By: {hab.name} ({hab.pre})")

        if "i" in acdc["a"]:
            isse = acdc['a']['i']
            contact = self.org.get(isse)
            if contact is not None and "alias" in contact:
                print(f"    Issued To: {contact['alias']} ({isse})")
            else:
                print(f"    Issued To: Unknown AID ({isse})")

        print("    Data:")
        for k, v in acdc['a'].items():
            if k not in ('d', 'i'):
                print(f"        {k}: {v}")

        if self.auto:
            approve = True
        else:
            yn = input(f"\nApprove [Y|n]? ")
            approve = yn in ('', 'y', 'Y')

        if approve:
            # Create and parse the event with "their" signatures
            anc = embeds["anc"]
            aserder = SerderKERI(sad=anc)
            anc = bytearray(aserder.raw) + pathed["anc"]
            self.psr.parseOne(ims=bytes(anc))

            # Now sign the event and parse it with our signatures
            sigers = hab.sign(aserder.raw)
            anc = messagize(serder=aserder, sigers=sigers, framed=True)
            self.psr.parseOne(ims=bytes(anc))

            iss = embeds["iss"]
            iserder = SerderKERI(sad=iss)
            try:
                self.rgy.tvy.processEvent(serder=iserder)
            except MissingAnchorError:
                pass

            acdc = embeds["acdc"]
            creder = SerderACDC(sad=acdc)
            acdc = bytearray(creder.raw) + pathed["acdc"]
            self.psr.parseOne(ims=bytes(acdc))

            self.credentialer.issue(creder, iserder).get()
            self.registrar.issue(creder, iserder, aserder).get()

            smids = hab.db.signingMembers(pre=hab.pre)
            smids.remove(hab.mhab.pre)

            exn, atc = multisigIssueExn(
                ghab=hab,
                acdc=acdc,
                iss=iserder.raw,
                anc=anc,
                version=Vrsn_1_0,
                kind=iserder.kind,
            )
            self.tell(hab, smids, exn, atc)

            self.sweep()
            self.hby.until(lambda: credentialed(self.rgy, creder.said))

            print(f"Credential {creder.said} complete.")
            return True

        return False

    def rev(self, attrs):
        """  Handle revocation messages

        Parameters:
            attrs (dict): attributes of the reply message

        Returns:
            bool | None: True when the revocation is approved and processed,
                False when declined, or None when the credential SAID is invalid
            """
        said = attrs["d"]
        exn, pathed = cloneMessage(self.hby, said=said)

        sender = exn.ked['i']
        payload = exn.ked['a']
        said = payload['said']

        creder = self.verifier.reger.creds.get(keys=(said,))
        if creder is None:
            print(f"invalid credential SAID {said}")
            return

        contact = self.org.get(sender)
        senderAlias = contact['alias']

        embeds = exn.ked['e']
        scraw = self.verifier.resolver.resolve(creder.schema)
        if not scraw:
            raise ConfigurationError("Credential schema {} not found".format(creder.schema))

        schemer = Schemer(raw=scraw)

        hab = self.hby.habs[creder.israid]
        if hab is None:
            raise ValueError(f"credential issuer not a valid AID={creder.israid}")

        print(f"\nGroup Credential Revocation Proposed (from {senderAlias}):")
        print(f"Credential {creder.said}:")
        print(f"    Type: {schemer.sed['title']}")
        print(f"    Issued By: {hab.name} ({hab.pre})")

        # Resolve via .iseaid so an aggregate ('acg') credential names its issuee here too (#1529).
        isse = creder.iseaid
        if isse is not None:
            contact = self.org.get(isse)
            if contact is not None and "alias" in contact:
                print(f"    Issued To: {contact['alias']} ({isse})")
            else:
                print(f"    Issued To: Unknown AID ({isse})")

        if self.auto:
            approve = True
        else:
            yn = input(f"\nApprove Revocation [Y|n]? ")
            approve = yn in ('', 'y', 'Y')

        if approve:
            # Create and parse the event with "their" signatures
            anc = embeds["anc"]
            aserder = SerderKERI(sad=anc)
            anc = bytearray(aserder.raw) + pathed["anc"]
            self.psr.parseOne(ims=bytes(anc))

            # Now sign the event and parse it with our signatures
            sigers = hab.sign(aserder.raw)
            anc = messagize(serder=aserder, sigers=sigers, framed=True)
            self.psr.parseOne(ims=bytes(anc))

            rev = embeds["rev"]
            rserder = SerderKERI(sad=rev)
            try:
                self.rgy.tvy.processEvent(serder=rserder)
            except MissingAnchorError:
                pass

            self.registrar.revoke(creder, rserder, aserder).get()

            smids = hab.db.signingMembers(pre=hab.pre)
            smids.remove(hab.mhab.pre)

            exn, atc = multisigRevokeExn(
                ghab=hab,
                said=creder.said,
                rev=rserder.raw,
                anc=anc,
                version=Vrsn_1_0,
                kind=rserder.kind,
            )
            self.tell(hab, smids, exn, atc)

            self.sweep()
            self.hby.until(lambda: registered(self.rgy, creder.said, sn=1))

            print(f"Credential {creder.said} revoked.")
            # Same resolution for the issuee this revocation is streamed to (#1529).
            recp = creder.iseaid
            if hab.witnesser() and recp is not None:
                msgs = []
                for msg in self.hby.db.clonePreIter(pre=creder.israid):
                    serder = SerderKERI(raw=msg)
                    atc = msg[serder.size:]
                    msgs.append((serder, atc))
                for msg in self.rgy.reger.clonePreIter(pre=creder.said):
                    serder = SerderKERI(raw=msg)
                    atc = msg[serder.size:]
                    msgs.append((serder, atc))

                delivered(*[self.postman.send(src=hab.mhab.pre, dest=recp, topic="credential",
                                              serder=serder, attachment=atc)
                            for (serder, atc) in msgs])

            return True

        return False
