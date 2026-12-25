# -*- encoding: utf-8 -*-
"""
KERI
keri.app.indirecting module

simple indirect mode demo support classes
"""
import platform
import threading
from functools import partial
from types import SimpleNamespace
from urllib.parse import urlparse
import falcon
import time
import sys
import traceback
from ordered_set import OrderedSet as oset

from ..acting import Actor, Poll, clock, halt
from ..help import Cues, Deck, ogler

from ..kering import (Version, Roles, Schemes, Ilks, Kinds,
                      MissingEntryError)
from ..recording import TopicsRecord
from ..core import (Kevery, parsing, routing, serdering,
                    Counter, receipt, Codens)
from ..end import loadEnds as loadEndingEnds
from ..help import nowUTC
from ..peer import Exchanger

from .habbing import GroupHab
from .directing import Correspondent, Directant
from .storing import Mailboxer, Respondant
from .httping import createCESRRequest, parseCesrHttpRequest, CESR_CONTENT_TYPE
from .forwarding import ForwardHandler
from .clienting import EventSource
from .serving import HttpServer
from .oobiing import Oobiery, loadEnds as loadOobiingEnds

logger = ogler.getLogger()


def setupWitness(hby, alias="witness", mbx=None, aids=None, tcpPort=5631, httpPort=5632,
                 keypath=None, certpath=None, cafilepath=None, **kwa):
    """
    Setup witness controller and start its actors

    Parameters:
        hby (Habery): database environment of the witness
        alias (str): name of the witness Hab, which is made when it does not exist
        mbx (Mailboxer|None): storage for mailboxes. None means open one
        aids (list|None): prefixes of controllers to witness for. None means any
        tcpPort (int|None): TCP port to listen on. None means no TCP
        httpPort (int): HTTP port to listen on
        keypath (str|None): file path of TLS private key
        certpath (str|None): file path of TLS signed certificate
        cafilepath (str|None): file path of TLS CA certificate chain
        kwa: other arguments of Habery.makeHab

    Returns:
        list: ActorRefs of started actors. All stop at hby.close()"""
    host = "0.0.0.0"
    if platform.system() == "Windows":
        host = "127.0.0.1"
    cues = Cues()  # of all processors, sent to Witness

    # make hab
    hab = hby.habByName(name=alias)
    if hab is None:
        hab = hby.makeHab(name=alias, transferable=False, **kwa)

    from ..vdr import Reger,Verifier  # dynamic import because of circular import

    reger = Reger(name=hab.name, db=hab.db, temp=hby.temp)
    verfer = Verifier(hby=hby, reger=reger)

    mbx = mbx if mbx is not None else Mailboxer(name=alias, base=hby.base, temp=hby.temp)
    mbx.master = hby.db  # one writer for both
    forwarder = ForwardHandler(hby=hby, mbx=mbx)
    exchanger = Exchanger(hby=hby, handlers=[forwarder])

    app = falcon.App(cors_enable=True)
    loadEndingEnds(app=app, hby=hby, default=hab.pre)
    loadOobiingEnds(app=app, hby=hby, prefix="/ext")

    rvy = routing.Revery(db=hby.db, cues=cues)
    kvy = Kevery(db=hby.db,
                cf=hby.cf,
                enableKram=True,
                lax=True,
                local=False,
                rvy=rvy,
                cues=cues)
    kvy.registerReplyRoutes(router=rvy.rtr)

    from ..vdr import Tevery  # dynamic import because of circular import

    tvy = Tevery(reger=verfer.reger,
                 db=hby.db,
                 local=False,
                 cues=cues)

    tvy.registerReplyRoutes(router=rvy.rtr)

    parser_version = kwa.get("version", hby.version)
    parser = parsing.Parser(framed=True,
                            kvy=kvy,
                            tvy=tvy,
                            exc=exchanger,
                            rvy=rvy,
                            version=parser_version)

    httpEnd = HttpEnd(mbx=mbx, parser=parser)
    app.add_route("/", httpEnd)
    receiptEnd = ReceiptEnd(hab=hab, aids=aids, version=parser_version)
    app.add_route("/receipts", receiptEnd)
    queryEnd = QueryEnd(hab=hab, reger=reger)
    app.add_route("/query", queryEnd)

    refs = [Witness.start(hby=hby, hab=hab, kvy=kvy, tvy=tvy, rvy=rvy, exc=exchanger, cues=cues,
                          mbx=mbx, reger=reger, aids=aids, queries=httpEnd.qrycues),
            Oobiery.start(hby=hby)]
    try:
        try:
            refs.append(createHttpServer(host, httpPort, app, keypath, certpath, cafilepath,
                                         db=hby.db))
        except OSError as ex:
            raise RuntimeError(f"cannot create http server on port {httpPort}") from ex

        if tcpPort is not None:
            try:
                refs.append(Directant.start(hab=hab, port=tcpPort, verifier=verfer))
            except OSError as ex:
                raise RuntimeError(f"cannot create tcp server on port {tcpPort}") from ex
    except RuntimeError:
        halt(*reversed(refs))
        raise

    return refs


