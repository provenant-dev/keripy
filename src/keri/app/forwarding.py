# -*- encoding: utf-8 -*-
"""
KERI
keri.app.forwarding module

module for enveloping and forwarding KERI message
"""
import random
from http.client import HTTPException
import pysodium
from ordered_set import OrderedSet as oset

from ..acting import Actor
from ..help import Deck, ogler

from ..kering import (Roles, Vrsn_1_0, Version, Kinds,
                      ConfigurationError, ValidationError)
from .agenting import messengerFrom, streamMessengerFrom
from ..core import (Bexter, Prefixer, Verfer, Texter, Diger,
                    Counter, SerderKERI, Parser, exchange,
                    MtrDex, Codens, NonTransDex)
from ..db import dgKey
from ..peer import specialExchange
from ..peer.exchanging import serializeParsedSubstream
from ..spac import PayloadTyper, PayloadTypes

logger = ogler.getLogger()


class Poster(Actor):
    """
    Actor that wraps any KERI event (KEL, TEL, Peer to Peer) in a /fwd `exn` envelope and
    delivers them to one of the target receiver's witnesses for store and forward
    to the intended receiver

    The `/fwd` envelope follows this poster's version: V1 embeds the payload in the
    `e` field, while V2 carries the payload as a nested attachment substream.

    """

    def __init__(self, hby, mbx=None, version=None, kind=None):
        """
        Parameters:
            hby (Habery): database environment
            mbx (Mailboxer|None): for recipients whose mailbox is local
            version (Versionage|None): protocol version of the envelope
            kind (str|None): serialization kind of the envelope"""
        super().__init__(db=hby.db)
        self.hby = hby
        self.mbx = mbx
        self.version = version if version is not None else getattr(hby, "version", Version)
        self.kind = kind if kind is not None else Kinds.json

    def send(self, dest, topic, serder, src=None, hab=None, attachment=None, *, gvrsn=None):
        """ Send message to dest by way of its end roles

        Parameters:
            dest (str): identifier prefix qb64 of the intended recipient
            topic (str): topic of the message in the mailbox of dest
            serder (Serder): KERI event message envelope and forward
            src (str|None): qb64 of local sender. None means hab.pre
            hab (Hab|None): sender. None means that of src
            attachment (bytes|None): attachment bytes
            gvrsn (Versionage|None): genus version of the attachment

        Returns:
            bool: True means delivered. False means dest has no usable end roles or
                the one chosen failed"""
        if hab is None:
            hab = self.hby.habs[src]

        ends = hab.endsFor(dest)
        try:
            # If there is a controller, agent or mailbox in ends, send to all
            if {Roles.controller, Roles.agent, Roles.mailbox} & set(ends):
                for role in (Roles.controller, Roles.agent, Roles.mailbox):
                    if role in ends:
                        if role == Roles.mailbox:
                            self.forward(hab, ends[role], recp=dest, serder=serder,
                                         atc=attachment, topic=topic, gvrsn=gvrsn)
                        else:
                            self.sendDirect(hab, ends[role], serder=serder, atc=attachment)

            # otherwise send to one witness
            elif Roles.witness in ends:
                self.forwardToWitness(hab, ends[Roles.witness], recp=dest, serder=serder,
                                      atc=attachment, topic=topic, gvrsn=gvrsn)
            else:
                logger.info(f"No end roles for {dest} to send evt={serder.said}")
                return False
        except (ConfigurationError, HTTPException, OSError) as e:
            # log as error a non-critical configuration error for the recipient
            logger.error(f"Error sending to {dest} with ends={ends}.  Err={e}")
            return False
        return True

    def sendEventToDelegator(self, sender, hab, fn=0):
        """ Sends event of hab at fn to its delegator

        Parameters:
            sender (Hab): used to sign the envelope
            hab (Hab): delegatee whose event is sent
            fn (int): first seen number of the event

        Returns:
            bool: True means delivered"""
        icp = self.hby.db.cloneEvtMsg(pre=hab.pre, fn=fn, dig=hab.kever.serder.saidb,
                                      version=hab.kever.serder.pvrsn)
        ser = SerderKERI(raw=icp)
        del icp[:ser.size]
        return self.send(src=sender.pre, dest=hab.kever.delpre, topic="delegate",
                         serder=ser, attachment=icp)

    def sendDirect(self, hab, ends, serder, atc):
        """Send message to each of ends"""
        msg = bytearray(serder.raw)
        if atc is not None:
            msg.extend(atc)
        for ctrl, locs in ends.items():
            self.tell(hab, ctrl, locs, msg)

    def tell(self, hab, pre, urls, msg):
        """Send msg to pre at one of urls and return once sent"""
        witer = messengerFrom(hab=hab, pre=pre, urls=urls, spawn=self.spawn)
        try:
            self.wait(witer.send(bytearray(msg)))  # make a copy
        finally:
            self.dismiss(witer)

    def createForward(self, hab, recp, serder, atc, topic, *, gvrsn=None):
        """Wrap a child with input attachment genus gvrsn in a `/fwd` exn
        of this poster's version.

        Returns:
            bytearray: signed `/fwd` exn message with its attachments
        """
        evt = bytearray(serder.raw)
        if atc is not None:
            evt.extend(atc)

        if self.version.major >= 2:
            gvrsn = gvrsn if gvrsn is not None else self.version
            parsed = Parser(version=gvrsn).parse(ims=evt, framed=True,
                                                processive=False)
            if not parsed or len(parsed) != 1:
                raise ValueError("Expected one forwarding payload stream")
            nest = serializeParsedSubstream(parsed[0], gvrsn=self.version)
            # Bind the body bytes: a receipt's d identifies the receipted event.
            fwd = exchange(sender=hab.pre,
                           route='/fwd',
                           modifiers=dict(pre=recp, topic=topic),
                           attributes=dict(evt=Diger(ser=serder.raw).qb64),
                           version=self.version, gvrsn=self.version,
                           kind=self.kind)
            return hab.endorse(serder=fwd, last=False, framed=False,
                               gvrsn=self.version, nests=[nest])

        # V1: payload embedded at the `e` field, pathed attachments follow
        fwd, patc = specialExchange(sender=hab.pre,
                                    route='/fwd',
                                    modifiers=dict(pre=recp, topic=topic),
                                    attributes={},
                                    embeds=dict(evt=evt),
                                    version=Vrsn_1_0, kind=self.kind)
        ims = hab.endorse(serder=fwd, last=False, framed=True, gvrsn=self.version)
        ims.extend(patc)
        return ims

    def forward(self, hab, ends, recp, serder, atc, topic, gvrsn=None):
        # If we are one of the mailboxes, just store locally in mailbox
        owits = oset(ends.keys())
        if self.mbx and owits.intersection(hab.prefixes):
            msg = bytearray(serder.raw)
            if atc is not None:
                msg.extend(atc)
            self.mbx.storeMsg(topic=f"{recp}/{topic}".encode("utf-8"), msg=msg)
            return

        # Its not us, randomly select a mailbox and forward it on
        mbx, mailbox = random.choice(list(ends.items()))
        msg = bytearray()
        msg.extend(introduce(hab, mbx, gvrsn=self.version))
        msg.extend(self.createForward(hab, recp=recp, serder=serder, atc=atc,
                                      topic=topic, gvrsn=gvrsn))

        self.tell(hab, mbx, mailbox, msg)
    def forwardToWitness(self, hab, ends, recp, serder, atc, topic, gvrsn=None):
        self.forward(hab, ends, recp, serder, atc, topic, gvrsn=gvrsn)


