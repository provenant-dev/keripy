# -*- encoding: utf-8 -*-
"""
KERI
keri.app.agenting module

Actors that talk to witnesses
"""
import random
from http.client import HTTPException
from urllib.parse import urlparse

from socket import gaierror

from ..acting import Actor
from ..help import Hict, ogler
from ..kering import (Schemes, Roles,
                      MissingEntryError, ConfigurationError, Colds, sniff)
from ..core import eventing, parsing, coring, serdering

from .clienting import HttpClient, TcpClient
from .httping import streamCESRRequests, CESR_DESTINATION_HEADER


logger = ogler.getLogger()


class Receiptor(Actor):
    """
    Gets receipts from witnesses with the synchronous witness API, both the
    initial receipts of KEL events and, on query, receipts of specific events.

    Example::

        receiptor = Receiptor.start(hby=hby).proxy()
        future = receiptor.receipt(pre, sn=0)
    """

    def __init__(self, hby):
        """
        Parameters:
            hby (Habery): Habery to pull identifiers and witnesses for those identifiers from"""
        super().__init__(db=hby.db)
        self.hby = hby

    def receipt(self, pre, sn=None, auths=None, done=None):
        """Performs witness receipting of a KEL event.

        Submits the designated event to witnesses for receipts using the
        synchronous witness API, then propagates the receipts to each of the
        other witnesses. First catches up any new witnesses to the current state
        of the KEL.

        Parameters:
            pre (str): qualified base64 identifier to gather receipts for
            sn: (Optiona[int]): sequence number of event to gather receipts for, latest is used if not provided
            auths: (Options[dict]): map of witness AIDs to (time,auth) tuples for providing TOTP auth for witnessing
            done (CallableProxy|None): actor method called with pre and sn as
                given once finished

        Returns:
            list: identifiers of witnesses that returned receipts."""
        rcts = self._receipt(pre, sn, auths if auths is not None else dict())
        if done is not None:
            done.defer(pre, sn)
        return rcts

    def _receipt(self, pre, sn, auths):
        if pre not in self.hby.prefixes:
            raise MissingEntryError(f"{pre} not a valid AID")

        hab = self.hby.habs[pre]
        sn = sn if sn is not None else hab.kever.sner.num

        # Match attachment genus to the event body so v1-only witnesses can parse.
        serder, _, _ = hab.getOwnEvent(sn=sn)
        msg = hab.msgOwnEvent(sn=sn, framed=True, gvrsn=serder.pvrsn)
        ser = serdering.SerderKERI(raw=msg)
        wits = [wit.qb64 for wit in hab.kvy.fetchWitnessState(ser.pre, ser.sn)]

        if len(wits) == 0:
            return []

        # If we are a rotation event, may need to catch new witnesses up to current key state
        if ser.ked['t'] in (coring.Ilks.rot,):
            adds = ser.ked["ba"]
            for wit in adds:
                self.catchup(ser.pre, wit)

        clients = dict()
        try:
            for wit in wits:
                try:
                    clients[wit] = httpClient(hab, wit, spawn=self.spawn)
                except (MissingEntryError, gaierror) as e:
                    logger.error(f"unable to create http client for witness {wit}: {e}")

            # send to all witnesses at once, then gather receipts in order
            futures = dict()
            for wit, client in clients.items():
                headers = dict()
                if wit in auths:
                    headers["Authorization"] = auths[wit]
                futures[wit] = streamCESRRequests(client=client, dest=wit, ims=bytearray(msg),
                                                  path="/receipts", headers=headers)

            rcts = []
            for wit, reps in futures.items():
                rep = [self.wait(rep) for rep in reps][0]
                if rep.status == 200:
                    hab.psr.parseOne(bytearray(rep.body))
                    rcts.append(wit)
                else:
                    print(f"invalid response {rep.status} from witnesses {wit}")

            wigers = hab.db.wigs.get(keys=(ser.preb, ser.saidb))
            wigerByWit = {wits[wiger.index]: wiger for wiger in wigers}

            # send retrieved receipts to all other witnesses
            futures = []
            for wit in rcts:
                ewits = [w for w in wits if w != wit and w in wigerByWit]
                wigers = [wigerByWit[w] for w in ewits]
                if not wigers:
                    continue
                msg = receiptsMsg(self.hby.db, ser, sn, wit, ewits, wigers)
                futures.extend(streamCESRRequests(client=clients[wit], dest=wit, ims=msg))
            for future in futures:
                self.wait(future)
        finally:
            self.dismiss(*clients.values())

        return rcts

    def get(self, pre, sn=None, done=None):
        """ Returns True if one of the receipts for the event was fetched from a randomly
        selected witness.

        Parameters:
            pre (str): qualified base64 identifier to gather receipts for
            sn (Optional[int]): sequence number of event to gather receipts for, latest if not provided
            done (CallableProxy|None): actor method called with (pre, sn) when
                finished, whether or not there were receipts"""
        if pre not in self.hby.prefixes:
            raise MissingEntryError(f"{pre} not a valid AID")

        hab = self.hby.habs[pre]
        sn = sn if sn is not None else hab.kever.sner.num
        wits = hab.kever.wits
        found = False
        if wits:
            client = httpClient(hab, random.choice(wits), spawn=self.spawn)
            try:
                rep = self.wait(client.request("GET", f"/receipts?pre={pre}&sn={sn}"))
                if rep.status == 200:
                    hab.psr.parseOne(bytearray(rep.body))
                    found = True
            finally:
                self.dismiss(client)
        if done is not None:
            done.defer(pre, sn)
        return found

    def catchup(self, pre, wit):
        """
        Catches up a target witness with the latest KEL state of a prefix.
        When adding a new Witness use this method to catch the witness up to the current state of the KEL

        Parameters:
            pre (str): qualified base64 AID of the KEL to send
            wit (str): qualified base64 AID of the witness to send the KEL to"""
        if pre not in self.hby.prefixes:
            raise MissingEntryError(f"{pre} not a valid AID")

        hab = self.hby.habs[pre]
        client = httpClient(hab, wit, spawn=self.spawn)
        try:
            for fmsg in hab.db.clonePreIter(pre=pre, version=hab.kever.serder.pvrsn):
                for rep in streamCESRRequests(client=client, dest=wit, ims=bytearray(fmsg)):
                    self.wait(rep)
        finally:
            self.dismiss(client)