def createHttpServer(host, port, app, keypath=None, certpath=None, cafilepath=None, db=None):
    """
    Create an HTTP or HTTPS server depending on whether TLS key material is present

    Parameters:
        host(str) : host to bind to for this server, or None for default of '0.0.0.0', all ifaces
        port (int)         : port to listen on for all HTTP(s) server instances
        app (falcon.App)   : application instance to pass to the http.Server instance
        keypath (string)   : the file path to the TLS private key
        certpath (string)  : the file path to the TLS signed certificate (public key)
        cafilepath (string): the file path to the TLS CA certificate chain file
        db (LMDBer|None)   : database whose Scribe runs the responders of app
    Returns:
        ActorRef: of started HttpServer. Its port is bound, or OSError raised"""
    kwa = dict()
    if keypath is not None and certpath is not None and cafilepath is not None:
        kwa = dict(keypath=keypath, certpath=certpath, cafilepath=cafilepath)
    return HttpServer.start(app, host=host, port=port, db=db, **kwa)


class Witness(Actor):
    """ Coordinates the parts of a witness. Processes escrows and routes the cues of
    its processors, each to who can respond to it.

    Closes the databases of the witness, other than those of its Habery, when it
    stops."""

    Period = 0.25  # seconds between processing escrows

    def __init__(self, hby, hab, kvy, tvy, rvy, exc, cues, mbx, reger=None,
                 aids=None, queries=None):
        """
        Parameters:
            hby (Habery): of the witness
            hab (Hab): of the witness
            kvy (Kevery): processor of key events
            tvy (Tevery|None): processor of transaction events
            rvy (Revery): processor of reply messages
            exc (Exchanger): processor of exn messages
            cues (Cues): of these processors
            mbx (Mailboxer): storage for mailboxes
            reger (Reger|None): database of tvy
            aids (list|None): prefixes of controllers to witness for. None means any
            queries (Deck|None): gets each cue about a mailbox query, for the
                connection on which the query came in"""
        super().__init__(db=hby.db)
        self.hby = hby
        self.hab = hab
        self.kvy = kvy
        self.tvy = tvy
        self.rvy = rvy
        self.exc = exc
        self.cues = cues
        self.mbx = mbx
        self.reger = reger
        self.aids = aids
        self.queries = queries if queries is not None else Deck()

    @property
    def respondant(self):
        """Proxy of Respondant that sends what cues call for"""
        return self.child(Respondant, hby=self.hby, mbx=self.mbx, aids=self.aids)

    def opened(self):
        self.cues.subscribe(self.me.cue)
        print("Witness", self.hab.name, ":", self.hab.pre)
        self.sweep()

    def closed(self):
        self.cues.subscribe(None)
        for db in (self.mbx, self.reger):
            if db is not None and db.opened:
                db.close(clear=db.temp)

    def sweep(self):
        """Process escrows, again after .Period seconds"""
        self.step(self.processEscrows)
        self.later(self.Period, self.sweep)

    def processEscrows(self):
        """Process escrows of each processor"""
        self.kvy.processEscrows()
        self.rvy.processEscrowReply()
        if self.tvy is not None:
            self.tvy.processEscrows()
        self.exc.processEscrow()

    def cue(self, cue):
        """Pass on one cue of a processor

        Parameters:
            cue (dict): kind "stream" is a mailbox query. The rest goes to the
                Respondant"""
        if cue["kin"] == "stream":
            self.queries.append(cue)
        else:
            self.respondant.cue.defer(cue)