class StreamPoster(Actor):
    """
    Wraps any KERI event (KEL, TEL, Peer to Peer) in a /fwd `exn` envelope and
    delivers them to one of the target receiver's witnesses for store and forward
    to the intended receiver

    """

    def __init__(self, hby, recp, src=None, hab=None, mbx=None, topic=None, headers=None,
                 essr=False, version=None, kind=None):
        super().__init__(db=hby.db)
        self.hby = hby
        self.hab = hab
        self.recp = recp
        self.src = src
        self.mbx = mbx
        self.topic = topic
        self.headers = headers
        self.essr = essr
        self.version = version if version is not None else getattr(hby, "version", Version)
        self.kind = kind if kind is not None else Kinds.json
        self.evts = Deck()

    def deliver(self):
        """Deliver everything added with .send as one stream, or with essr as few
        streams as fit. Returns once delivered.

        Returns:
            list: of what the messengers got back, so Responses in case of HTTP"""
        witers = []
        try:
            while self.evts:
                witers.extend(self._chunk())
            futures = [witer.deliver() for witer in witers]
            return [self.wait(future) for future in futures]
        finally:
            self.dismiss(*witers)

    def _chunk(self):
        msg = bytearray()

        if self.essr:
            msg.extend(PayloadTyper(type=PayloadTypes.SCS).qb64b)
            msg.extend(self.hab.kever.prefixer.qb64b)

            # bext field can be randomized to reduce correlation based on packet size, empty for now
            msg.extend(Bexter(bext="").qb64b)

        size = 0
        while self.evts:
            evt = self.evts.popleft()
            serder = evt["serder"]
            atc = evt["attachment"] if "attachment" in evt else b''

            if self.essr and size and len(msg) + len(serder.raw) + len(atc) > 16384:
                self.evts.appendleft(evt)
                break

            msg.extend(serder.raw)
            msg.extend(atc)
            size += len(serder.raw) + len(atc)

        if len(msg) == 0:
            return []

        ends = self.hab.endsFor(self.recp)
        try:
            # If there is a controller or agent in ends, send to all
            if {Roles.controller, Roles.agent, Roles.mailbox} & set(ends):
                for role in (Roles.controller, Roles.agent, Roles.mailbox):
                    if role in ends:
                        if role == Roles.mailbox:
                            return self.forward(self.hab, ends[role], msg=msg, topic=self.topic)
                        else:
                            return self.sendDirect(self.hab, ends[role], msg=msg)
            # otherwise send to one witness
            elif Roles.witness in ends:
                return self.forward(self.hab, ends[Roles.witness], msg=msg, topic=self.topic)

            else:
                logger.info(f"No end roles for {self.recp} to send evt={self.recp}")
                return []

        except ConfigurationError as e:
            logger.error(f"Error sending to {self.recp} with ends={ends}.  Err={e}")
            return []

    def send(self, serder, attachment=None, *, gvrsn=None):
        """
        Utility function to queue a msg on the Poster's buffer for
        enveloping and forwarding to a witness

        Parameters:
            serder (Serder) KERI event message to envelope and forward:
            attachment (bytes): attachment bytes
            gvrsn (Versionage | None): input attachment genus version when forwarding.
                Defaults to this poster's version. The outgoing envelope keeps
                this poster's version even when the input uses another version.

        """
        ends = self.hab.endsFor(self.recp)
        try:
            # If there is a controller, agent or mailbox in ends, send to all
            if {Roles.controller, Roles.agent, Roles.mailbox} & set(ends):
                for role in (Roles.controller, Roles.agent, Roles.mailbox):
                    if role in ends:
                        if role == Roles.mailbox:
                            serder, attachment = self.createForward(self.hab, serder=serder, ends=ends,
                                                                    atc=attachment, topic=self.topic,
                                                                    gvrsn=gvrsn)

            # otherwise send to one witness
            elif Roles.witness in ends:
                serder, attachment = self.createForward(self.hab, ends=ends, serder=serder,
                                                        atc=attachment, topic=self.topic,
                                                        gvrsn=gvrsn)
            else:
                logger.info(f"No end roles for {self.recp} to send evt={self.recp}")
                raise ValidationError(f"No end roles for {self.recp} to send evt={self.recp}")
        except ConfigurationError as e:
            logger.error(f"Error sending to {self.recp} with ends={ends}.  Err={e}")
            raise ValidationError(f"Error sending to {self.recp} with ends={ends}.  Err={e}")

        evt = dict(serder=serder)
        if attachment is not None:
            evt["attachment"] = attachment

        self.evts.append(evt)

    def sendDirect(self, hab, ends, msg):
        """Returns list of a messenger for each of ends"""
        witers = []
        for ctrl, locs in ends.items():
            ims = self._essrWrapper(hab, msg, ctrl) if self.essr else msg
            witers.append(streamMessengerFrom(hab=hab, pre=ctrl, urls=locs, msg=ims,
                                              headers=self.headers, spawn=self.spawn))
        return witers

    def _essrWrapper(self, hab, msg, ctrl):
        prefixer = Prefixer(qb64=ctrl)
        if prefixer.code in NonTransDex:  # e.g. witness mbx
            verfer = Verfer(qb64=ctrl)
        else:
            rkever = self.hby.kevers[ctrl]
            verfer = rkever.verfers[0]

        pubkey = pysodium.crypto_sign_pk_to_box_pk(verfer.raw)
        raw = pysodium.crypto_box_seal(bytes(msg), pubkey)

        texter = Texter(raw=raw)
        diger = Diger(ser=raw, code=MtrDex.Blake3_256)
        essr, _ = specialExchange(sender=hab.pre,
                                  route='/essr/req',
                                  modifiers=dict(src=hab.pre, dest=ctrl),
                                  diger=diger,
                                  version=Vrsn_1_0, kind=self.kind)
        ims = hab.endorse(serder=essr, framed=True, gvrsn=self.version)
        ims.extend(Counter(Codens.ESSRPayloadGroup,
                           count=1 if self.version.major < 2 else len(texter.qb64b) // 4,
                           gvrsn=self.version).qb64b)
        ims.extend(texter.qb64b)
        return ims

    def createForward(self, hab, ends, serder, atc, topic, *, gvrsn=None):
        """Wrap a child with input attachment genus gvrsn in this poster's version."""
        # If we are one of the mailboxes, just store locally in mailbox
        owits = oset(ends.keys())
        if self.mbx and owits.intersection(hab.prefixes):
            msg = bytearray(serder.raw)
            if atc is not None:
                msg.extend(atc)
            self.mbx.storeMsg(topic=f"{self.recp}/{topic}".encode("utf-8"), msg=msg)
            return None, None

        # Its not us, randomly select a mailbox and forward it on
        evt = bytearray(serder.raw)
        evt.extend(atc)
        if self.version.major >= 2:
            gvrsn = gvrsn if gvrsn is not None else self.version
            parsed = Parser(version=gvrsn).parse(ims=evt, framed=True,
                                                processive=False)
            if not parsed or len(parsed) != 1:
                raise ValueError("Expected one forwarding payload stream")
            nest = serializeParsedSubstream(parsed[0], gvrsn=self.version)
            # Bind the body bytes: a receipt's d identifies the receipted event.
            fwd = exchange(sender=hab.pre,
                           route='/fwd',
                           modifiers=dict(pre=self.recp, topic=topic),
                           attributes=dict(evt=Diger(ser=serder.raw).qb64),
                           version=self.version, gvrsn=self.version,
                           kind=self.kind)
            ims = hab.endorse(serder=fwd, last=False, framed=False,
                              gvrsn=self.version, nests=[nest])
            return fwd, ims[fwd.size:]

        fwd, atc = specialExchange(sender=hab.pre,
                                   route='/fwd',
                                   modifiers=dict(pre=self.recp, topic=topic),
                                   attributes={},
                                   embeds=dict(evt=evt),
                                   version=Vrsn_1_0, kind=self.kind)
        ims = hab.endorse(serder=fwd, last=False, framed=True, gvrsn=self.version)
        return fwd, ims[fwd.size:] + atc

    def forward(self, hab, ends, msg, topic):
        # If we are one of the mailboxes, just store locally in mailbox
        owits = oset(ends.keys())
        if self.mbx and owits.intersection(hab.prefixes):
            # Remove again if ESSR mode
            if self.essr:
                _tag = self.hby.psr.extract(msg, PayloadTyper)
                _pre = self.hby.psr.extract(msg, Prefixer)
                _pad = self.hby.psr.extract(msg, Bexter)
            self.mbx.storeMsg(topic=f"{self.recp}/{topic}".encode("utf-8"), msg=msg)
            return []

        # Its not us, randomly select a mailbox and forward it on
        mbx, mailbox = random.choice(list(ends.items()))

        if self.essr:
            msg = self._essrWrapper(hab, msg, mbx)

        ims = bytearray()
        ims.extend(introduce(hab, mbx, gvrsn=self.version))
        ims.extend(msg)

        return [streamMessengerFrom(hab=hab, pre=mbx, urls=mailbox, msg=bytes(ims))]


