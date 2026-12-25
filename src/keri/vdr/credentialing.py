# -*- encoding: utf-8 -*-
"""
KERI
keri.vdr.credentialing module

VC issuer support
"""
from typing import Optional

from ..acting import Actor, owned
from ..help import Cues, ogler

from ..kering import (ClosedError,
                      ConfigurationError, MissingAnchorError,
                      ValidationError, LikelyDuplicitousError,
                      MissingRegistryError, Version)

from ..core import (Parser, Schemer, SerderKERI, SerderACDC,
                    MtrDex, NumDex,
                    Number, Diger, TraitDex,
                    Seqner, Saider, Prefixer, SealEvent, messagize)
from ..db import snKey, dgKey
from ..vc import credential

from .vdring import RegistryRecord
from .eventing import (Reger, Tevery, backerIssue, backerRevoke,
                       rotate as rotateEvent,
                       incept as inceptEvent,
                       issue as issueEvent,
                       revoke as revokeEvent)

logger = ogler.getLogger()


class Regery:
    """
    ACDC Registry and Tevery manager handling registry construction and loading and TEL event
    escrow processing.
    """

    def __init__(self, hby, name="test", base="", reger=None, temp=False, cues=None):
        """
        Initialize Regery instance and construct a list of registries found in the Reger database.

        Parameters:
            hby (Habery): instance of local controller's context
            name (str): name for the local Habery, used in Reger database name
            base (str): optional base path for Reger database
            reger (Reger): optional Reger database instance, if None then a new Reger is created
            temp (bool): True means regery is temporary and not persistent
            cues (Decking): optional Decking instance for event processing cues
        """

        self.hby = hby
        self.name = name
        self.base = base
        self.temp = temp
        self.cues = cues if cues is not None else Cues()

        self.reger = reger if reger is not None else Reger(name=self.name, base=base, db=self.hby.db, temp=temp,
                                                           reopen=True)
        self.tvy = Tevery(reger=self.reger, db=self.hby.db, local=True, lax=True)
        self.psr = Parser(framed=True, kvy=self.hby.kvy, tvy=self.tvy,
                                  version=self.hby.version)

        self.regs = {}  # List of local registries
        self.published = set()  # prefixes of TELs sent to witnesses, see Registrar
        self.inited = False

        if self.reger.opened:
            self.setup()

    @property
    def scribe(self):
        """Scribe that performs all changes to the databases, if any"""
        return getattr(self.reger, "scribe", None)


    def setup(self):
        if not self.reger.opened:
            raise ClosedError("Attempt to setup Regery with closed "
                                     "reger.")
        self.loadRegistries()
        self.inited = True

    def loadRegistries(self):
        """ Load Registry objects for each entry in the .regs database

        """

        for name, regord in self.reger.regs.getTopItemIter():
            name, = name
            regk = regord.registryKey
            pre = regord.prefix

            hab = self.hby.habs[pre]
            if hab is None:
                raise ConfigurationError(f"Unknown prefix {pre} for creating Registry {name}")

            reg = Registry(hab=hab, reger=self.reger, tvy=self.tvy, psr=self.psr,
                           name=name, regk=regk, cues=self.cues)

            reg.inited = True
            self.regs[regk] = reg
            self.reger.registries.add(regk)

    @owned
    def makeRegistry(self, name, prefix, **kwa):
        hab = self.hby.habs[prefix]
        if hab is None:
            raise ConfigurationError(f"Unknown prefix {prefix} for creating Registry {name}")

        reg = Registry(hab=hab, name=name, reger=self.reger, tvy=self.tvy, psr=self.psr, cues=self.cues)

        reg.make(**kwa)
        self.regs[reg.regk] = reg

        return reg

    @owned
    def makeSignifyRegistry(self, name, prefix, regser):
        hab = self.hby.habs[prefix]
        if hab is None:
            raise ConfigurationError(f"Unknown prefix {prefix} for creating Registry {name}")

        reg = SignifyRegistry(hab=hab, name=name, reger=self.reger, tvy=self.tvy, psr=self.psr, cues=self.cues)

        reg.make(regser=regser)

        self.regs[reg.regk] = reg

        return reg

    def registryByName(self, name):
        if regrec := self.reger.regs.get(name):
            return self.regs[regrec.registryKey] if regrec.registryKey in self.regs else None
        return None

    @property
    def tevers(self):
        """ tevers property

        Returns .reger.tevers

        """
        return self.reger.tevers

    @owned
    def processEscrows(self):
        """ Process escrows for each registry """
        self.tvy.processEscrows()

    def close(self):
        if self.reger.opened:
            self.reger.close()