class WitnessReceiptor(Actor):
    """
    Sends events to all current witnesses of given identifier, waits for receipts
    from each of those witnesses, which arrive by way of a MailboxDirector, and
    propagates those receipts to each of the other witnesses after receiving the
    complete set."""

    def __init__(self, hby, force=False, auths=None):
        """
        Parameters:
            hby (Habery): Habitat of the identifier to receipt witnesses
            force (bool): True means to send witnesses all receipts even if we have a full complement.
            auths (dict): map of witness AIDs to (time,auth) tuples for providing TOTP auth for witnessing"""
        super().__init__(db=hby.db)
        self.hby = hby
        self.force = force
        self.auths = auths if auths is not None else dict()

    def receipt(self, pre, sn=None):
        """
        Sends event, its receipts, receipt signatures, delegation chain, and location record
         URLs between witnesses in the set of current witnesses.

        Parameters:
            pre (str): qb64 identifier prefix whose event to receipt
            sn (int|None): sequence number of event. None means latest

        Returns:
            bool: True once fully receipted. False when there is nothing to do as
                pre is not local or has no witnesses"""
        if pre not in self.hby.habs:
            return False

        hab = self.hby.habs[pre]
        sn = sn if sn is not None else hab.kever.sner.num
        wits = hab.kever.wits

        if len(wits) == 0:
            return False

        # Match attachment genus to the event body so v1-only witnesses can parse.
        serder, _, _ = hab.getOwnEvent(sn=sn)
        msg = hab.msgOwnEvent(sn=sn, framed=True, gvrsn=serder.pvrsn)
        ser = serdering.SerderKERI(raw=msg)

        # Check to see if we already have all the receipts we need for this event
        def complete():
            wigers = hab.db.wigs.get(keys=(ser.preb, ser.saidb))
            return wigers if len(wigers) == len(wits) else None

        witers = {wit: messenger(hab, wit, auth=self.auths.get(wit), spawn=self.spawn)
                  for wit in wits}
        try:
            if (wigers := complete()) is not None:
                # If we started with all our receipts, exit unless told to force
                # resubmit of all receipts
                if not self.force:
                    return True
            else:
                for wit, witer in witers.items():
                    for dmsg in hab.db.cloneDelegation(hab.kever):
                        witer.send.defer(bytearray(dmsg))

                    if ser.ked['t'] in (coring.Ilks.icp, coring.Ilks.dip) or \
                            "ba" in ser.ked and wit in ser.ked["ba"]:  # Newly added witness, must send full KEL to catch up
                        for fmsg in hab.db.clonePreIter(pre=pre, version=ser.pvrsn):
                            witer.send.defer(bytearray(fmsg))

                    witer.send.defer(bytearray(msg))  # make a copy

                wigers = self.when(complete)

            # generate all rct msgs to send to all witnesses
            # make sure all witnesses have fully receipted KERL and know about each other
            futures = []
            for wit, witer in witers.items():
                # receipts are stored in order of arrival, so go by index of witness
                others = [(wits[wiger.index], wiger) for wiger in wigers
                          if wits[wiger.index] != wit]
                if not others:
                    continue
                ewits, ewigers = map(list, zip(*others))
                futures.append(witer.send(receiptsMsg(self.hby.db, ser, sn, wit,
                                                      ewits, ewigers)))
            for future in futures:
                self.wait(future)
        finally:
            self.dismiss(*witers.values())

        return True