class ForwardHandler:
    """Store forwarded messages in the recipient's mailbox.

    The signed ``q.pre`` and ``q.topic`` fields select the mailbox resource.
    A V2 envelope binds one nested message to its body digest in ``a.evt``. The
    recipient verifies that message after it retrieves the mailbox stream.
    """

    resource = "/fwd"

    def __init__(self, hby, mbx):
        """

        Parameters:
            hby (Habery): database environment
            mbx (Mailboxer): message storage for store and forward

        """
        self.hby = hby
        self.mbx = mbx

    def verify(self, serder, attachments=None, nests=None):
        """Check that the V2 payload matches the signed child reference."""
        if serder.pvrsn.major < 2:
            return True
        if not nests or len(nests) != 1:
            return False
        signed = serder.ked["a"].get("evt")
        if signed is None:
            return False
        child = nests[0]["serder"] if isinstance(nests[0], dict) else nests[0].serder
        return child.verify() and Diger(qb64=signed).verify(ser=child.raw)

    def handle(self, serder, attachments=None, nests=None):
        """Store the carried message after envelope verification.

        Parameters:
            serder (Serder): Forwarding exchange message.
            attachments (list): Pathed attachments for an embedded V1 body.
            nests (list): Parsed child substream for a V2 body.

        """

        modifiers = serder.ked['q'] if 'q' in serder.ked else {}

        receiver = modifiers["pre"]
        topic = modifiers["topic"]
        resource = f"{receiver}/{topic}"

        if serder.pvrsn.major >= 2:
            self.mbx.storeMsg(topic=resource, msg=serializeParsedSubstream(nests[0]))
            return

        embeds = serder.ked['e']
        pevt = bytearray()
        for pather, atc in attachments:
            ked = pather.resolve(embeds)
            serder = SerderKERI(sad=ked, verify=False)
            pevt.extend(serder.raw)
            pevt.extend(atc)

        if not pevt:
            print("error with message, nothing to forward", serder.ked)
            return

        self.mbx.storeMsg(topic=resource, msg=pevt)