class BaseRegistry:
    """
    Issuer provides encapsulation of creating a Verifiable Credential Registry with issuance
    and revocation of VCs against that registry.

    The Registry consists of 1 management TEL for maintaining the state of the registry wrt special
    Backers that can act as witnesses of VC events, and 1 VC TEL for each VC issued that tracks the
    issuance and revocation status of those VCs.

    """

    def __init__(self, hab, reger, tvy, psr, name="test", regk=None, cues=None):
        """Initialize BaseRegistry Instance

        Parameters:
            hab (Habitat): instance of local controller's context
            name (str): alias for this issuer
            reger (Reger): database instance for controller's credentials
            tvy (Tevery): injected Tevery instance for processing TEL events
            psr (Parser): injected Parser instance for parsing TEL events
            regk (str): registry key qb64 prefix for this registry read from Registry record
            cues (Decking): optional Decking instance for outbound event processing cues
        """

        self.hab = hab
        self.name = name
        self.reger = reger
        self.tvy = tvy  # injected
        self.psr = psr  # injected

        self.cues = cues if cues is not None else Cues()
        self.regk = regk
        self.regd = None
        self.vcp = None
        self.cnfg = []

        self.inited = False

    @property
    def scribe(self):
        """Scribe that performs all changes to the databases, if any"""
        return getattr(self.reger, "scribe", None)


    @property
    def tevers(self):
        """ tevers property

        Returns .reger.tevers

        """
        return self.reger.tevers

    @property
    def tever(self):
        return self.reger.tevers[self.regk]

    @property
    def estOnly(self):
        return self.tever.estOnly

    @property
    def noBackers(self):
        return self.tever.noBackers

    @property
    def baks(self):
        return self.tever.baks

    @property
    def regi(self):
        return int(self.tever.serder.ked["s"], 16)

    @property
    def regser(self):
        return self.tever.serder

    @property
    def versionSerder(self):
        """Return the registry serder that defines event version and kind."""
        return self.vcp if self.vcp is not None else self.regser

    @property
    def registries(self):
        return self.reger.registries

    @owned
    def processEvent(self, serder):
        """ Process registry events

        Parameters:
            serder (Serder): Registry TEL event to process

        """

        try:
            self.tvy.processEvent(serder=serder)
        except MissingAnchorError:
            logger.info("Credential registry missing anchor for inception = %s", serder.said)
            logger.debug("Event=\n%s\n", serder.pretty())

    @owned
    def anchorMsg(self, pre, regd, seqner, saider):
        """Adds to the anchor database a seal of a TEL event to a KEL event.

        Parameters:
            pre (str): TEL event SAID whether registry or credential event; "i" prop
            regd (str): TEL event SAID whether registry or credential event; "d" prop
            seqner (Seqner): sequence number from KEL of anchoring key event
            saider (Saider): SAID of the anchoring KEL event
        """
        key = dgKey(pre, regd)
        number = Number(num=seqner.sn)
        diger = Diger(qb64=saider.qb64)
        self.reger.ancs.put(keys=key, val=(number, diger))


