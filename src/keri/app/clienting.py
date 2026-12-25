# -*- encoding: utf-8 -*-
"""
KERI
keri.app.clienting module

Actors for outgoing HTTP and TCP connections
"""
import http.client
import json
import random
import select
import socket
import ssl
from collections import namedtuple
from urllib.parse import urljoin, urlsplit

from ..acting import Actor
from ..help import Hict, ogler

logger = ogler.getLogger()


class Response(namedtuple("Response", "version status reason headers body")):
    """Response to an HTTP request"""
    __slots__ = ()

    @property
    def data(self):
        """Decoded body when it is JSON, else None"""
        if "application/json" not in (self.headers.get("content-type") or "").lower():
            return None
        try:
            return json.loads(self.body)
        except ValueError:
            return None


Retry = 0.25  # seconds between attempts to connect
Tries = 3  # attempts at a request that a new connection drops
Redirects = 5  # maximum redirects followed for one request


def formData(fields):
    """Encode form fields as multipart/form-data

    Parameters:
        fields (dict): text of each field by name

    Returns:
        tuple: (contentType, body) of str for the Content-Type header and bytes"""
    boundary = f"____________{random.randint(123456789, 0xffffffffffff):012x}"
    parts = [f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n'
             f"Content-Type: text/plain; charset=utf-8\r\n\r\n{text}"
             for name, text in fields.items()]
    parts.append(f"\r\n--{boundary}--")
    return f"multipart/form-data; boundary={boundary}", "".join(parts).encode("utf-8")


def makeConnection(scheme, hostname, port, timeout=None):
    """Returns unopened http.client connection"""
    if scheme == "https":
        return http.client.HTTPSConnection(hostname, port, timeout=timeout,
                                           context=ssl.create_default_context())
    return http.client.HTTPConnection(hostname, port, timeout=timeout)


def shutdown(sock):
    """Shut down sock so that any thread blocked on it returns"""
    if sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # already closed or never connected


def cleanHeaders(headers):
    """Returns list of (name, value) with value types that http.client accepts"""
    items = headers.items() if headers is not None else []
    return [(name, bytes(value) if isinstance(value, bytearray) else value)
            for name, value in items]


class HttpClient(Actor):
    """Makes HTTP requests to one host, one at a time in order of arrival.

    A call of .proxy().request(...) returns a future for the Response. While the
    host does not accept connections the client keeps trying, so a program may be
    started before the witness it talks to. Halting the client ends the wait.

    Attributes:
        scheme (str): "http" or "https"
        hostname (str): host name or address
        port (int): port number
        path (str): default path"""
    Vital = False

    def __init__(self, scheme="http", hostname="127.0.0.1", port=None, path="/"):
        """Raises socket.gaierror when hostname can not be resolved."""
        super().__init__()
        self.scheme = "https" if (scheme or "").lower() == "https" else "http"
        self.hostname = hostname
        self.port = port if port is not None else (443 if self.scheme == "https" else 80)
        self.path = path or "/"
        self._conn = None
        socket.getaddrinfo(self.hostname, self.port, type=socket.SOCK_STREAM)
        self.onHalt(lambda: shutdown(self._conn.sock if self._conn else None))

    def closed(self):
        self._drop()

    def _drop(self):
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def _connect(self):
        """Connect if not connected. Returns True if connection was in use"""
        if self._conn is not None and self._conn.sock is not None:
            return True
        while True:
            self._drop()
            self._conn = makeConnection(self.scheme, self.hostname, self.port)
            try:
                self._conn.connect()
                return False
            except ssl.SSLCertVerificationError:
                raise
            except OSError as ex:
                logger.debug("Unable to connect to %s:%s: %s", self.hostname,
                             self.port, ex)
                self.pause(Retry)

    def request(self, method, path=None, headers=None, body=None):
        """Make request and return Response.

        Parameters:
            method (str): HTTP method
            path (str|None): path with query. None means use .path
            headers (Mapping|None): request headers. May have repeated names
            body (bytes|str|None): request body"""
        path = path if path is not None else self.path
        if hasattr(body, "encode"):
            body = body.encode("utf-8")
        headers = cleanHeaders(headers)
        rep = self._exchange(method, path, headers, body)
        for _ in range(Redirects):
            if rep.status not in (301, 302, 303, 307, 308) or "location" not in rep.headers:
                break
            here = f"{self.scheme}://{self.hostname}:{self.port}{path}"
            splits = urlsplit(urljoin(here, rep.headers["location"]))
            if self.scheme == "https" and splits.scheme != "https":
                raise ValueError(f"Attempt to redirect to non secure {splits.geturl()}")
            where = (splits.scheme, splits.hostname,
                     splits.port or (443 if splits.scheme == "https" else 80))
            if where != (self.scheme, self.hostname, self.port):
                self._drop()
                self.scheme, self.hostname, self.port = where
            path = splits.path + (f"?{splits.query}" if splits.query else "")
            rep = self._exchange(method, path, headers, body)
        return rep

    def _exchange(self, method, path, headers, body):
        tries = 0
        while True:
            used = self._connect()
            try:
                send(self._conn, method, path, headers, body)
                rep = self._conn.getresponse()
                return Response(version=rep.version, status=rep.status,
                                reason=rep.reason, headers=Hict(rep.getheaders()),
                                body=bytearray(rep.read()))
            except (http.client.HTTPException, OSError) as ex:
                self._drop()
                self.pause(0 if used else Retry)  # raises Halted if halt broke it off
                tries += not used
                if tries >= Tries:
                    logger.error("Error on %s %s from %s:%s: %s", method, path,
                                 self.hostname, self.port, ex)
                    raise
                # remote closed the idle connection, so try again on a new one