class Indirector(Correspondent):
    """
    Base class for indirect mode KERI controller with habitat and a TCP client for
    talking to a witness

    Attributes:
        hab (Habitat): local controller's context
        client (ActorProxy): of TcpClient, operated elsewhere"""

    def __init__(self, hab, client, direct=True):
        """
        Initialize instance.

        Parameters:
            hab (Habitat): local controller's context
            client (ActorProxy): of TcpClient
            direct (bool): True means direct mode process cured receipts
                False means indirect mode don't process cue'ed receipts"""
        self.direct = bool(direct)
        super().__init__(hab, Kevery(db=hab.db, lax=False, local=False,
                                     cloned=not self.direct, direct=self.direct),
                         cued=self.direct)
        self.client = client

    def opened(self):
        super().opened()
        self.client.subscribe.defer(self.me.received)

    def transmit(self, msg):
        self.client.send.defer(bytes(msg))


class MailboxDirector(Actor):
    """
    Fetches messages from the mailboxes of local identifiers and processes them. Has
    a Poller for each witness and mailbox of each identifier.

    Attributes:
        hby (Habery): the Habery in which mailbox messages are routed
        topics (list): mailbox topics to fetch
        verifier (Verifier): TEL event acceptor and validator
        exchanger (Exchanger): Exchange (exn) message delivery component
        kvy (Kevery): processor of key events
        rvy (Revery): processor of reply messages
        tvy (Tevery|None): processor of transaction events
        cues (Cues): of these processors
        times (dict): datetime of last message received, keyed by topic"""

    Period = 0.25  # seconds between processing escrows

    def __init__(self, hby, topics, verifier=None, kvy=None, exc=None, cues=None, rvy=None,
                 tvy=None, witnesses=True, version=None, gvrsn=None, kind=None):
        """
        Initialize instance.

        Parameters:
            hby (Habery): the Habery in which mailbox messages are routed
            topics (list): mailbox topics to fetch
            verifier (Verifier|None): for TEL events
            kvy (Kevery|None): processor of key events. None means make one
            exc (Exchanger|None): processor of exn messages
            cues (Cues|None): for processors made here
            rvy (Revery|None): processor of reply messages. None means make one
            tvy (Tevery|None): processor of transaction events. None means make one
                when there is a verifier
            witnesses (bool): True means poll witnesses too, else only mailboxes
            version (Versionage|None): protocol version of messages
            gvrsn (Versionage|None): genus version of messages
            kind (str|None): serialization kind of queries"""
        super().__init__(db=hby.db)
        self.hby = hby
        self.verifier = verifier
        self.exchanger = exc
        self.topics = topics
        self.prefixes = oset()
        self.polled = set()  # (prefix, witness or mailbox) of each Poller
        self.cues = cues if cues is not None else Cues()
        self.witnesses = witnesses
        self.version = version
        self.gvrsn = version if gvrsn is None else gvrsn
        self.kind = kind
        self.times = dict()

        self.rtr = routing.Router()
        self.rvy = rvy if rvy is not None else routing.Revery(db=self.hby.db, rtr=self.rtr, cues=cues,
                                                              lax=True, local=False)

        # needs unique kevery with ims per remoter connnection
        self.kvy = kvy if kvy is not None else Kevery(db=self.hby.db,
                                                        cues=self.cues,
                                                        rvy=self.rvy,
                                                        lax=True,
                                                        local=False,
                                                        direct=False)
        self.kvy.registerReplyRoutes(self.rtr)

        if self.verifier is not None:
            from ..vdr import Tevery  # dynamic import because of circular import

            self.tvy = tvy if tvy is not None else Tevery(reger=self.verifier.reger,
                                                          db=self.hby.db, rvy=self.rvy,
                                                          lax=True, local=False, cues=self.cues)
            self.tvy.registerReplyRoutes(self.rtr)
        else:
            self.tvy = None

        self._registerAuxiliaryRoutes()

        self.parser = parsing.Parser(framed=True,
                                     kvy=self.kvy,
                                     tvy=self.tvy,
                                     exc=self.exchanger,
                                     rvy=self.rvy,
                                     vry=self.verifier,
                                     version=self.version if self.version is not None else Version)

    def _registerAuxiliaryRoutes(self):
        """Bind this inbound query and reply pipeline to configured services."""
        auxiliary = getattr(self.hby.kvy.queryHandler, "__self__", None)
        if auxiliary is not None:
            from ..acdc.auxing import AuxiliaryHandler
            if isinstance(auxiliary, AuxiliaryHandler):
                auxiliary.registerRoutes(self.kvy, self.rvy.rtr)

    def opened(self):
        # Services may be configured after construction but before start
        self._registerAuxiliaryRoutes()
        self.sweep()

    def sweep(self):
        """Add pollers for new identifiers and process escrows, again after .Period
        seconds"""
        for pre, hab in list(self.hby.habs.items()):
            if pre not in self.prefixes and hab.accepted:
                self.addPollers(hab)
        self.step(self.processEscrows)
        self.later(self.Period, self.sweep)

    def processEscrows(self):
        """Process escrows of each processor"""
        self.kvy.processEscrows()
        self.rvy.processEscrowReply()
        if self.exchanger is not None:
            self.exchanger.processEscrow()
        if self.tvy is not None:
            self.tvy.processEscrows()
        if self.verifier is not None:
            self.verifier.processEscrows()

    def addPollers(self, hab):
        """ add mailbox pollers for every witness for this prefix identifier

        Parameters:
            hab (Hab): the Hab of the prefix"""
        for (_, erole, eid), end in hab.db.ends.getTopItemIter(keys=(hab.pre, Roles.mailbox)):
            if end.allowed:
                self.addPoller(hab, witness=eid)

        if self.witnesses:
            for wit in hab.kever.wits:
                self.addPoller(hab, witness=wit)

        self.prefixes.add(hab.pre)

    def addPoller(self, hab, witness):
        """ add mailbox poller for one witness or mailbox, unless there is one. A
        witness can be the mailbox too, and two pollers would get each message twice

        Parameters:
            hab (Hab): the Hab of the prefix
            witness (str): qb64 of witness or mailbox"""
        if (hab.pre, witness) in self.polled:
            return
        self.polled.add((hab.pre, witness))
        self.spawn(Poller, hab=hab, topics=self.topics, witness=witness,
                   received=self.me.received, version=self.version,
                   gvrsn=self.gvrsn, kind=self.kind)

    def received(self, msg, pre, witness, topic, idx):
        """Message from Poller. Processes msg and records that it was, in one step

        Parameters:
            msg (bytes): KERI message with attachments
            pre (str): qb64 of identifier whose mailbox it is
            witness (str): qb64 of witness or mailbox that had msg
            topic (str): of msg in the mailbox
            idx (int): of msg in topic"""
        self.times[topic] = nowUTC()
        self.step(self._receive, msg, (pre, witness), topic, idx)

    def _receive(self, msg, keys, topic, idx):
        self.parser.parse(ims=bytearray(msg), local=True)
        if (rec := self.hby.db.tops.get(keys)) is None:
            rec = TopicsRecord(topics=dict())
        rec.topics[topic] = idx
        self.hby.db.tops.pin(keys, rec)


