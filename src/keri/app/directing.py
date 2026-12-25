# -*- encoding: utf-8 -*-
"""
KERI
keri.app.directing module

Actors for direct mode, where two controllers exchange messages over a TCP
connection
"""
import itertools
import time

from ..acting import Actor, Poll
from ..help import Deck, ogler

from ..core import Kevery, Revery, Parser
from ..vdr import Tevery
from .serving import TcpServer, listen
from .clienting import Receiver

logger = ogler.getLogger()


class Director(Actor):
    """Base class for direct mode KERI controller with habitat and TCP client.
    Subclasses override .direct with what to send.

    Attributes:
        hab (Habitat): Local controller's Habitat instance.
        client (ActorProxy): of TcpClient, operated elsewhere"""

    def __init__(self, hab, client, version=None, kind=None):
        """Initialize instance.

        Parameters:
            hab (Habitat): Habitat instance.
            client (ActorProxy): of TcpClient. Assumes started and stopped elsewhere.
            version (Versionage|None): protocol version of messages created
            kind (str|None): serialization kind of messages created"""
        super().__init__(db=hab.db)
        self.hab = hab
        self.client = client  # use client to initiate comms
        self.version = version if version is not None else self.hab.psr.version
        self.kind = kind if kind is not None else self.hab.iserder.kind

    def direct(self):
        """Override in subclass. Returns True when everything has been sent"""
        return True

    def send(self, msg):
        """Send msg to remote. Returns once sent"""
        self.wait(self.client.send(bytes(msg)))
        logger.info("%s: %s sent event:\n%s\n\n", self.hab.name, self.hab.pre, bytes(msg))

    def sendOwnEvent(self, sn):
        """Send own event at the given sequence number to the connected remote.

        Parameters:
            sn (int): Sequence number of the event to retrieve and transmit."""
        self.send(self.hab.msgOwnEvent(sn=sn, framed=True, gvrsn=self.version))

    def sendOwnInception(self):
        """Send own inception event (sequence number 0) to the connected remote."""
        self.sendOwnEvent(sn=0)


class Correspondent(Actor):
    """Base class of actors that process the KERI message stream from one remote
    and send back what results, such as receipts.

    Attributes:
        hab (Habitat): Local controller's Habitat instance.
        kevery (Kevery): processor of incoming key events
        tevery (Tevery|None): processor of incoming transaction events
        parser (Parser): of the incoming stream"""

    Period = 0.25  # seconds between processing escrows

    def __init__(self, hab, kevery, tevery=None, exchanger=None, rvy=None, cued=True):
        """
        Parameters:
            hab (Habitat): Local controller's Habitat instance.
            kevery (Kevery): processor of incoming key events
            tevery (Tevery|None): processor of incoming transaction events
            exchanger (Exchanger|None): processor of exn messages
            rvy (Revery|None): processor of reply messages
            cued (bool): True means respond to cues of kevery"""
        super().__init__(db=hab.db)
        self.hab = hab
        self.kevery = kevery
        self.tevery = tevery
        self.parser = Parser(framed=True,
                             kvy=kevery,
                             tvy=tevery,
                             exc=exchanger,
                             rvy=rvy,
                             version=hab.psr.version)
        self._cued = cued

    def opened(self):
        if self._cued:
            self.kevery.cues.subscribe(self.me.cue)
        self.sweep()

    def received(self, data):
        """Process data that arrived from the remote"""
        logger.info("%s received:\n%s\n...\n", self.hab.name, data[:1024])
        self.parser.feed(data, local=True)

    def cue(self, cue):
        """Send the remote what one cue of .kevery calls for"""
        for msg in self.step(self._respond, cue):
            self.sendMessage(msg, label="chit or receipt or replay")

    def _respond(self, cue):
        msgs = self.hab.processCuesIter(Deck([cue]))
        return [bytearray(itertools.chain(*msg)) if isinstance(msg, list) else msg
                for msg in msgs]

    def sweep(self):
        """Process escrows, again after .Period seconds"""
        self.step(self.processEscrows)
        self.later(self.Period, self.sweep)

    def processEscrows(self):
        """Process escrows of each processor"""
        self.kevery.processEscrows()
        if self.tevery is not None:
            self.tevery.processEscrows()

    def sendMessage(self, msg, label=""):
        """Send msg to remote

        Parameters:
            msg (bytes): Serialized message bytes to send.
            label (str): Descriptive label used in log output."""
        self.transmit(msg)
        logger.info("%s sent %s:\n%d\n\n", self.hab.name, label, len(msg))

    def transmit(self, msg):
        """Override in subclass to send msg to the remote"""


