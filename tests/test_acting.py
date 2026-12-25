# -*- encoding: utf-8 -*-
"""
tests.test_acting module

What the rest of keri relies on its actors for: one writer, waits that end, and
actors that stop. New with the actors, so without counterpart upstream.
"""
import http.client
import socket
import threading

import falcon
import pykka
import pytest

from keri.acting import Actor, Halted, ScribeActor, Sweeper, owned
from keri.app import HttpServer, Signaler, openHby
from keri.app.clienting import TcpClient
from keri.app.directing import Reactor
from keri.core import Kramer, Pruner
from keri.help import helping

from tests.crewing import crewing


class Worker(Actor):
    """Does as told"""

    def boom(self):
        raise ValueError("boom")

    def stuck(self):
        """Wait for a reply that never comes"""
        self.wait(pykka.ThreadingFuture())

    def hire(self):
        """Start a child"""
        return self.spawn(Worker)


class Remote(Worker):
    """Serves a remote, so its failure must not end the waits of others"""
    Vital = False


class Ledger:
    """Has a method that changes the databases"""

    def __init__(self, scribe):
        self.scribe = scribe
        self.entered = threading.Event()
        self.leave = threading.Event()
        self.threads = []

    @owned
    def slow(self):
        self.threads.append(threading.current_thread())
        self.entered.set()
        assert self.leave.wait(5)

    @owned
    def quick(self):
        self.threads.append(threading.current_thread())
        return self.leave.is_set()


def inThread(func):
    """Run func in a thread of its own and return a future for its result"""
    future = pykka.ThreadingFuture()

    def run():
        try:
            future.set(func())
        except Exception:
            future.set_exception()

    threading.Thread(target=run, daemon=True).start()
    return future


def test_changes_run_one_at_a_time_in_one_thread():
    with openHby(name="one", temp=True) as hby, crewing() as crew:
        crew.start(Worker, db=hby.db)
        ledger = Ledger(hby.db.scribe)
        slow = inThread(ledger.slow)
        assert ledger.entered.wait(5)
        quick = inThread(ledger.quick)
        assert crew.pending(quick)  # not while another change is under way
        ledger.leave.set()
        assert crew.get(quick) is True
        crew.get(slow)
        assert len(set(ledger.threads)) == 1
        assert ledger.threads[0] is not threading.current_thread()


def test_changes_run_in_the_caller_without_actors():
    with openHby(name="none", temp=True) as hby:
        ledger = Ledger(hby.db.scribe)
        ledger.quick()
        assert ledger.threads == [threading.current_thread()]


def test_a_change_wakes_those_who_wait_for_it(monkeypatch):
    # without the periodic look, so that only the change itself can wake them
    monkeypatch.setattr(ScribeActor, "_rearm", lambda self: None)
    with openHby(name="wake", temp=True) as hby, crewing() as crew:
        crew.start(Worker, db=hby.db)
        waiting = inThread(lambda: hby.until(lambda: hby.habByName("late")))
        assert crew.pending(waiting)
        hab = hby.makeHab(name="late")
        assert crew.get(waiting) is hab


def test_wait_times_out():
    with openHby(name="never", temp=True) as hby:
        with pytest.raises(pykka.Timeout):
            hby.until(lambda: False, timeout=0.05)


def test_failure_of_an_actor_ends_the_wait():
    with openHby(name="fail", temp=True) as hby, crewing() as crew:
        worker = crew.start(Worker, db=hby.db)
        waiting = inThread(lambda: hby.until(lambda: False))
        assert crew.pending(waiting)
        worker.boom.defer()
        with pytest.raises(ValueError, match="boom"):
            crew.get(waiting)


def test_failure_towards_a_remote_does_not_end_the_wait():
    with openHby(name="remote", temp=True) as hby, crewing() as crew:
        remote = crew.start(Remote, db=hby.db)
        waiting = inThread(lambda: hby.until(lambda: hby.habByName("late")))
        remote.boom.defer()
        crew.wait(lambda: not crew.alive(remote), what="end of the failed actor")
        assert crew.pending(waiting)
        hab = hby.makeHab(name="late")
        assert crew.get(waiting) is hab