def mailboxSource(hab, witness, msg, timeout):
    """Returns EventSource of the messages in a mailbox

    Parameters:
        hab (Hab): environment to use to look up the URLs of witness
        witness (str): qb64 of the witness or mailbox to ask
        msg (bytes): signed mbx query
        timeout (float): seconds without data after which the source ends"""
    urls = (hab.fetchUrls(eid=witness, scheme=Schemes.https) or
            hab.fetchUrls(eid=witness, scheme=Schemes.http))
    if not urls:
        raise MissingEntryError(f"unable to query witness {witness}, no http endpoint")
    up = urlparse(urls[Schemes.https] if Schemes.https in urls else urls[Schemes.http])
    client = SimpleNamespace(request=partial(EventSource, up.scheme, up.hostname, up.port,
                                             timeout=timeout))
    return createCESRRequest(msg, client, dest=witness)


class Poller(Actor):
    """
    Polls remote SSE endpoint for event that are KERI messages to be processed"""

    Window = 30.0  # seconds after which to ask again

    def __init__(self, hab, witness, topics, received, retry=1000, version=None, gvrsn=None, kind=None):
        """
        Polls a witness for mailbox messages as SSE events

        Parameters:
            hab (Hab): whose mailbox to poll
            witness (str): qb64 of witness or mailbox to poll
            topics (list): to ask for
            received (CallableProxy): called for each message with arguments as
                MailboxDirector.received
            retry (int): milliseconds between requests until remote sends its own.
            version (Versionage|None): protocol version of query
            gvrsn (Versionage|None): genus version of query
            kind (str|None): serialization kind of query"""
        super().__init__(db=hab.db)
        self.hab = hab
        self.pre = hab.pre
        self.witness = witness
        self.topics = topics
        self.retry = retry
        self._received = received
        kwa = dict(version=version, gvrsn=version if gvrsn is None else gvrsn, kind=kind)
        self._kwa = {key: val for key, val in kwa.items() if val is not None}
        self._last = dict()  # index of last message by topic

    def opened(self):
        if (witrec := self.hab.db.tops.get((self.pre, self.witness))) is not None:
            self._last.update(witrec.topics)
        self.me.poll.defer()

    def poll(self):
        """Ask for messages, pass on those that arrive within .Window seconds and
        arrange to do so again"""
        try:
            source = self._source()
        except MissingEntryError as e:
            traceback.print_exception(e, file=sys.stderr)  # logging
        else:
            forget = self.onHalt(source.close)
            cancel = clock.after(self.Window, source.close)
            try:
                for evt in source:
                    self._event(evt)
            finally:
                cancel()
                forget()

        if self.retry > 0:
            self.later(self.retry / 1000, self.poll)

    def _source(self):
        """Returns EventSource of a query for messages after the last ones"""
        topics = {topic: self._last[topic] + 1 if topic in self._last else 0
                  for topic in self.topics}
        hab = self.hab.mhab if isinstance(self.hab, GroupHab) else self.hab
        msg = hab.query(pre=self.pre, src=self.witness, route="mbx",
                        query=dict(pre=self.pre, topics=topics), **self._kwa)
        return mailboxSource(self.hab, self.witness, msg, timeout=self.Window)

    def _event(self, evt):
        """Pass on message in one event"""
        if "retry" in evt:
            self.retry = evt["retry"]
        if "id" not in evt or "data" not in evt or "name" not in evt:
            if evt.keys() != {"retry"}:
                logger.error(f"bad mailbox event: {evt}")
            return
        idx, msg, topic = evt["id"], evt["data"], evt["name"]

        if not idx or not msg or not topic:
            logger.error(f"bad mailbox event: {evt}")
            return

        self._last[topic] = int(idx)
        self._received.defer(msg.encode("utf-8"), self.pre, self.witness, topic, int(idx))