def introduce(hab, wit, gvrsn=None):
    """ Clone and return hab KEL if lastest event has not been receipted by wit

    Check to see if the target witness has already provided a receipt for the latest event
    for the identifier of hab, clone the KEL and return it as a bytearray so it can be sent to
    the target.

    Parameters:
        hab (Hab): local environment for the identifier to propagate
        wit (str): qb64 identifier prefix of the receiver of KEL if not already receipted
        gvrsn (Versionage or None): CESR genus version for intro stream attachments.
            None means use each clone/reply helper's library default (``Version``).
            Callers talking to a peer that requires a different genus should pass
            their configured Habery/Poster version (e.g. ``Vrsn_1_0``).

    Returns:
        bytearray: cloned KEL of hab

    """
    msgs = bytearray()
    if wit in hab.kever.wits:
        return msgs

    iserder = hab.kever.serder
    witPrefixer = Prefixer(qb64=wit)
    dgkey = dgKey(hab.pre, iserder.said)
    #decide if need to send our inception before sending receipt
    # to remote pre of receipted event so it can process our key state
    # to verify local signatures on our receipt. Need to send
    # our inception if we do not have a receipt from receiver of
    # our inception so we believe other pre cannot verify signs.
    found = False
    if witPrefixer.transferable:  # find if have rct from other pre for own icp
        #for sprefixer, snum, sdiger, siger in hab.db.vrcs.getIter(dgkey):
            ## Receipt is from this hab if the prefix matches
            #if sprefixer.qb64 == hab.pre:
                #found = True  # yes so don't pre-send own inception

        # alt find in vrcsNew as preliminary to replace
        topkeys = (hab.pre, iserder.said)
        for keys, siger in hab.db.vrcs.getTopItemIter(keys=topkeys):
            epre, edig, rpre, rsnh, rdig = keys  # expand keys tuple
            if rpre == wit:
                found = True  # yes so don't pre-send own inception
                break

    else:  # find if already rcts of own icp
        for prefixer, cigar in hab.db.rcts.getIter(dgkey):
            if prefixer.qb64 == wit:
                found = True  # yes so don't pre-send own inception
                break

    if not found:  # no receipt from remote so pre-send own inception
        # no vrcs or rct of own icp from remote so send own inception.
        # Attachment genus follows caller config when provided; otherwise each
        # helper uses its library default.
        kwa = dict(gvrsn=gvrsn) if gvrsn is not None else {}
        for msg in hab.db.clonePreIter(pre=hab.pre, **kwa):
            msgs.extend(msg)
        for msg in hab.db.cloneDelegation(hab.kever, **kwa):
            msgs.extend(msg)
        msgs.extend(hab.replyEndRole(cid=hab.pre, **kwa))
    return msgs