class Registry(BaseRegistry):
    """
    TEL Registry subclass supporting registry delayed instantiation and rotation and credential
    issuance and revocation.
    """

    @owned
    def make(self, *, nonce=None, noBackers=True, baks=None, toad=None, estOnly=False, vcp=None,
             version=None, kind=None):
        """ Delayed initialization of Issuer.

        Actual initialization of Issuer from properties or loaded from .reger.  Should
        only be called after .hab is inited.

        Parameters:
            nonce (str) qb64 random seed for credential registries
            noBackers (boolean): True to allow specification of TEL specific backers
            baks (list[str]): initial list of backer prefixes qb64 for VCs in the Registry
            toad (str): hex of witness threshold
            estOnly (boolean): True for forcing rotation events for every TEL event.
            vcp (SerderKERI): optional vcp event serder if configured outside the Registry
        """
        pre = self.hab.pre

        if vcp is None:
            baks = baks if baks is not None else []

            self.cnfg = [TraitDex.NoBackers] if noBackers else []
            if estOnly:
                self.cnfg.append(TraitDex.EstOnly)

            version = version if version is not None else self.hab.kever.serder.pvrsn
            kind = kind if kind is not None else self.hab.kever.serder.kind
            self.vcp = inceptEvent(pre,
                                    baks=baks,
                                    toad=toad,
                                    nonce=nonce,
                                    cnfg=self.cnfg,
                                    code=MtrDex.Blake3_256,
                                    version=version,
                                    kind=kind)
        else:
            self.vcp = vcp

        self.regk = self.vcp.pre
        self.regd = self.vcp.said
        self.registries.add(self.regk)
        self.reger.regs.put(keys=self.name,
                            val=RegistryRecord(registryKey=self.regk, prefix=pre))

        self.processEvent(serder=self.vcp)
        self.inited = True

    @owned
    def rotate(self, toad=None, cuts=None, adds=None):
        """ Rotate backer list for registry

        Parameters:
            toad (int): or str hex of backer threshold after cuts and adds
            cuts (list[str]): of qb64 pre of backers to be removed from witness list
            adds (list[str]): of qb64 pre of backers to be added to witness list

        Returns:
            SerderKERI: The SerderKERI of the registry rotation event
        """
        if self.noBackers:
            raise ValueError("Attempt to rotate registry {} that does not support backers".format(self.regk))

        regser = self.regser
        vserder = self.versionSerder
        serder = rotateEvent(dig=regser.said,
                             regk=self.regk,
                             sn=self.regi + 1,
                             toad=toad,
                             baks=self.baks,
                             adds=adds,
                             cuts=cuts,
                             version=vserder.pvrsn,
                             kind=vserder.kind)

        self.processEvent(serder=serder)
        return serder

    @owned
    def issue(self, said, dt=None):
        """ Create and process an iss or bis message event

        Parameters:
            said (str): qb64 SAID of credential to issue
            dt (str): iso8601 formatted date time string of issuance

        Returns:
            SerderKERI: The SerderKERI of the credential issuance event
        """
        regser = self.regser
        vserder = self.versionSerder
        if self.noBackers:
            serder = issueEvent(vcdig=said, regk=self.regk, dt=dt,
                                version=vserder.pvrsn, kind=vserder.kind)
        else:
            serder = backerIssue(vcdig=said,
                                          regk=self.regk,
                                          regsn=self.regi,
                                          regd=regser.said,
                                          dt=dt,
                                          version=vserder.pvrsn,
                                          kind=vserder.kind)

        self.processEvent(serder=serder)
        return serder

    @owned
    def revoke(self, said, dt=None):
        """ Perform revocation of credential

        Create and process rev or brv message event

        Parameters:
            said (str): qb64 SAID of the credential to revoke
            dt (str): iso8601 formatted date time string of revocation

        Returns:
            SerderKERI: The SerderKERI of the credential revocation event
        """
        vci = said
        vcser = self.reger.tels.get(keys=vci, on=0)
        if vcser is None:
            raise ValidationError("Invalid revoke of {} that has not been issued "
                                         "pre={}.".format(vci, self.regk))
        ievt = self.reger.tvts.get(keys=dgKey(pre=vci, dig=vcser))
        iserder = SerderKERI(raw=ievt.encode("utf-8"))

        regser = self.regser
        vserder = self.versionSerder
        if self.noBackers:
            serder = revokeEvent(vcdig=vci, regk=self.regk, dig=iserder.said, dt=dt,
                                 version=vserder.pvrsn, kind=vserder.kind)
        else:
            serder = backerRevoke(vcdig=vci,
                                  regk=self.regk,
                                  regsn=self.regi,
                                  regd=regser.said,
                                  dig=iserder.said, dt=dt,
                                  version=vserder.pvrsn,
                                  kind=vserder.kind)

        self.processEvent(serder=serder)
        return serder