def receiptsMsg(db, ser, sn, wit, ewits, wigers):
    """Returns message for witness wit with the receipts by other witnesses.

    Parameters:
        db (Baser): with location schemes of witnesses
        ser (SerderKERI): of receipted event
        sn (int): of receipted event
        wit (str): qb64 of witness to send to
        ewits (list[str]): qb64 of each other witness
        wigers (list[Siger]): receipts by those other witnesses"""
    msg = bytearray()

    # Now that the witnesses have not met each other, send them each other's receipts
    if ser.ked['t'] in (coring.Ilks.icp, coring.Ilks.dip):  # introduce new witnesses
        msg.extend(schemes(db, eids=ewits))
    elif ser.ked['t'] in (coring.Ilks.rot, coring.Ilks.drt) and \
            ("ba" in ser.ked and wit in ser.ked["ba"]):  # Newly added witness, introduce to all
        msg.extend(schemes(db, eids=ewits))

    rserder = eventing.receipt(pre=ser.pre,
                               sn=sn,
                               said=ser.said,
                               version=ser.pvrsn,
                               kind=ser.kind)
    msg.extend(eventing.messagize(serder=rserder, wigers=wigers,
                                  framed=True, gvrsn=ser.pvrsn))
    return msg


class WitnessInquisitor(Actor):
    """
    Sends KEL and TEL query messages to different types of targets whether witnesses, controllers, or agents
    based on the locally available endpoint role records for the query target.
    Queries are performed by sending query messages either to a random witness or to the controller or agent that is the target of the query.

    TODO: possibly rename based on the fact that multiple types of targets are supported (controller, agent, witness)"""

    def __init__(self, hby):
        """
        Parameters:
            hby (Habery): Habery context to use to retrieve the source Hab for reading endpoint role records"""
        super().__init__(db=hby.db)
        self.hby = hby

    def inquire(self, pre, target, r, q, src=None, hab=None, wits=None, kwa=None):
        """
        Signs and sends a KEL or TEL query message to the query target. Uses a
        randomly selected witness if the query target is a witness, or uses the
        specified controller or agent when a controller or agent is specified.

        Parameters:
            pre (str): qb64 identifier prefix whose endpoints to query
            target (str): qb64 identifier prefix being queried for
            r (str): query route
            q (dict): query parameters
            src (str): qb64 identifier prefix of local source of query
            hab (Hab): Hab to use instead of src
            wits (list): witnesses to query
            kwa (dict): additional parameters of Hab.query

        Returns:
            list: Responses. None when the query could not be sent"""
        from .forwarding import introduce

        if hab is None and (hab := self.hby.habByPre(src)) is None:
            return None

        if not wits and pre not in self.hby.kevers:
            logger.error(f"must have KEL for identifier to query {pre}")
            return None

        if not wits:
            ends = hab.endsFor(pre=pre)
            for role in (Roles.controller, Roles.agent, Roles.witness):
                if role in ends:
                    end = ends[role]
                    break
            else:
                logger.error(f"unable query: can not find a valid role for {pre}")
                return None

            if len(end.items()) == 0:
                logger.error(f"must have endpoint to query for pre={pre}")
                return None

            wit, locs = random.choice(list(end.items()))
            if len(locs.items()) == 0:
                logger.error(f"must have location in endpoint to query for pre={pre}")
                return None

            witer = messengerFrom(hab=hab, pre=wit, urls=locs, spawn=self.spawn)
        else:
            wit = random.choice(wits)
            witer = messenger(hab, wit, spawn=self.spawn)

        try:
            msg = hab.query(target, src=wit, route=r, query=q, **(kwa or {}))  # Query for remote pre Event
            if kel := introduce(hab, wit, gvrsn=self.hby.version):
                self.wait(witer.send(bytearray(kel)))
            return self.wait(witer.send(bytearray(msg)))
        except (HTTPException, OSError) as ex:
            logger.error("Error sending query to %s: %s", wit, ex)
            return None
        finally:
            witer.linger.defer()  # over TCP the answer comes by the same connection

    def query(self, pre, r="logs", sn='0', fn='0', src=None, hab=None, anchor=None, wits=None, **kwa):
        """
        Create a KEL query (`qry`) message against the attester for the prefix (`pre`) and send it.
        May also contain an anchor to use to locate a key event.
        May specify the hab to use for signing and retrieving endpoint role records.

        Parameters:
            pre (str): qb64 identifier prefix being queried for
            r (str): query route
            sn (str): optional specific hex str of sequence number to query for
            fn (str): optional specific hex str of sequence number to start with
            src (str): qb64 identifier prefix of source of query
            hab (Hab): Hab to use instead of src, if provided, to retrieve endpoint role records from and to perform signing
            anchor (Seal): anchored Seal to search for in the query target
            wits (list): witnesses to query

        Returns:
            list: Responses. None when the query could not be sent"""
        qry = dict(s=sn, fn=fn)
        if anchor is not None:
            qry["a"] = anchor
        return self.inquire(pre=pre, target=pre, r=r, q=qry, src=src, hab=hab, wits=wits, kwa=kwa)

    def telquery(self, ri, src=None, i=None, r="tels", hab=None, pre=None, wits=None, **kwa):
        """
        Create a TEL Query message to search against a given registry, issuer, route, in the target
        prefixe's (`pre`) records, and send it.
        May specify the hab to use for signing and retrieving endpoint role records.

        Parameters:
            ri (str): qb64 identifier prefix of the registry being queried
            src (str): qb64 identifier prefix of source of query
            i (str): qb64 identifier prefix of the issuer of the registry being queried
            r (str): query route
            hab (Hab): Hab to use instead of src, if provided, to retrieve endpoint role records from and to perform signing
            pre (str): qb64 identifier prefix of the target being queried
            wits (list): witnesses to query

        Returns:
            list: Responses. None when the query could not be sent"""
        return self.inquire(pre=pre, target=i, r=r, q=dict(ri=ri), src=src, hab=hab, wits=wits, kwa=kwa)


