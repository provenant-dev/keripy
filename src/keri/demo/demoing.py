# -*- encoding: utf-8 -*-
"""
KERI
keri.demo.demoing module

Utilities for demos
"""
from .. import help
from ..acting import engage
from ..app import habbing, directing
from ..app.clienting import TcpClient
from ..kering import Kinds, Version

logger = help.ogler.getLogger()


def setupDemoController(secrecies, name="who", remotePort=5621, localPort=5620,
                        indirect=False, remotePre="", version=Version,
                        kind=Kinds.json):
    """
    Setup and start one controller

    Parameters:
        secrecies (list): of lists of qb64 secrets, one list for each establishment event
        name (str): selects what the controller sends, one of "bob", "sam" or "eve"
        remotePort (int): TCP port of the other controller
        localPort (int): TCP port to listen on
        indirect (bool): True means do not respond to cues
        remotePre (str): qb64 of the other controller. Not used
        version (Versionage): protocol version of messages created
        kind (str): serialization kind of messages created

    Returns:
        Habery: whose .close() stops the controller"""
    directors = dict(bob=BobDirector, sam=SamDirector, eve=EveDirector)
    if name not in directors:
        raise ValueError("Invalid director name={}.".format(name))

    hby = habbing.Habery(name=name, base="demo", temp=True, free=True,
                         version=version)

    # make hab with setup secrecies
    hab = hby.makeHab(name=name, secrecies=secrecies,
                      version=version, kind=kind)
    try:
        directing.Directant.start(hab=hab, port=localPort)
        client = TcpClient.start(host='127.0.0.1', port=remotePort)
        engage(hby.db).enlist(client)  # so that it stops at hby.close()
        client = client.proxy()
        directing.Reactor.start(hab=hab, client=client, direct=not indirect)
        director = directors[name].start(hab=hab, client=client, version=version, kind=kind)
        director.proxy().direct.defer()
    except Exception:
        hby.close(clear=True)
        raise

    logger.info("\nDirect Mode demo of %s:\nNamed %s on TCP port %s to port %s.\n\n",
                hab.pre, hab.name, localPort, remotePort)
    return hby


class DemoDirector(directing.Director):
    """Base class of the demo directors. Connects and then sends own inception"""

    Interval = 0.125  # seconds between messages

    def connect(self):
        """Wait until connected to remote"""
        logger.info("%s:\n waiting for connection to remote.\n\n", self.hab.pre)
        self.wait(self.client.connect())
        logger.info("%s:\n connected.\n\n", self.hab.pre)

    def rotate(self):
        """Returns message of new rotation event"""
        return self.hab.rotate(framed=True, version=self.version, kind=self.kind,
                               gvrsn=self.version)

    def interact(self):
        """Returns message of new interaction event"""
        return self.hab.interact(framed=True, version=self.version, kind=self.kind,
                                 gvrsn=self.version)

    def dispatch(self, msgs):
        """Send each of msgs, pausing after each

        Parameters:
            msgs (Iterable): of messages"""
        for msg in msgs:
            self.send(msg)
            self.pause(self.Interval)


class BobDirector(DemoDirector):
    """Sends some events in order and then more in reverse order"""

    def direct(self):
        """Returns True when all is sent"""
        self.connect()
        self.sendOwnInception()
        self.pause(self.Interval)
        self.dispatch(make() for make in (self.rotate, self.interact))

        msgs = [make() for make in (self.rotate, self.rotate, self.rotate, self.interact,
                                    self.rotate, self.rotate, self.interact,
                                    self.rotate, self.rotate, self.rotate, self.interact)]
        msgs.reverse()  # so that the remote has to escrow them
        self.dispatch(msgs)
        return True


class SamDirector(DemoDirector):
    """Sends events in order"""

    def direct(self):
        """Returns True when all is sent"""
        self.connect()
        self.sendOwnInception()
        self.pause(self.Interval)
        self.dispatch(make() for make in [self.interact] + [self.rotate] * 6
                                         + [self.interact] + [self.rotate] * 3)
        return True


class CamDirector(DemoDirector):
    """Queries the events of a remote

    Attributes:
        remotePre (str): qb64 of identifier to query"""

    def __init__(self, remotePre, hab, client, **kwa):
        super().__init__(hab, client, **kwa)
        self.remotePre = remotePre

    def direct(self):
        """Returns True when all is sent"""
        self.connect()
        self.dispatch([self.hab.query(self.remotePre, src=self.remotePre, route="logs",
                                      version=self.version, kind=self.kind,
                                      gvrsn=self.version)])
        return True


class EveDirector(DemoDirector):
    """Sends nothing on its own, only responds"""

    def direct(self):
        """Returns True when connected"""
        self.connect()
        return True