class SignifyRegistry(BaseRegistry):
    """
    Subclass supporting registry construction and rotation and credential issuance and revocation
    for Signify controllers.
    """

    @owned
    def make(self, *, regser):
        """ Delayed initialization of Issuer.

        Actual initialization of Issuer from properties or loaded from .reger.  Should
        only be called after .hab is initied.

        Parameters:
            regser (SerderKERI): Regsitry inception event
        """
        pre = self.hab.pre
        self.vcp = regser
        self.regk = regser.pre
        self.regd = regser.said
        self.registries.add(self.regk)
        self.reger.regs.put(keys=self.name,
                            val=RegistryRecord(registryKey=self.regk, prefix=pre))

        try:
            self.processEvent(serder=regser)
        except LikelyDuplicitousError:
            pass

        self.inited = True

    @owned
    def rotate(self, serder):
        """ Rotate backer list for registry

        Parameters:
            serder (SerderKERI): Regsitry inception event

        Returns:
            SerderKERI: The SerderKERI of the registry rotation event
        """
        if self.noBackers:
            raise ValueError("Attempt to rotate registry {} that does not support backers".format(self.regk))

        if serder.ked['s'] != self.regi + 1:
            raise ValueError(f"Invalid sequence number {serder.ked['s']}")

        self.processEvent(serder=serder)
        return serder

    @owned
    def issue(self, said, dt=None):
        """ Create and process an iss or bis message event

        Parameters:
            said (str): qb64 SAID of credential to issue
            dt (str): iso8601 formatted date time string of issuance

        Returns:
            SerderKERI: The SerderKERI of the credential issuance event
        """
        regser = self.regser
        vserder = self.versionSerder
        if self.noBackers:
            serder = issueEvent(vcdig=said, regk=self.regk, dt=dt,
                                version=vserder.pvrsn, kind=vserder.kind)
        else:
            serder = backerIssue(vcdig=said, regk=self.regk, regsn=self.regi, regd=regser.said,
                                          dt=dt,
                                          version=vserder.pvrsn,
                                          kind=vserder.kind)

        self.processEvent(serder=serder)
        return serder

    @owned
    def revoke(self, said, dt=None):
        """Create and process credential revocation event

        Create and process rev or brv message event

        Parameters:
            said (str): qb64 SAID of the credential to revoke
            dt (str): iso8601 formatted date time string of revocation

        Returns:
            SerderKERI: The SerderKERI of the credential revocation event
        """
        vci = said
        vcser = self.reger.tels.get(keys=vci, on=0)
        if vcser is None:
            raise ValidationError("Invalid revoke of {} that has not been issued "
                                         "pre={}.".format(vci, self.regk))
        ievt = self.reger.tvts.get(keys=dgKey(pre=vci, dig=vcser))
        iserder = SerderACDC(raw=ievt.encode("utf-8"))

        regser = self.regser
        vserder = self.versionSerder
        if self.noBackers:
            serder = revokeEvent(vcdig=vci, regk=self.regk, dig=iserder.said, dt=dt,
                                 version=vserder.pvrsn, kind=vserder.kind)
        else:
            serder = backerRevoke(vcdig=vci, regk=self.regk, regsn=self.regi, regd=regser.said,
                                  dig=iserder.said, dt=dt,
                                  version=vserder.pvrsn,
                                  kind=vserder.kind)

        self.processEvent(serder=serder)
        return serder