class Reactor(Correspondent):
    """Processes what a remote sends back over an outgoing connection.

    Attributes:
        client (ActorProxy): of TcpClient used for both receive and transmit"""

    def __init__(self, hab, client, verifier=None, exchanger=None, direct=True):
        """Initialize instance.

        Parameters:
            hab (Habitat): Local controller's Habitat instance.
            client (ActorProxy): of TcpClient. Assumes started and stopped elsewhere.
            verifier (Verifier): Optional Verifier for TEL processing.
            exchanger (Exchanger): Optional Exchanger for exn processing.
            direct (bool): True means direct mode: process cued receipts.
                False means indirect mode: do not process cued receipts."""
        self.verifier = verifier
        self.direct = bool(direct)
        kevery = Kevery(db=hab.db, lax=False, local=False, direct=self.direct)
        tevery = (Tevery(reger=verifier.reger, db=hab.db, local=False)
                  if verifier is not None else None)
        super().__init__(hab, kevery, tevery=tevery, exchanger=exchanger)
        self.client = client

    def opened(self):
        super().opened()
        self.client.subscribe.defer(self.me.received)

    def transmit(self, msg):
        self.client.send.defer(bytes(msg))


class Directant(Actor):
    """Accepts TCP connections, starting a Reactant for each

    Attributes:
        hab (Habitat): Local controller's Habitat instance.
        verifier (Verifier): Optional Verifier for TEL processing.
        exchanger (Exchanger): Optional Exchanger for exn message processing.
        port (int): on which connections are accepted"""

    def __init__(self, hab, port, host="", verifier=None, exchanger=None):
        """Listens at once, so raises OSError when port is taken.

        Parameters:
            hab (Habitat): Local controller's Habitat instance.
            port (int): to listen on. 0 means any free port
            host (str): address to listen on. Empty for all interfaces
            verifier (Verifier): Optional Verifier for TEL processing.
            exchanger (Exchanger): Optional Exchanger for exn processing."""
        super().__init__(db=hab.db)
        self.hab = hab
        self.verifier = verifier
        self.exchanger = exchanger
        self._sock = listen(host, port)
        self.port = self._sock.getsockname()[1]

    def opened(self):
        self.spawn(TcpServer, self.me.connected, sock=self._sock)

    def connected(self, wire):
        """Message from TcpServer about a new connection

        Parameters:
            wire (Wire): the connection"""
        self.spawn(Reactant, hab=self.hab, wire=wire, verifier=self.verifier,
                   exchanger=self.exchanger)


class Reactant(Correspondent):
    """Processes what the remote of one incoming connection sends. Stops when the
    remote closes the connection or is idle for .Idle seconds.

    Attributes:
        wire (Wire): connection used for both receive and transmit"""

    Idle = 1.0  # seconds
    Vital = False  # a remote must not be able to stop the program

    def __init__(self, hab, wire, verifier=None, exchanger=None):
        """Initialize instance.

        Parameters:
            hab (Habitat): Local controller's Habitat instance.
            wire (Wire): connection to remote. Closed when this actor stops
            verifier (Verifier): Optional Verifier for TEL processing.
            exchanger (Exchanger): Optional Exchanger for exn processing."""
        self.verifier = verifier
        rvy = Revery(db=hab.db)
        kevery = Kevery(db=hab.db, cf=hab.cf, enableKram=True,
                        lax=False, local=False, rvy=rvy)
        tevery = None
        if verifier is not None:
            tevery = Tevery(reger=verifier.reger, db=hab.db, local=False, rvy=rvy)
            tevery.registerReplyRoutes(router=rvy.rtr)
        kevery.registerReplyRoutes(router=rvy.rtr)
        super().__init__(hab, kevery, tevery=tevery, exchanger=exchanger, rvy=rvy)
        self.wire = wire

    def opened(self):
        super().opened()
        self.spawn(Receiver, self.wire, self.me.received, self.me.cutoff)
        self.refresh()

    def closed(self):
        self.wire.close()

    def received(self, data):
        super().received(data)
        self.refresh()

    def transmit(self, msg):
        self.wire.tx(bytes(msg))  # when gone .cutoff comes after what still arrives
        self.refresh()

    def refresh(self):
        """Restart idle time"""
        self.later(self.Idle, self.cutoff, self.wire)

    def cutoff(self, wire):
        """Message that the remote closed the connection or is idle"""
        self.stop()


def runController(hbys, expire=0.0):
    """Wait while actors do their work. Returns on keyboard interrupt or after
    expire seconds. Raises the exception of an actor that failed.

    Parameters:
        hbys (Habery|list): whose actors to watch
        expire (float): seconds. 0.0 means run until interrupted"""
    hbys = hbys if isinstance(hbys, (list, tuple)) else [hbys]
    expire = abs(float(expire))
    ends = time.monotonic() + expire
    scribes = [scribe for hby in hbys if (scribe := hby.db.scribe) is not None]
    try:
        while not expire or time.monotonic() < ends:
            for scribe in scribes:
                if scribe.faulted.wait(Poll / len(scribes)):
                    raise scribe.fault
            if not scribes:
                time.sleep(Poll)
    except KeyboardInterrupt:
        pass
