# -*- encoding: utf-8 -*-
"""
tests.crewing module

Runs a crew of actors for one test, and always stops them.

Tests talk to actors only the way any Pykka caller does: through a proxy, whose
calls return futures. Crew.get waits for the reply, so a test waits for an
answer and never for a clock, and a lost reply fails instead of hanging. When what matters is state that no reply
carries (another party's database, say), Crew.wait polls it under a deadline.

    with crewing() as crew:
        receiptor = crew.start(Receiptor, hby=hby)
        crew.get(receiptor.receipt(pre=hab.pre))

Everything this file assumes about the interface of the actor version of keripy
is in the block marked GUESS. No test names those things directly.
"""
import socket
import time
from contextlib import contextmanager
from types import SimpleNamespace

import falcon
import pykka

Timeout = 10.0  # seconds before a missing reply or state fails the test
Poll = 0.005    # seconds between looks at state that no reply carries


# ---- GUESS: begin -----------------------------------------------------------
# From /mnt/project-files/keri-pykka/INTERFACE.md, draft 1. Where the draft is
# silent the line says so.
Shared = ("ScribeActor",)  # stopped by hby.close(), so may outlive a crew


def startWitness(**kwa):
    """Start a witness. Returns (list of actor refs, its Reger)."""
    from keri.app import setupWitness
    refs = setupWitness(**kwa)
    reger = next(ref.proxy().reger.get() for ref in refs  # silent: who holds it
                 if hasattr(ref.actor_class, "reger") or ref.actor_class.__name__ == "Witness")
    return refs, reger


def startHttp(app, port, **tls):
    """Start an actor serving a Falcon app over HTTP, or HTTPS given tls paths."""
    from keri.app import createHttpServer
    return createHttpServer("127.0.0.1", port, app, **tls)


def startListener(hab, port):
    """Start the Directant that answers TCP connections for hab."""
    from keri.app import Directant
    return Directant.start(hab=hab, port=port)


def startDemo(**kwa):
    """Start a demo controller and return its Habery."""
    from keri.demo import setupDemoController
    return setupDemoController(**kwa)


def startWebDemo(**kwa):
    """Start the ReST demo server and return its Habery."""
    from keri.end.ending import setup
    return setup(**kwa)


def runUntil(hby, expire):
    """Block for expire seconds, or until an actor of hby fails."""
    from keri.app.directing import runController
    runController(hby, expire=expire)


def startDirect(hab, director, remotePort, localPort, indirect=False, **kwa):
    """Start one direct mode party. Returns (refs, namespace of proxies)."""
    from keri.app import Reactor
    from keri.app.clienting import TcpClient
    refs = []
    node = SimpleNamespace()
    if localPort is not None:
        refs.append(startListener(hab, localPort))
        node.directant = refs[-1].proxy()
    refs.append(TcpClient.start(host="127.0.0.1", port=remotePort))
    node.client = refs[-1].proxy()
    refs.append(Reactor.start(hab=hab, client=node.client, direct=not indirect))
    node.reactor = refs[-1].proxy()
    refs.append(director.start(hab=hab, client=node.client, **kwa))
    node.director = refs[-1].proxy()
    return refs, node


def runCommand(args):
    """Run one parsed kli command to its end."""
    assert args.handler is not None
    assert args.handler(args) is None
# ---- GUESS: end -------------------------------------------------------------