class Registrar(Actor):
    """
    Registrar is an Actor that manages registry inception, issuance and revocation of credentials,
    escrow handling for witnessing TEL events, multisig TEL event processing, and TEL event
    dissemination to witnesses as a fire and forget mechanism. Also supports determining
    if a registry event is complete.
    """

    Period = 0.5  # seconds between processing escrows
    def __init__(self, hby, rgy, counselor):
        """
        Initialize Registrar instance.

        Parameters:
            hby (Habery): instance of local controller's context
            rgy (Regery): instance of Regery for managing registries and TEL Tevery escrows
            counselor (ActorProxy): of Counselor for multisig group processing of TEL events
        """
        super().__init__(db=hby.db)
        self.hby = hby
        self.rgy = rgy
        self.counselor = counselor
        self._receipted = set()  # (pre, sn) of events with witness receipts

    @property
    def receiptor(self):
        """Proxy of Receiptor that gets the receipts"""
        from ..app.agenting import Receiptor  # dynamic to avoid circular
        return self.child(Receiptor, hby=self.hby)

    @property
    def witPub(self):
        """Proxy of WitnessPublisher that sends TEL events to the witnesses"""
        from ..app.agenting import WitnessPublisher  # dynamic to avoid circular
        return self.child(WitnessPublisher, hby=self.hby)

    def opened(self):
        self.sweep()

    def receipted(self, pre, sn):
        """Message from Receiptor that event at sn of pre has its receipts"""
        self._receipted.add((pre, sn))
        self.sweep()

    def published(self, pre):
        """Message from WitnessPublisher that TEL events of pre are published"""
        self.step(self.rgy.published.add, pre)

    @owned
    def incept(self, iserder, anc):
        """
        Create a registry with a registry inception event. Supports both single sig and multisig groups.

        Parameters:
            iserder (SerderKERI): Serder object of TEL iss event
            anc (SerderKERI): Serder object of anchoring event
        """
        from ..app import GroupHab

        registry = self.rgy.regs[iserder.pre]
        hab = registry.hab
        rnum = Number(num=0, code=NumDex.Huge)

        if not isinstance(hab, GroupHab):  # not a multisig group
            number = Number(sn=hab.kever.sner.num)
            diger = Diger(qb64=hab.kever.serder.said)
            registry.anchorMsg(pre=iserder.pre,
                               regd=iserder.said,
                               seqner=number,
                               saider=diger)

            print("Waiting for TEL event witness receipts")
            self.receiptor.receipt.defer(anc.pre, number.sn, done=self.me.receipted)

            self.rgy.reger.tpwe.add(keys=(registry.regk, rnum.qb64), val=(hab.kever.prefixer, number, diger))

        else:
            sn = anc.sn
            said = anc.said

            prefixer = Prefixer(qb64=hab.pre)
            number = Number(sn=sn)
            diger = Diger(qb64=said)

            self.counselor.counsel.defer(prefixer=prefixer, number=number, diger=diger, ghab=hab)

            print("Waiting for TEL registry vcp event multisig anchoring event")
            self.rgy.reger.tmse.add(keys=(registry.regk, rnum.qb64, registry.regd), val=(prefixer, number, diger))

    @owned
    def issue(self, creder, iserder, anc):
        """
        Create and process the credential issuance TEL events on the given registry

        Parameters:
            creder (SerderACDC): credential to issue
            iserder (SerderKERI): Serder object of TEL iss event
            anc (SerderKERI): Serder object of anchoring event

        """
        from ..app import GroupHab

        regk = creder.regid
        registry = self.rgy.regs[regk]
        hab = registry.hab

        vcid = iserder.ked["i"]
        rnum = Number(num=iserder.ked["s"], code=NumDex.Huge)

        if not isinstance(hab, GroupHab):  # not a multisig group
            number = Number(sn=hab.kever.sner.num)
            diger = Diger(qb64=hab.kever.serder.said)
            registry.anchorMsg(pre=vcid, regd=iserder.said, seqner=number, saider=diger)

            print("Waiting for TEL event witness receipts")
            self.receiptor.receipt.defer(hab.pre, number.sn, done=self.me.receipted)

            self.rgy.reger.tpwe.add(keys=(vcid, rnum.qb64), val=(hab.kever.prefixer, number, diger))

        else:  # multisig group hab
            sn = anc.sn
            said = anc.said

            prefixer = Prefixer(qb64=hab.pre)
            number = Number(sn=sn)
            diger = Diger(qb64=said)

            self.counselor.counsel.defer(prefixer=prefixer, number=number, diger=diger, ghab=hab)

            print(f"Waiting for TEL iss event multisig anchoring event {number.sn}")
            self.rgy.reger.tmse.add(keys=(vcid, rnum.qb64, iserder.said), val=(prefixer, number, diger))

    @owned
    def revoke(self, creder, rserder, anc):
        """
        Create and process the credential revocation TEL events on the given registry

        Parameters:
            creder (Creder): credential to issue
            rserder (Serder): Serder object of TEL rev event
            anc (Serder): Serder object of anchoring event

        Returns:
            (str, str): (vcid, rseq.sn) of the registry identifier and TEL event sequence number
        """
        from ..app import GroupHab

        regk = creder.regid
        registry = self.rgy.regs[regk]
        hab = registry.hab

        vcid = rserder.ked["i"]
        rnum = Number(num=rserder.ked["s"], code=NumDex.Huge)

        if not isinstance(hab, GroupHab):  # not a multisig group
            number = Number(sn=hab.kever.sner.num)
            diger = Diger(qb64=hab.kever.serder.said)
            registry.anchorMsg(pre=vcid, regd=rserder.said, seqner=number, saider=diger)

            print("Waiting for TEL event witness receipts")
            self.receiptor.receipt.defer(hab.pre, number.sn, done=self.me.receipted)

            self.rgy.reger.tpwe.add(keys=(vcid, rnum.qb64), val=(hab.kever.prefixer, number, diger))
            return vcid, rnum.sn
        else:
            sn = anc.sn
            said = anc.said

            prefixer = Prefixer(qb64=hab.pre)
            number = Number(sn=sn)
            diger = Diger(qb64=said)

            self.counselor.counsel.defer(prefixer=prefixer, number=number, diger=diger, ghab=hab)

            print(f"Waiting for TEL rev event multisig anchoring event {number.sn}")
            self.rgy.reger.tmse.add(keys=(vcid, rnum.qb64, rserder.said), val=(prefixer, number, diger))
            return vcid, rnum.sn

    @staticmethod
    def multisigIxn(hab, rseal):
        """
        Create and process an interaction event containing the given registry seal as its data.

        Parameters:
            hab (Habitat): instance of local controller's context
            rseal (dict): TEL event seal to include in the interaction event.

        Returns:
            (bytearray, Prefixer, Seqner, Saider): tuple of ixn event, Hab pre, and seq. no. and SAID of the ixn event.
        """
        ixn = hab.interact(data=[rseal], framed=True)
        serder = SerderKERI(raw=bytes(ixn))

        sn = serder.sn
        said = serder.said

        prefixer = Prefixer(qb64=hab.pre)
        seqner = Seqner(sn=sn)
        saider = Saider(qb64=said)

        return ixn, prefixer, seqner, saider

    def complete(self, pre, sn=0):
        """ Determine if registry event (inception, issuance, revocation, etc.) is finished validation.
        See registered()

        Returns:
            bool: True means event has completed and is commited to database
        """
        return registered(self.rgy, pre, sn)

    def sweep(self):
        """Process escrows, again every half second"""
        self.step(self.processEscrows)
        self.later(self.Period, self.sweep)

    def processEscrows(self):
        """
        Process TEL event escrows for multisig TEL events and their underlying KEL events.
        """
        self.processWitnessEscrow()
        self.processMultisigEscrow()
        self.processDisseminationEscrow()

    def processWitnessEscrow(self):
        """
        Process escrow of group multisig events that do not have a full complement of receipts
        from witnesses yet.  When receipting is complete, remove from escrow and cue up a message
        that the event is complete.
        """
        for (regk, snq), (prefixer, number, diger) in self.rgy.reger.tpwe.getTopItemIter():  # partial witness escrow
            kever = self.hby.kevers[prefixer.qb64]

            # Load all the witness receipts we have so far
            wigers = self.hby.db.wigs.get(keys=(prefixer.qb64b, diger.qb64))
            if kever.wits:
                if len(wigers) == len(kever.wits):  # We have all of them, this event is finished
                    hab = self.hby.habs[prefixer.qb64]
                    if (hab.pre, number.sn) not in self._receipted:
                        continue
                else:
                    continue

            rnum = Number(qb64=snq, code=NumDex.Huge)
            self.rgy.reger.tpwe.rem(keys=(regk, snq))

            self.rgy.reger.tede.add(keys=(regk, rnum.qb64), val=(prefixer, number, diger))

    def processMultisigEscrow(self):
        """
        Process escrow of group multisig events that do not have a full complement of receipts
        from witnesses yet.  When receipting is complete, remove from escrow and cue up a message
        that the event is complete.
        """
        from ..app.grouping import counseled  # dynamic to avoid circular

        for (regk, snq, regd), (prefixer, number, diger) in self.rgy.reger.tmse.getTopItemIter():  # multisig escrow
            try:
                if not counseled(self.hby, prefixer, number, diger):
                    continue
            except ValidationError:
                self.rgy.reger.tmse.rem(keys=(regk, snq, regd))
                continue

            rnum = Number(qb64=snq, code=NumDex.Huge)

            # Anchor the message, registry or otherwise
            key = dgKey(regk, regd)
            number = Number(num=number.sn)
            self.rgy.reger.ancs.put(keys=key, val=(number, diger))

            self.rgy.reger.tmse.rem(keys=(regk, snq, regd))
            self.rgy.reger.tede.add(keys=(regk, rnum.qb64), val=(prefixer, number, diger))

    def processDisseminationEscrow(self):
        """
        Process escrow of group multisig events that have been completed and are ready to be
        disseminated to witnesses.  This is a fire and forget mechanism where the WitnessPublisher
        handles sending events to the witnesses and collecting receipts.
        """
        for (regk, snq), (prefixer, number, saider) in self.rgy.reger.tede.getTopItemIter():  # group multisig escrow
            rnum = Number(qb64=snq, code=NumDex.Huge)
            dig = self.rgy.reger.tels.get(keys=regk, on=rnum.sn)
            if dig is None:
                continue

            self.rgy.reger.tede.rem(keys=(regk, snq))

            tevt = bytearray()
            for msg in self.rgy.reger.clonePreIter(pre=regk, fn=rnum.sn):
                tevt.extend(msg)

            print(f"Sending TEL events to witnesses")
            # Fire and forget the TEL event to the witnesses.  Consumers will have to query
            # to determine when the Witnesses have received the TEL events.
            self.witPub.publish.defer(pre=prefixer.qb64, msg=tevt, done=self.me.published, said=regk)
            self.rgy.reger.ctel.put(keys=(regk, rnum.qb64), val=saider)  # idempotent