class WitnessPublisher(Actor):
    """
    Sends messages to all current witnesses of given identifier (from hab)."""

    def __init__(self, hby):
        """
        Parameters:
            hby (Habery): Habitat of the identifier to populate witnesses"""
        super().__init__(db=hby.db)
        self.hby = hby

    def publish(self, pre, msg, done=None, said=None):
        """Send msg to each witness of local identifier pre

        Parameters:
            pre (str): qb64 identifier prefix whose witnesses to send to
            msg (bytes): to send
            done (CallableProxy|None): actor method called with said once sent
            said (str|None): identifies the message to done

        Returns:
            bool: True once sent. False when pre is not local"""
        if pre not in self.hby.habs:
            return False

        hab = self.hby.habs[pre]
        witers = [messenger(hab, wit, spawn=self.spawn) for wit in hab.kever.wits]
        try:
            futures = [witer.send(bytearray(msg)) for witer in witers]
            for witer in witers:
                witer.actor_ref.finish()
            for future in futures:
                self.wait(future)
        finally:
            self.dismiss(*witers)

        if done is not None:
            done.defer(said)
        return True


class TCPMessenger(TcpClient):
    """Sends CESR messages to a witness via TCP and parses inbound receipts."""

    Linger = 30.0  # seconds

    def __init__(self, hab, wit, url, **kwa):
        """
        Parameters:
            hab (Hab): habitat for KEL parsing and db access.
            wit (str): qb64 witness identifier.
            url (str): tcp endpoint URL for the witness.
            kwa (dict): additional parameters of the Kevery for inbound messages"""
        up = urlparse(url)
        if up.scheme != Schemes.tcp:
            raise ValueError(f"invalid scheme {up.scheme} for TcpWitnesser")

        super().__init__(host=up.hostname, port=up.port)
        self.hab = hab
        self.wit = wit
        self.kevery = eventing.Kevery(db=hab.db, **kwa)
        self.parser = parsing.Parser(framed=True, kvy=self.kevery,
                                     version=hab.psr.version)
        self._lingers = False

    def opened(self):
        self._received = self.me.received

    def send(self, msg):
        """Send msg. Returns list with msg once sent"""
        super().send(msg)
        return [msg]

    def received(self, data):
        """Process data that arrived from witness"""
        self.parser.feed(data, local=True)

    def linger(self):
        """Message to stop once the witness, that may still have to answer, closes
        the connection because it is idle, or at the latest after .Linger seconds"""
        self._lingers = True
        self.later(self.Linger, self.stop)
        if self.wire is None:
            self.stop()

    def cutoff(self, wire):
        super().cutoff(wire)
        if self._lingers:
            self.stop()