class HttpEnd:
    """
    HTTP handler that accepts and KERI events POSTed as the body of a request with all attachments to
    the message as a CESR attachment HTTP header.  KEL Messages are processed and added to the database
    of the provided Habitat.

    This also handles `req`, `exn` and `tel` messages that respond with a KEL replay."""

    TimeoutQNF = 30
    TimeoutMBX = 5

    def __init__(self, rxbs=None, mbx=None, qrycues=None, parser=None):
        """
        Create the KEL HTTP server from the Habitat with an optional Falcon App to
        register the routes with.

        Parameters
             rxbs (bytearray): output queue of bytes for message processing. Not used
                when there is a parser
             mbx (Mailboxer): Mailbox storage
             qrycues (Deck): inbound qry response queues
             parser (Parser): processes each message before the response is sent"""
        self.rxbs = rxbs if rxbs is not None else bytearray()

        self.mbx = mbx
        self.qrycues = qrycues if qrycues is not None else Deck()
        self.parser = parser

    def accept(self, msg):
        """Process message

        Parameters:
            msg (bytearray): message with attachments"""
        if self.parser is not None:
            self.parser.parse(ims=msg, local=True)
        else:
            self.rxbs.extend(msg)

    def on_post(self, req, rep):
        """
        Handles POST for KERI event messages.

        Parameters:
            req (Request) Falcon HTTP request
            rep (Response) Falcon HTTP response

        .. code-block:: none

            ---
            summary:  Accept KERI events with attachment headers and parse
            description:  Accept KERI events with attachment headers and parse.
            tags:
               - Events
            requestBody:
               required: true
               content:
                 application/json:
                   schema:
                     type: object
                     description: KERI event message
            responses:
               200:
                  description: Mailbox query response for server sent events
               204:
                  description: KEL or EXN event accepted."""
        if req.method == "OPTIONS":
            rep.status = falcon.HTTP_200
            return

        rep.set_header('Cache-Control', "no-cache")
        rep.set_header('connection', "close")

        cr = parseCesrHttpRequest(req=req)
        serder = serdering.SerderKERI(sad=cr.payload, verify=False)
        msg = bytearray(serder.raw)
        msg.extend(cr.attachments.encode("utf-8"))

        self.accept(msg)
        if serder.proto in ("ACDC",):
            rep.set_header('Content-Type', "application/json")
            rep.status = falcon.HTTP_204
        else:
            ilk = serder.sad["t"]
            if ilk in (Ilks.icp, Ilks.rot, Ilks.ixn, Ilks.dip, Ilks.drt, Ilks.exn, Ilks.rpy, Ilks.xip):
                rep.set_header('Content-Type', "application/json")
                rep.status = falcon.HTTP_204
            elif ilk in (Ilks.vcp, Ilks.vrt, Ilks.iss, Ilks.rev, Ilks.bis, Ilks.brv):
                rep.set_header('Content-Type', "application/json")
                rep.status = falcon.HTTP_204
            elif ilk in (Ilks.qry,):
                if serder.sad["r"] in ("mbx",):
                    rep.set_header('Content-Type', "text/event-stream")
                    rep.status = falcon.HTTP_200
                    rep.stream = QryRpyMailboxIterable(mbx=self.mbx, cues=self.qrycues, said=serder.said)
                else:
                    rep.set_header('Content-Type', "application/json")
                    rep.status = falcon.HTTP_204

    def on_put(self, req, rep):
        """
        Handles PUT for KERI mbx event messages.

        Parameters:
            req (Request) Falcon HTTP request
            rep (Response) Falcon HTTP response

        .. code-block:: none

            ---
            summary:  Accept KERI events with attachment headers and parse
            description:  Accept KERI events with attachment headers and parse.
            tags:
               - Events
            requestBody:
               required: true
               content:
                 application/json:
                   schema:
                     type: object
                     description: KERI event message
            responses:
               200:
                  description: Mailbox query response for server sent events
               204:
                  description: KEL or EXN event accepted."""
        if req.method == "OPTIONS":
            rep.status = falcon.HTTP_200
            return

        rep.set_header('Cache-Control', "no-cache")
        rep.set_header('connection', "close")

        self.accept(bytearray(req.bounded_stream.read()))

        rep.set_header('Content-Type', "application/json")
        rep.status = falcon.HTTP_204