class Credentialer(Actor):
    """
    Credentialer is an Actor that manages credential creation, validation, issuance, and escrow
    for credential events. This includes ensuring KEL events underlying TEL events have all needed
    signatures and then disseminating the credential events to witnesses for receipting.
    """

    Period = 0.5  # seconds between processing escrows
    def __init__(self, hby, rgy, registrar, verifier):
        """
        Initialize Credentialer instance.

        Parameters:
            hby (Habery): instance of local controller's context
            rgy (Regery): instance of Regery for managing registries and TEL Tevery escrows
            registrar (ActorProxy): of Registrar that completes the TEL events
            verifier (Verifier): instance of Verifier for validating credentials against schemas
        """
        super().__init__(db=hby.db)
        self.hby = hby
        self.rgy = rgy
        self.registrar = registrar
        self.verifier = verifier

    def opened(self):
        self.sweep()

    def create(self, regname, recp: str, schema, source, rules, data, private: bool = False,
               private_credential_nonce: Optional[str] = None, private_subject_nonce: Optional[str] = None):
        """  Create and validate a credential returning the fully populated Creder

        Parameters:
            regname:
            recp (str):
            schema:
            source:
            rules:
            data:
            private (bool): apply nonce used for privacy preserving ACDC
            private_credential_nonce (Optional[str]): nonce used for privacy vc
            private_subject_nonce (Optional[str]): nonce used for subject

        Returns:
            Creder: Creder class for the issued credential

        """
        if recp is not None and recp not in self.hby.kevers:
            raise ConfigurationError("Unable to issue credential to {}.  A connection to that identifier must "
                                            "already be established".format(recp))

        registry = self.rgy.registryByName(regname)
        if registry is None:
            raise ConfigurationError("Credential registry {} does not exist.  It must be created before issuing "
                                            "credentials".format(regname))

        vserder = registry.versionSerder
        creder = credential(issuer=registry.hab.pre,
                            schema=schema,
                            recipient=recp,
                            data=data,
                            source=source,
                            private=private,
                            private_credential_nonce=private_credential_nonce,
                            private_subject_nonce=private_subject_nonce,
                            rules=rules,
                            status=registry.regk,
                            version=vserder.pvrsn,
                            kind=vserder.kind)
        self.validate(creder)
        return creder

    def validate(self, creder):
        """
        Validates a credential against its locally resolved schema.

        Parameters:
            creder (Creder): creder object representing the credential to validate

        Returns:
            bool: true if credential is valid against a known schema

        """
        schema = creder.sad['s']
        scraw = self.verifier.resolver.resolve(schema)
        if not scraw:
            raise ConfigurationError("Credential schema {} not found.  It must be loaded with data oobi before "
                                            "issuing credentials".format(schema))

        schemer = Schemer(raw=scraw)
        try:
            schemer.verify(creder.raw)
        except ValidationError as ex:
            raise ConfigurationError(f"Credential schema validation failed for {schema}: {ex}")

        return True

    @owned
    def issue(self, creder, serder):
        """ Issue the credential creder and handle witness propagation and communication

        Parameters:
            creder (Creder): Credential object to issue
            serder (Serder): KEL or TEL anchoring event
                need to contribute digest of next rotating key
        """
        # escrow waiting for other signatures
        prefixer = Prefixer(qb64=serder.pre)
        seqner = Seqner(sn=serder.sn)

        self.rgy.reger.cmse.put(keys=(creder.said, seqner.qb64), val=creder)

        try:
            self.verifier.processCredential(creder=creder, prefixer=prefixer, seqner=seqner,
                                            saider=Saider(qb64=serder.said))
        except MissingRegistryError:
            pass

    def processCredentialMissingSigEscrow(self):
        """
        Process credential events that are missing signatures. If the TEL event's underlying KEL
        event signing is complete then disseminate the event to the witnesses for receipting.
        """
        for (said, snq), creder in self.rgy.reger.cmse.getTopItemIter():
            rseq = Seqner(qb64=snq)
            if not registered(self.rgy, pre=said, sn=rseq.sn):
                continue

            saider = self.rgy.reger.saved.get(keys=said)
            if saider is None:
                continue

            # Remove from this escrow
            self.rgy.reger.cmse.rem(keys=(said, snq))

            # place in escrow to disseminate to other if witnesser and if there is an issuee
            self.rgy.reger.ccrd.put(keys=(said,), val=creder)

    def complete(self, said):
        """
        Determine if credential event is finished validation. See credentialed()

        Parameters:
            said (str): qb64 of credential

        Returns:
            bool: True means credential event is complete
        """
        return credentialed(self.rgy, said)

    def sweep(self):
        """Process escrows, again every half second"""
        self.step(self.processEscrows)
        self.later(self.Period, self.sweep)

    def processEscrows(self):
        """
        Process credential missing signature escrow.
        """
        self.processCredentialMissingSigEscrow()