class TCPStreamMessenger(TCPMessenger):
    """Sends one CESR stream to a witness via TCP and parses inbound receipts."""

    def __init__(self, hab, wit, url, msg=b'', **kwa):
        super().__init__(hab=hab, wit=wit, url=url, **kwa)
        self.msg = msg

    def deliver(self):
        """Send the stream. Returns it once sent"""
        return self.send(self.msg)[0]


class HTTPMessenger(HttpClient):
    """Sends CESR messages to a recipient over HTTP."""

    def __init__(self, hab, wit, url, auth=None):
        """
        Parameters:
            hab (Hab): habitat for request metadata.
            wit (str): qb64 identifier of recipient.
            url (str): http or https endpoint URL.
            auth (str | None): optional authorization header value."""
        up = urlparse(url)
        if up.scheme != Schemes.http and up.scheme != Schemes.https:
            raise ValueError(f"invalid scheme {up.scheme} for HTTPMessenger")

        super().__init__(scheme=up.scheme, hostname=up.hostname, port=up.port)
        self.hab = hab
        self.wit = wit
        self.auth = auth

    def linger(self):
        """Message to stop. See TCPMessenger.linger"""
        self.stop()

    def send(self, msg):
        """Send msg, which may be several KERI messages each with attachments.

        Returns:
            list: Response to each request it took"""
        headers = dict()
        if self.auth is not None:
            headers["Authorization"] = self.auth

        if sniff(msg) in (Colds.txt, Colds.bny):
            headers.update({"Content-Type": "application/cesr",
                            "Content-Length": len(msg),
                            CESR_DESTINATION_HEADER: self.wit})
            return [self.request(method="PUT", path="/", headers=headers, body=bytes(msg))]

        return streamCESRRequests(client=self, dest=self.wit, ims=bytearray(msg), headers=headers)