def test_halt_breaks_off_a_wait_and_stops_children():
    with crewing() as crew:
        parent = crew.start(Worker)
        child = crew.get(parent.hire())
        grandchild = crew.get(child.hire())
        stuck = parent.stuck()
        assert crew.pending(stuck)
        crew.stop(parent)
        with pytest.raises(Halted):
            crew.get(stuck)
        for actor in (parent, child, grandchild):
            assert not crew.alive(actor)


def test_closing_a_habery_stops_its_actors_only():
    with openHby(name="other", temp=True) as other, crewing() as crew:
        theirs = crew.start(Worker, db=other.db)
        with openHby(name="mine", temp=True) as hby:
            mine = crew.start(Worker, db=hby.db)
            waiting = inThread(lambda: hby.until(lambda: False))
            assert crew.pending(waiting)
        assert not crew.alive(mine)
        with pytest.raises(Halted):
            crew.get(waiting)
        assert crew.alive(theirs)
        assert other.makeHab(name="still").pre in other.kevers  # can still write


def test_actor_that_starts_while_its_databases_close_stops():
    with openHby(name="late", temp=True) as hby, crewing() as crew:
        early = crew.start(Worker, db=hby.db)
        hby.db.scribe.close()
        late = crew.start(Worker, db=hby.db)
        crew.wait(lambda: not crew.alive(early) and not crew.alive(late))


def test_actors_that_start_at_the_same_time_all_stop():
    with openHby(name="crowd", temp=True) as hby:
        refs = [inThread(lambda: Worker.start(db=hby.db)) for _ in range(50)]
        refs = [ref.get(timeout=5) for ref in refs]
        [ref.proxy().halted.get(timeout=5) for ref in refs]  # each has started
    assert not any(ref.is_alive() for ref in refs)


def test_falcon_responders_run_as_changes():
    """Requests come in on many threads, but a responder may write"""
    with openHby(name="web", temp=True) as hby, crewing() as crew:
        seen = []

        class End:
            def on_get(self, req, rep):
                seen.append(hby.db.scribe.current)

        app = falcon.App()
        app.add_route("/", End())
        server = crew.start(HttpServer, app, host="127.0.0.1", port=0, db=hby.db)
        conn = http.client.HTTPConnection("127.0.0.1", crew.get(server.port), timeout=5)
        try:
            conn.request("GET", "/")
            assert conn.getresponse().status == 200
        finally:
            conn.close()
        assert seen == [True]


def test_periodic_work_repeats_by_itself(monkeypatch, unused_tcp_port):
    with openHby(name="sweep", temp=True) as hby, crewing() as crew:
        counts = dict(sweeper=0, messages=0, exchanges=0, reactor=0)

        def count(key):
            def counter(*pa, **kwa):
                counts[key] += 1
            return counter

        class Processor:
            processEscrows = count("sweeper")

        kramer = Kramer(db=hby.db, cf=hby.cf)
        monkeypatch.setattr(kramer, "_pruneMessages", count("messages"))
        monkeypatch.setattr(kramer, "_pruneExchanges", count("exchanges"))
        monkeypatch.setattr(Reactor, "processEscrows", count("reactor"))

        crew.start(Sweeper, Processor(), db=hby.db, period=0.02)
        crew.start(Pruner, kramer, tock=0.02)
        client = crew.start(TcpClient, host="127.0.0.1", port=unused_tcp_port)
        crew.start(Reactor, hab=hby.makeHab(name="hab"), client=client)
        for key in counts:
            crew.wait(lambda: counts[key] >= 3, what=f"third pass of {key}")

        signaler = crew.start(Signaler)
        old = helping.nowUTC() - 2 * Signaler.SignalTimeout
        crew.get(signaler.push(attrs=dict(a=1), topic="/m", dt=old))
        crew.wait(lambda: not crew.get(signaler.signals), what="expiry of an old signal")


def test_idle_connection_is_closed(unused_tcp_port):
    with openHby(name="idle", temp=True) as hby, crewing() as crew:
        crew.listen(hby.makeHab(name="hab"), unused_tcp_port)
        with socket.create_connection(("127.0.0.1", unused_tcp_port), timeout=5) as sock:
            crew.wait(lambda: crew.running("Reactant") == 1, what="connection")
            assert sock.recv(1) == b""  # times out unless the other side closes
        crew.wait(lambda: crew.running("Reactant") == 0, what="cleanup")