def registered(rgy, pre, sn=0):
    """Determine if a registry or credential event is anchored, receipted and
    published. Only reads, so usable as test for Habery.until

    Parameters:
        rgy (Regery): of the registry
        pre (str): qb64 of registry or credential
        sn (int): sequence number of event in the TEL of pre

    Returns:
        bool: True means complete"""
    said = rgy.reger.ctel.get(keys=(pre, Seqner(sn=sn).qb64))
    return said is not None and pre in rgy.published


def credentialed(rgy, said):
    """Determine if a credential is issued. Only reads, so usable as test for
    Habery.until

    Parameters:
        rgy (Regery): of the registry
        said (str): qb64 of credential

    Returns:
        bool: True means complete"""
    return rgy.reger.ccrd.get(keys=(said,)) is not None


def sendCredential(hby, hab, reger, postman, creder, recp):
    """ Stream credential artifacts to recipient using postman

    Parameters:
        hby (Habery): instance of local controller's context
        hab (Habitat): the local controller sending the credential artifacts
        reger (Reger): the credential database to pull the artifacts from
        postman (StreamPoster): poster to stream credential artifacts with
        creder (Creder): the credential to pull artifacts for and send
        recp (str): qb64 prefix of the recipient to send the artifacts to
    """
    sendArtifacts(hby, reger, postman, creder, recp)

    sources = reger.sources(hby.db, creder)
    for source, atc in sources:
        sendArtifacts(hby, reger, postman, source, recp)
        postman.send(serder=source, attachment=atc, gvrsn=source.pvrsn)

    serder, prefixer, seqner, saider = reger.cloneCred(creder.said)
    msg = messagize(creder,
                    bonds=[SealEvent(i=prefixer, s=seqner, d=saider)],
                    framed=True, gvrsn=Version)
    atc = bytes(msg[creder.size:])
    postman.send(serder=creder, attachment=atc)