class HTTPStreamMessenger(HttpClient):
    """Sends one CESR stream to a recipient over HTTP."""

    def __init__(self, hab, wit, url, msg=b'', headers=None):
        """
        Parameters:
            hab (Hab): habitat for request metadata.
            wit (str): qb64 identifier of recipient.
            url (str): http or https endpoint URL.
            msg (bytes): CESR stream.
            headers (dict | None): additional headers."""
        up = urlparse(url)
        if up.scheme != Schemes.http and up.scheme != Schemes.https:
            raise ValueError(f"invalid scheme {up.scheme} for HTTPMessenger")

        super().__init__(scheme=up.scheme, hostname=up.hostname, port=up.port)
        self.hab = hab
        self.wit = wit
        self.msg = msg
        self.headers = Hict([
            ("Content-Type", "application/cesr"),
            ("Content-Length", len(msg)),
            (CESR_DESTINATION_HEADER, self.wit),
        ] + list((headers or {}).items()))
        self.rep = None

    def deliver(self):
        """Send the stream. Returns the Response, also kept in .rep"""
        self.rep = self.request(method="PUT", path="/", headers=self.headers,
                                body=bytes(self.msg))
        return self.rep


def launch(klas, **kwa):
    """Returns proxy of new actor of class klas. The default for parameter spawn
    of the functions below, with which the caller must stop the actor. Within an
    actor pass its .spawn so that the new actor stops with it."""
    return klas.start(**kwa).proxy()


def mailbox(hab, cid):
    """
    Finds and returns a mailbox, if any, based on the provided Mab and controller AID (cid).

    Returns:
        str | None: qb64 identifier prefix of the mailbox to use for the controller, or None if no mailbox found.

    Parameters:
        hab (Hab): Hab to use to look up witness URLs
        cid (str): qb64 identifier prefix of controller to find mailbox for"""
    for (_, erole, eid), end in hab.db.ends.getTopItemIter(keys=(cid, Roles.mailbox)):
        if end.allowed:
            return eid

    if cid not in hab.kevers:
        return None

    kever = hab.kevers[cid]
    if not kever.wits:
        return None

    mbx = random.choice(kever.wits)
    return mbx


def messenger(hab, pre, auth=None, spawn=launch):
    """ Create a Messenger (tcp or http) based on available endpoints

    Parameters:
        hab (Habitat): Environment to use to look up witness URLs
        pre (str): qb64 identifier prefix of recipient to create a messanger for
        auth (str): optional auth code to send with any request for messenger

    Returns:
        Optional (TcpWitnesser, HTTPMessenger): witnesser for ensuring full reciepts"""
    urls = hab.fetchUrls(eid=pre)
    return messengerFrom(hab, pre, urls, auth, spawn=spawn)