class Crew:
    """The actors one test has started."""

    def __init__(self, timeout=Timeout):
        self.timeout = timeout
        self.refs = []
        self.hbys = []  # demos own their Habery, closing it stops their actors

    def start(self, klas, *pa, **kwa):
        """Start an actor and return its proxy."""
        ref = klas.start(*pa, **kwa)
        self.refs.append(ref)
        return ref.proxy()

    def witness(self, **kwa):
        """Start a witness and return namespace(hab, reger)."""
        refs, reger = startWitness(**kwa)
        self.refs.extend(refs)
        return SimpleNamespace(hab=kwa["hby"].habByName(kwa["alias"]), reger=reger)

    def direct(self, hab, director, remotePort, localPort=None, **kwa):
        """Start a direct mode party: client, reactor, director, and with a
        localPort also a directant."""
        refs, node = startDirect(hab, director, remotePort, localPort, **kwa)
        self.refs.extend(refs)
        return node

    def http(self, app, port, **tls):
        """Serve a Falcon app over real HTTP, or HTTPS given tls paths."""
        ref = startHttp(app, port, **tls)
        self.refs.append(ref)
        return ref.proxy()

    def listen(self, hab, port):
        """Answer direct mode TCP connections for hab."""
        ref = startListener(hab, port)
        self.refs.append(ref)
        return ref.proxy()

    def demo(self, **kwa):
        """Start a demo controller and return its Habery."""
        hby = startDemo(**kwa)
        self.hbys.append(hby)
        return hby

    def runDemo(self, expire, **kwa):
        """Run a demo controller to its time limit and return its Habery."""
        hby = self.demo(**kwa)
        runUntil(hby, expire)
        return hby

    def web(self, **kwa):
        """Start the ReST demo server."""
        self.hbys.append(startWebDemo(**kwa))

    def running(self, suffix):
        """How many live actors have a class name ending in suffix. Finds actors
        that other actors started, to show they are cleaned up."""
        return sum(ref.actor_class.__name__.endswith(suffix)
                   for ref in pykka.ActorRegistry.get_all())

    def get(self, future, timeout=None):
        """Return the reply, or raise what the actor raised, or time out."""
        return future.get(timeout=self.timeout if timeout is None else timeout)

    def pending(self, future, moment=0.05):
        """True when a reply has still not come after a moment."""
        try:
            future.get(timeout=moment)
        except pykka.Timeout:
            return True
        return False

    def alive(self, proxy):
        return proxy.actor_ref.is_alive()

    def stop(self, proxy):
        """Stop one actor and wait until it has cleaned up."""
        proxy.actor_ref.stop(block=True, timeout=self.timeout)

    def wait(self, cond, timeout=None, what="condition"):
        """Return the first truthy cond(). Fail the test at the deadline."""
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            if (got := cond()):
                return got
            if time.monotonic() >= deadline:
                raise AssertionError(f"{what} not reached in time")
            time.sleep(Poll)

    def close(self):
        """Stop all, last started first. Raise if any actor will not stop."""
        errors = []
        while self.refs:
            try:
                self.refs.pop().stop(block=True, timeout=self.timeout)
            except Exception as ex:  # keep stopping the others
                errors.append(ex)
        while self.hbys:
            try:
                hby = self.hbys.pop()
                hby.close(clear=hby.temp)
            except Exception as ex:
                errors.append(ex)
        strays = [ref for ref in pykka.ActorRegistry.get_all()  # children nobody stopped
                  if ref.actor_class.__name__ not in Shared]
        for ref in strays:
            ref.stop(block=False)
        if errors:
            raise ExceptionGroup("actors failed to stop", errors)
        assert not strays, f"actors left running: {strays}"


def stubActor(name, **methods):
    """A class to monkeypatch over an actor class. Each method is called with the
    arguments the code under test gave, and init with those of the constructor."""
    init = methods.pop("init", None)

    class Stub(pykka.ThreadingActor):
        stub = True  # so that sweepActors stops it

        def __init__(self, *pa, **kwa):
            super().__init__()
            if init is not None:
                init(*pa, **kwa)

    for key, method in methods.items():
        setattr(Stub, key, lambda self, *pa, _method=method, **kwa: _method(*pa, **kwa))
    Stub.__name__ = Stub.__qualname__ = name
    return Stub


class StandIn:
    """Takes the place of an actor that the code under test holds, as an object
    or as a proxy. Keeps calls as (method name, arguments by position and name)."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def method(*pa, **kwa):
            self.calls.append((name, (pa, kwa)))

        method.defer = method
        return method


def sweepActors():
    """Stop every actor still alive and return those that should not have been:
    all but the shared ones and stubs, which code under test starts but which a
    faked Habery does not stop."""
    refs = [ref for ref in pykka.ActorRegistry.get_all()
            if ref.actor_class.__name__ not in Shared]
    for ref in refs:
        ref.stop(block=True, timeout=Timeout)
    return [ref for ref in refs if not getattr(ref.actor_class, "stub", False)]


def refused(port):
    """True when nothing listens on a local TCP port."""
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", port)) != 0


class Recorder:
    """Falcon app standing in for a witness: keeps every request it is sent.

    reply maps a path to the body returned with 200. Other paths return 204.
    """

    def __init__(self, reply=None):
        self.reply = reply if reply is not None else {}
        self.requests = []
        self.app = falcon.App()
        self.app.add_sink(self.sink)

    def sink(self, req, rep, **kwa):
        body = req.bounded_stream.read()
        self.requests.append(SimpleNamespace(method=req.method, path=req.path,
                                             headers={k.upper(): v for k, v in req.headers.items()},
                                             body=body))
        if req.path in self.reply:
            rep.status = falcon.HTTP_200
            rep.content_type = "application/cesr"
            rep.data = bytes(self.reply[req.path])
        else:
            rep.status = falcon.HTTP_204

    def streams(self, path="/"):
        """CESR streams received on path: body plus attachment header."""
        return [bytearray(r.body) + r.headers.get("CESR-ATTACHMENT", "").encode()
                for r in self.requests if r.path == path]


@contextmanager
def crewing(timeout=Timeout):
    """Context manager giving a Crew that is always stopped."""
    crew = Crew(timeout=timeout)
    try:
        yield crew
    finally:
        crew.close()