class QryRpyMailboxIterable:
    """Response stream for a mailbox query. Starts with the cue that the Kevery makes
    once it accepts the query with .said"""
    _access = threading.Lock()  # for cues, shared by all connections

    def __init__(self, cues, mbx, said, retry=5000):
        self.mbx = mbx
        self.retry = retry
        self.cues = cues
        self.said = said
        self.iter = None

    def __iter__(self):
        return self

    def __next__(self):
        if self.iter is None:
            cue = self._take()
            if cue is None:
                time.sleep(0.05)  # in thread of connection
            elif cue["kin"] == "stream":
                self.iter = iter(MailboxIterable(mbx=self.mbx, pre=cue["pre"], topics=cue["topics"],
                                                 retry=self.retry))

            return b''

        return next(self.iter)

    def _take(self):
        """Returns cue for the query with .said, if any yet. Leaves those for other
        connections"""
        with self._access:
            for _ in range(len(self.cues)):
                cue = self.cues.popleft()
                if cue["serder"].said == self.said:
                    return cue
                self.cues.append(cue)
        return None


class MailboxIterable:
    TimeoutMBX = 30000000

    def __init__(self, mbx, pre, topics, retry=5000):
        self.mbx = mbx
        self.pre = pre
        self.topics = topics
        self.retry = retry

    def __iter__(self):
        self.start = self.end = time.perf_counter()
        return self

    def __next__(self):
        if self.mbx.opened and self.end - self.start < self.TimeoutMBX:
            if self.start == self.end:
                self.end = time.perf_counter()
                return bytearray(f"retry: {self.retry}\n\n".encode("utf-8"))

            data = bytearray()
            for topic, idx in self.topics.items():
                key = self.pre + topic
                for fn, _, msg in self.mbx.cloneTopicIter(key, idx):
                    data.extend(bytearray("id: {}\nevent: {}\nretry: {}\ndata: ".format(fn, topic, self.retry)
                                          .encode("utf-8")))
                    data.extend(msg)
                    data.extend(b'\n\n')
                    idx = idx + 1
                    self.start = time.perf_counter()

                self.topics[topic] = idx

            if not data:  # let connection's thread rest until there may be more
                self.mbx.rest(Poll)

            self.end = time.perf_counter()
            return data

        raise StopIteration