def send(conn, method, path, headers, body):
    """Send request on http.client connection conn, keeping repeated headers"""
    names = {name.lower() for name, _ in headers}
    conn.putrequest(method, path, skip_host="host" in names,
                    skip_accept_encoding="accept-encoding" in names)
    if "content-length" not in names and (body or method in ("POST", "PUT", "PATCH")):
        conn.putheader("Content-Length", str(len(body or b"")))
    for name, value in headers:
        conn.putheader(name, value)
    conn.endheaders(body or None)


class EventSource:
    """Server sent events (SSE) response to one HTTP request

    Iterate to get each event as a dict with those of the keys "id", "name",
    "data" and "retry" that the event has. Ends when the remote closes, after
    timeout seconds without data, or when .close is called from any thread."""

    def __init__(self, scheme, hostname, port, method, path, headers=None,
                 body=None, timeout=30.0):
        self._conn = makeConnection(scheme, hostname, port, timeout=timeout)
        self._args = (method, path, cleanHeaders(headers), body)

    def close(self):
        """Break off any blocking read"""
        shutdown(self._conn.sock or self._sock)

    _sock = None

    def __iter__(self):
        try:
            self._conn.connect()
            self._sock = self._conn.sock
            send(self._conn, *self._args)
            rep = self._conn.getresponse()
            if rep.status != 200:
                logger.error("Event source status %s %s", rep.status, rep.reason)
                return
            event, data = {}, []
            while line := rep.readline():
                line = line.rstrip(b"\r\n").decode("utf-8")
                if not line:  # blank line ends event
                    if data:
                        event["data"] = "\n".join(data)
                    if event:
                        yield event
                    event, data = {}, []
                    continue
                name, _, value = line.partition(":")
                value = value.removeprefix(" ")
                match name:
                    case "data":
                        data.append(value)
                    case "id":
                        event["id"] = value
                    case "event":
                        event["name"] = value
                    case "retry" if value.isdigit():
                        event["retry"] = int(value)
        except (http.client.HTTPException, OSError) as ex:
            logger.debug("Event source ended: %s", ex)
        finally:
            self._conn.close()


class Wire:
    """Connected TCP socket. One thread may read while another sends."""

    def __init__(self, sock, addr):
        self.sock = sock
        self.addr = addr

    def tx(self, data):
        """Send all of data. Returns False when the connection is gone"""
        try:
            self.sock.sendall(data)
            return True
        except OSError as ex:
            logger.debug("Unable to send to %s: %s", self.addr, ex)
            return False

    def rx(self, size=65536):
        """Wait for data and return all that has arrived. Empty means closed"""
        data = bytearray()
        try:
            data.extend(self.sock.recv(size))
            while data and select.select([self.sock], [], [], 0)[0]:
                if not (more := self.sock.recv(size)):
                    break  # reports closed on next call
                data.extend(more)
        except (OSError, ValueError):
            pass  # what was read before is still good
        return bytes(data)

    def close(self):
        shutdown(self.sock)
        self.sock.close()


class Receiver(Actor):
    """Reads a wire and sends what arrives to another actor

    Parameters:
        wire (Wire): to read
        received (CallableProxy): called with each batch of bytes
        cutoff (CallableProxy|None): called with the wire when remote closes"""
    Vital = False

    def __init__(self, wire, received, cutoff=None):
        super().__init__()
        self.wire = wire
        self._received = received
        self._cutoff = cutoff
        self.onHalt(lambda: shutdown(wire.sock))

    def opened(self):
        self.me.read.defer()

    def read(self):
        """Read one batch and then ask self for the next"""
        if data := self.wire.rx():
            self._received.defer(data)
            self.me.read.defer()
        elif self._cutoff is not None and not self.halted.is_set():
            self._cutoff.defer(self.wire)


class TcpClient(Actor):
    """Keeps one outgoing TCP connection. Connects at the first need, trying
    until the remote accepts.

    Call .proxy().subscribe(received) to have what arrives sent on, and
    .proxy().send(data) to send, which returns a future that is True once sent."""
    Vital = False

    def __init__(self, host="127.0.0.1", port=5621):
        super().__init__()
        self.host = host
        self.port = port
        self.wire = None
        self._received = None

    def closed(self):
        if self.wire is not None:
            self.wire.close()

    def subscribe(self, received):
        """Send bytes that arrive to received, a CallableProxy"""
        fresh = self._received is None
        self._received = received
        if fresh and self.wire is not None:  # connected by an earlier .send
            self._listen()
        self.connect()

    def _listen(self):
        self.spawn(Receiver, self.wire, self._received, self.me.cutoff)

    def connect(self):
        """Returns True once connected"""
        while self.wire is None:
            try:
                sock = socket.create_connection((self.host, self.port), timeout=5.0)
            except OSError:
                self.pause(Retry)
                continue
            sock.settimeout(None)
            self.wire = Wire(sock, (self.host, self.port))
            if self._received is not None:
                self._listen()
        return True

    def cutoff(self, wire):
        """Remote closed. Connect again at next need"""
        if wire is self.wire:
            wire.close()
            self.wire = None

    def send(self, data):
        """Returns True once data is sent"""
        data = bytes(data)
        while True:
            self.connect()
            if self.wire.tx(data):
                return True
            self.cutoff(self.wire)