def messengerFrom(hab, pre, urls, auth=None, spawn=launch):
    """ Create a Witnesser (tcp or http) based on provided endpoints

    Parameters:
        hab (Habitat): Environment to use to look up witness URLs
        pre (str): qb64 identifier prefix of recipient to create a messanger for
        urls (dict): map of schemes to urls of available endpoints
        auth (str): optional auth code to send with any request for messenger

    Returns:
        Optional (TcpWitnesser, HTTPMessenger): witnesser for ensuring full reciepts"""
    if Schemes.http in urls or Schemes.https in urls:
        url = urls[Schemes.https] if Schemes.https in urls else urls[Schemes.http]
        witer = spawn(HTTPMessenger, hab=hab, wit=pre, url=url, auth=auth)
    elif Schemes.tcp in urls:
        url = urls[Schemes.tcp]
        witer = spawn(TCPMessenger, hab=hab, wit=pre, url=url)
    else:
        raise ConfigurationError(f"unable to find a valid endpoint for witness {pre}")

    return witer


def streamMessengerFrom(hab, pre, urls, msg, headers=None, spawn=launch):
    """Create a stream messenger (HTTP or TCP) for a single outbound message.

    Parameters:
        hab (Habitat): Environment to use to look up witness URLs
        pre (str): qb64 identifier prefix of recipient to create a messanger for
        urls (dict): map of schemes to urls of available endpoints
        msg (bytes): bytes of message to send
        headers (dict): optional headers to send with HTTP requests

    Returns:
        Optional (TcpWitnesser, HTTPMessenger): witnesser for ensuring full reciepts"""
    if Schemes.http in urls or Schemes.https in urls:
        url = urls[Schemes.https] if Schemes.https in urls else urls[Schemes.http]
        witer = spawn(HTTPStreamMessenger, hab=hab, wit=pre, url=url, msg=msg, headers=headers)
    elif Schemes.tcp in urls:
        url = urls[Schemes.tcp]
        witer = spawn(TCPStreamMessenger, hab=hab, wit=pre, url=url, msg=msg)
    else:
        raise ConfigurationError(f"unable to find a valid endpoint for witness {pre}")

    return witer


def httpClient(hab, wit, spawn=launch):
    """ Create and return an HttpClient for the witness

    Parameters:
        hab (Habitat): Environment to use to look up witness URLs
        wit (str): qb64 identifier prefix of witness for which to create a client

    Returns:
        HttpClient: proxy of new client for connecting to remote identifier"""
    urls = hab.fetchUrls(eid=wit, scheme=Schemes.https) or hab.fetchUrls(eid=wit, scheme=Schemes.http)
    if not urls:
        raise MissingEntryError(f"unable to query witness {wit}, no http endpoint")

    url = urls[Schemes.https] if Schemes.https in urls else urls[Schemes.http]
    up = urlparse(url)
    return spawn(HttpClient, scheme=up.scheme, hostname=up.hostname, port=up.port, path=up.path)


def schemes(db, eids):
    """
    Creates a message bytearray of reply messages containing location records (URLs) and witness
    signatures, if any, for a given list of authorized endpoint role AIDs (eids).

    Returns:
        a bytearray of reply messages and their signatures

    Parameters:
        db (Baser): Hab database used to retrieve location records and witness signatures
        eids (list): list of endpoint role AIDs (eids) to retrieve location records and witness signatures for"""
    msgs = bytearray()
    for eid in eids:
        for scheme in Schemes:
            keys = (eid, scheme)
            said = db.lans.get(keys=keys)
            if said is not None:
                serder = db.rpys.get(keys=(said.qb64,))
                cigars = db.scgs.get(keys=(said.qb64,))

                if len(cigars) == 1:
                    (verfer, cigar) = cigars[0]
                    cigar.verfer = verfer
                else:
                    cigar = None
                msgs.extend(eventing.messagize(serder=serder,
                                               cigars=[cigar],
                                               framed=False,
                                               gvrsn=serder.pvrsn))
    return msgs