class ReceiptEnd:
    """ Endpoint class for Witnessing receipting functionality

     Most times a witness will be able to return its receipt for an event inband.  This API
     will provide that functionality.  When an event needs to be escrowed, this POST API
     will return a 202 and also provides a generic GET API for retrieving a receipt for any
     event."""

    def __init__(self, hab, aids=None, version=None):
        """
        Parameters:
            hab (Hab): of the witness
            aids (list|None): prefixes of controllers to witness for. None means any
            version (Versionage|None): protocol version of receipts"""
        self.hab = hab
        self.aids = aids
        self.version = version if version is not None else self.hab.psr.version
        self.psr = parsing.Parser(framed=True,
                                  kvy=self.hab.kvy,
                                  version=self.version)

    def on_post(self, req, rep):
        """  Receipt POST endpoint handler

        Parameters:
            req (Request): Falcon HTTP request object
            rep (Response): Falcon HTTP response object"""

        if req.method == "OPTIONS":
            rep.status = falcon.HTTP_200
            return

        rep.set_header('Cache-Control', "no-cache")
        rep.set_header('connection', "close")

        cr = parseCesrHttpRequest(req=req)
        serder = serdering.SerderKERI(sad=cr.payload, kind=Kinds.json)

        pre = serder.ked["i"]
        if self.aids is not None and pre not in self.aids:
            raise falcon.HTTPBadRequest(description=f"invalid AID={pre} for witnessing receipting")

        ilk = serder.ked["t"]
        if ilk not in (Ilks.icp, Ilks.rot, Ilks.ixn, Ilks.dip, Ilks.drt):
            raise falcon.HTTPBadRequest(description=f"invalid event type ({ilk})for receipting")

        msg = bytearray(serder.raw)
        msg.extend(cr.attachments.encode("utf-8"))

        self.psr.parseOne(ims=msg, local=True)

        if pre in self.hab.kevers:
            kever = self.hab.kevers[pre]
            wits = kever.wits

            if self.hab.pre not in wits:
                raise falcon.HTTPBadRequest(description=f"{self.hab.pre} is not a valid witness for {pre} event at "
                                                        f"{serder.sn}: wits={wits}")

            rct = self.hab.receipt(serder, framed=True,
                                   version=self.version, kind=serder.kind,
                                   gvrsn=self.version)

            self.psr.parseOne(bytes(rct))

            rep.set_header('Content-Type', CESR_CONTENT_TYPE)
            rep.status = falcon.HTTP_200
            rep.data = bytes(rct)
        else:
            rep.status = falcon.HTTP_202

    def on_get(self, req, rep):
        """  Receipt GET endpoint handler

        Parameters:
            req (Request): Falcon HTTP request object
            rep (Response): Falcon HTTP response object"""
        pre = req.get_param("pre")
        sn = req.get_param_as_int("sn")
        said = req.get_param("said")

        if pre is None:
            raise falcon.HTTPBadRequest(description="query param 'pre' is required")

        preb = pre.encode("utf-8")

        if sn is None and said is None:
            raise falcon.HTTPBadRequest(description="either 'sn' or 'said' query param is required")

        if sn is not None:
            said = self.hab.db.kels.getLast(keys=preb, on=sn)
        if said is None:
            raise falcon.HTTPNotFound(description=f"event for {pre} at {sn} ({said}) not found")
        said = said.encode("utf-8")
        if not (serder := self.hab.db.evts.get(keys=(preb, said))):
            raise falcon.HTTPNotFound(description="Missing event for dig={}.".format(said))
        if serder.sn > 0:
            wits = [wit.qb64 for wit in self.hab.kvy.fetchWitnessState(pre, serder.sn)]
        else:
            wits = serder.ked["b"]

        if self.hab.pre not in wits:
            raise falcon.HTTPBadRequest(description=f"{self.hab.pre} is not a valid witness for {pre} event at "
                                                    f"{serder.sn}, {wits}")
        rserder = receipt(pre=pre,
                          sn=sn,
                          said=said.decode("utf-8"),
                          version=self.version,
                          gvrsn=self.version,
                          kind=serder.kind)
        rct = bytearray(rserder.raw)
        if wigers := self.hab.db.wigs.get(keys=(preb, said)):
            rct.extend(Counter(Codens.WitnessIdxSigs, count=len(wigers),
                               version=self.version).qb64b)
            for wiger in wigers:
                rct.extend(wiger.qb64b)

        rep.set_header('Content-Type', CESR_CONTENT_TYPE)
        rep.status = falcon.HTTP_200
        rep.data = bytes(rct)