def sendArtifacts(hby, reger, postman, creder, recp):
    """ Stream credential artifacts to recipient using postman

    Parameters:
        hby (Habery): instance of local controller's context
        reger (Reger): the credential database to pull the artifacts from
        postman (StreamPoster): poster to stream credential artifacts with
        creder (Creder): the credential to pull artifacts for and send
        recp (str): qb64 prefix of the recipient to send the artifacts to
    """
    issr = creder.israid
    # Resolve the issuee via .iseaid so an aggregate ('acg') credential streams its
    # issuee's KEL too: for them .attrib is None and the issuee lives at
    # .sad["A"][1]["i"]. For attributive creds .iseaid == .attrib["i"]. (#1529)
    isse = creder.iseaid
    regk = creder.regid

    ikever = hby.db.kevers[issr]
    for msg in hby.db.cloneDelegation(ikever):
        serder = SerderKERI(raw=msg)
        atc = msg[serder.size:]
        postman.send(serder=serder, attachment=atc)

    for msg in hby.db.clonePreIter(pre=issr):
        serder = SerderKERI(raw=msg)
        atc = msg[serder.size:]
        postman.send(serder=serder, attachment=atc)

    if isse is not None and isse != recp:
        ikever = hby.db.kevers[isse]
        for msg in hby.db.cloneDelegation(ikever):
            serder = SerderKERI(raw=msg)
            atc = msg[serder.size:]
            postman.send(serder=serder, attachment=atc)

        for msg in hby.db.clonePreIter(pre=isse):
            serder = SerderKERI(raw=msg)
            atc = msg[serder.size:]
            postman.send(serder=serder, attachment=atc)

    if regk is not None:
        for msg in reger.clonePreIter(pre=regk):
            serder = SerderKERI(raw=msg)
            atc = msg[serder.size:]
            postman.send(serder=serder, attachment=atc)

    for msg in reger.clonePreIter(pre=creder.said):
        serder = SerderKERI(raw=msg)
        atc = msg[serder.size:]
        postman.send(serder=serder, attachment=atc)


def sendRegistry(hby, reger, postman, creder, sender, recp):
    """Stream registry artifacts to recipient using postman

    Parameters:
        hby (Habery): instance of local controller's context
        reger (Reger): the registry database to pull the artifacts from
        postman (StreamPoster): poster to stream registry artifacts with
        creder (Creder): the registry to pull artifacts for and send
        sender (str): qb64 prefix of the sender of the registry artifacts
        recp (str): qb64 prefix of the recipient to send the artifacts to
    """
    issr = creder.israid
    regk = creder.regid

    if regk is None:
        return

    ikever = hby.db.kevers[issr]
    for msg in hby.db.cloneDelegation(ikever):
        serder = SerderKERI(raw=msg)
        atc = msg[serder.size:]
        postman.send(serder=serder, attachment=atc)

    for msg in hby.db.clonePreIter(pre=issr):
        serder = SerderKERI(raw=msg)
        atc = msg[serder.size:]
        postman.send(serder=serder, attachment=atc)

    for msg in reger.clonePreIter(pre=regk):
        serder = SerderKERI(raw=msg)
        atc = msg[serder.size:]
        postman.send(serder=serder, attachment=atc)
