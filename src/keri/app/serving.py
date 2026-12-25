# -*- encoding: utf-8 -*-
"""
KERI
keri.app.serving module

Actors that serve incoming HTTP and TCP connections
"""
import io
import select
import socket
import ssl
import threading
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer

import pykka

from ..acting import Actor, Halted, Poll
from ..help import ogler
from .clienting import Wire, shutdown

logger = ogler.getLogger()


class _Handler(WSGIRequestHandler):
    """Serves the requests of one connection with a WSGI app. HTTP/1.1 with
    persistent connections and chunked responses, neither of which wsgiref has."""
    protocol_version = "HTTP/1.1"
    server_version = "KERI"

    def handle(self):  # wsgiref serves only one request per connection
        self.close_connection = True
        try:
            self.handle_one_request()
            while not self.close_connection:
                self.handle_one_request()
        except (OSError, Halted) as ex:
            logger.debug("Connection from %s ended: %s", self.client_address, ex)

    def log_message(self, format, *args):
        logger.debug("%s " + format, self.address_string(), *args)

    def _readBody(self):
        if self.headers.get("transfer-encoding", "").lower() == "chunked":
            body = bytearray()
            while size := int(self.rfile.readline(1024).partition(b";")[0], 16):
                body.extend(self.rfile.read(size))
                self.rfile.readline(8)
            while self.rfile.readline(65537) not in (b"\r\n", b"\n", b""):
                pass
            return bytes(body)
        return self.rfile.read(int(self.headers.get("content-length") or 0))

    def _serve(self):
        persist = not self.close_connection  # as asked for by the client
        body = self._readBody()
        environ = self.get_environ()
        environ.update({"wsgi.input": io.BytesIO(body),
                        "wsgi.errors": io.StringIO(),
                        "wsgi.version": (1, 0),
                        "wsgi.url_scheme": self.server.scheme,
                        "wsgi.multithread": True,
                        "wsgi.multiprocess": False,
                        "wsgi.run_once": False,
                        "CONTENT_LENGTH": str(len(body))})
        environ.pop("HTTP_TRANSFER_ENCODING", None)
        status, headers, chunks = self.server.call(environ)

        code, _, reason = status.partition(" ")
        code = int(code)
        names = {name.lower() for name, _ in headers}
        self.send_response(code, reason)
        for name, value in headers:
            self.send_header(name, value)
        bodied = not (self.command == "HEAD" or code < 200 or code in (204, 304))
        chunked = (bodied and "content-length" not in names
                   and self.request_version != "HTTP/1.0")
        if chunked:
            self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        self.wfile.flush()
        # .send_header closes on a "connection: close" response header. Leave
        # that to the client since hio clients keep using the connection
        self.close_connection = not persist or (
            bodied and not chunked and "content-length" not in names)
        try:
            for chunk in chunks:
                if not chunk:  # nothing for now, so see if anyone still listens
                    if self._gone():
                        self.close_connection = True
                        return
                elif bodied:
                    if chunked:
                        chunk = b"%x\r\n%b\r\n" % (len(chunk), bytes(chunk))
                    self.wfile.write(chunk)
                    self.wfile.flush()
            if chunked:
                self.wfile.write(b"0\r\n\r\n")
        finally:
            if hasattr(chunks, "close"):
                chunks.close()

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _serve

    def _gone(self):
        """True means server is stopping or client closed the connection"""
        if self.server.halted.is_set():
            return True
        if isinstance(self.connection, ssl.SSLSocket):
            return False  # can not peek, found out at next write
        if not select.select([self.connection], [], [], 0)[0]:
            return False
        return not self.connection.recv(1, socket.MSG_PEEK)


class _Server(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    block_on_close = False
    allow_reuse_address = True
    request_queue_size = 128

    def __init__(self, address, app, call, halted, context=None):
        self.call = call
        self.halted = halted
        self.scheme = "https" if context else "http"
        self._context = context
        self._conns = set()
        super().__init__(address, _Handler)
        self.set_app(app)

    def server_bind(self):  # as WSGIServer but without its reverse DNS lookup
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = self.server_address[:2]
        self.setup_environ()

    def process_request_thread(self, request, client_address):
        try:
            if self._context is not None:  # in this thread since it can block
                request = self._context.wrap_socket(request, server_side=True)
        except OSError as ex:
            logger.debug("TLS error with %s: %s", client_address, ex)
            self.shutdown_request(request)
            return
        self._conns.add(request)
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._conns.discard(request)

    def handle_error(self, request, client_address):
        logger.exception("Error serving %s", client_address)

    def disconnect(self):
        for conn in list(self._conns):
            shutdown(conn)


class HttpServer(Actor):
    """Hosts a WSGI app, normally a falcon.App.

    Each connection has its own thread. When there is a db each call of the app,
    i.e. each Falcon responder, runs as one step of the Scribe of db. So as with a
    single threaded server a responder sees no half made change, and responders
    may change the databases. A response .stream runs in the connection's thread,
    so it may wait for as long as it likes.

    The port is bound on creation, so OSError is raised by .start"""

    def __init__(self, app, host="", port=8080, keypath=None, certpath=None,
                 cafilepath=None, db=None):
        """
        Parameters:
            app (Callable): WSGI app
            host (str): address to listen on. Empty for all interfaces
            port (int): to listen on. 0 means any free port
            keypath (str): file path of TLS private key
            certpath (str): file path of TLS signed certificate
            cafilepath (str): file path of TLS CA certificate chain
            db (LMDBer|None): database the app uses"""
        super().__init__(db=db)
        self.app = app
        context = None
        if keypath is not None and certpath is not None:
            context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH,
                                                 cafile=cafilepath)
            context.load_cert_chain(certfile=certpath, keyfile=keypath)
        self._server = _Server((host or "", port), app, self._call, self.halted,
                               context=context)
        self.port = self._server.server_port

    def _call(self, environ):
        """Returns (status, headers, iterable) from app"""
        start = []

        def start_response(status, headers, exc_info=None):
            start[:] = [status, headers]

        chunks = self.step(self.app, environ, start_response)
        return (*start, chunks)

    def opened(self):
        threading.Thread(target=self._server.serve_forever, args=(Poll, ),
                         name=f"http-{self.port}", daemon=True).start()

    def closed(self):
        self._server.shutdown()
        self._server.disconnect()
        self._server.server_close()


def listen(host, port):
    """Returns TCP socket that listens. Raises OSError when port is taken"""
    return socket.create_server((host, port), backlog=128)


class TcpServer(Actor):
    """Accepts TCP connections and sends a Wire for each to another actor.

    The port is bound on creation, so OSError is raised by .start"""

    def __init__(self, connected, host="", port=5632, sock=None):
        """
        Parameters:
            connected (CallableProxy): called with each new Wire
            host (str): address to listen on. Empty for all interfaces
            port (int): to listen on. 0 means any free port
            sock (socket|None): already listening, for use in place of host and port"""
        super().__init__()
        self._connected = connected
        self._sock = sock if sock is not None else listen(host, port)
        self._sock.settimeout(Poll)
        self.port = self._sock.getsockname()[1]

    def opened(self):
        self.me.accept.defer()

    def closed(self):
        self._sock.close()

    def accept(self):
        """Accept at most one connection and then ask self for the next"""
        try:
            sock, addr = self._sock.accept()
        except TimeoutError:
            pass
        else:
            sock.settimeout(None)
            wire = Wire(sock, addr)
            try:
                self._connected.defer(wire)
            except pykka.ActorDeadError:  # no one left to serve it
                wire.close()
                self.stop()
                return
        self.me.accept.defer()