class QueryEnd:
    """ Endpoint class for quering witness for KELs and TELs using HTTP GET"""

    def __init__(self, hab, reger):
        self.hab = hab
        self.reger = reger

    def on_get(self, req, rep):
        """ Handles GET requests to query KEL or TEL events of a pre from a witness.

            Parameters:
                req (Request) Falcon HTTP request
                rep (Response) Falcon HTTP response

                Query Parameters:
                typ (string): The type of event data to query for. Accepted values are:
                    - 'kel': Retrieve KEL events for a specified 'pre'.
                    - 'tel': Retrieve TEL events  based on 'reg' or 'vcid'.

                pre (string, optional): For 'kel' queries, the specific 'pre' to query.
                sn (int, optional): For "kel" queries. If provided, returns events with seq-num >= sn.

                reg (string, optional): For 'tel' queries, registry pre. Required if vcid not provided.
                vcid (string, optional): For 'tel' queries, credential said. Required if reg not provided.

                Response:
                    - 200 OK: Returns event data in "application/cesr" format.
                    - 400 Bad Request: Returned if required query parameters are missing or if an invalid `typ` is specified.

                Example:
                    - /query?typ=kel&pre=ELZ1KBCFOmdj1RPu6kMUnzgMBTl4YsHfpw7wIGvLgW5W
                    - /query?typ=kel&pre=ELZ1KBCFOmdj1RPu6kMUnzgMBTl4YsHfpw7wIGvLgW5W&sn=5
                    - /query?typ=tel&reg=EHrbPfpRLU9wpFXTzGY-LIo2FjMiljjEnt238eWHb7yZ&vcid=EO5y0jMXS5XKTYBKjCUPmNKPr1FWcWhtKwB2Go2ozvr0"""

        typ = req.get_param("typ")

        if not typ:
            raise falcon.HTTPBadRequest(description="'typ' query param is required")

        if typ == "kel":
            pre = req.get_param("pre")

            if not pre:
                raise falcon.HTTPBadRequest(description="'pre' query param is required")

            evnts = bytearray()

            sn = req.get_param_as_int("sn")
            vrsn = self.hab.kevers[pre].serder.pvrsn if pre in self.hab.kevers else Version
            if sn is not None: ## query for event with seq-num >= sn
                dig = self.hab.db.kels.getLast(keys=pre, on=sn)
                if dig is None:
                    raise falcon.HTTPBadRequest(description=f"non-existant event at seq-num {sn}")
                for dig in self.hab.db.kels.getAllIter(keys=pre, on=sn):
                    try:
                        dig = dig.encode("utf-8")
                        msg = self.hab.db.cloneEvtMsg(pre=pre, fn=0, dig=dig, version=vrsn)
                    except Exception:
                        continue  # skip this event
                    evnts.extend(msg)
            else:
                for msg in self.hab.db.clonePreIter(pre=pre, version=vrsn):
                    evnts.extend(msg)


            rep.set_header('Content-Type', CESR_CONTENT_TYPE)
            rep.status = falcon.HTTP_200
            rep.data = bytes(evnts)

        elif typ == "tel":
            regk = req.get_param("reg")
            vcid = req.get_param("vcid")

            if not regk and not vcid:
                raise falcon.HTTPBadRequest(description="Either 'reg' or 'vcid' query param is required for TEL query")

            evnts = bytearray()
            if regk is not None:
                cloner = self.reger.clonePreIter(pre=regk)
                for msg in cloner:
                    evnts.extend(msg)

            if vcid is not None:
                cloner = self.reger.clonePreIter(pre=vcid)
                for msg in cloner:
                    evnts.extend(msg)

            rep.set_header('Content-Type', CESR_CONTENT_TYPE)
            rep.status = falcon.HTTP_200
            rep.data = bytes(evnts)

        else:
            rep.set_header('Content-Type', "application/json")
            rep.text = "unkown query type."
            rep.status = falcon.HTTP_400
