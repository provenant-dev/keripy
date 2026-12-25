# -*- encoding: utf-8 -*-
"""
KERI
keri.acting module

Actor support built on Pykka (https://pykka.readthedocs.io).

Every concurrent activity in keri is an Actor, i.e. a pykka.ThreadingActor with
its own thread and inbox. Actors do not share mutable state. They send each other
messages, mostly as method calls on a pykka proxy, and wait on futures when they
need the answer.

One actor, the ScribeActor, performs every write to the LMDB databases. LMDB
allows one write transaction at a time in any case. Giving all writes to one actor
also makes each multi-write step, such as accepting an event, indivisible with
respect to other actors, and makes the order of writes the order of messages in
one inbox. Each Habery reaches it by way of its own Scribe. A process with several
Haberies has one ScribeActor for all of them, since a step on the databases of one
may need those of another, and two ScribeActors could wait on each other forever.

The Scribe is made by the first actor that needs it. A program that starts no
actors, such as a script that only makes events with a Hab, has no Scribe and its
writes run directly in the calling thread.
"""
import functools
import heapq
import itertools
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import pykka

from .help import ogler

logger = ogler.getLogger()

Poll = 0.25  # seconds between checks for a halt while waiting on a future


class Halted(Exception):
    """Raised out of a wait in an actor that is told to halt."""


class _Quiet(logging.Filter):
    """Drops the pykka log record of an actor stopped by Halted since that is
    the normal way to stop an actor that is waiting."""
    def filter(self, record):
        return not (record.exc_info and record.exc_info[0] is not None
                    and issubclass(record.exc_info[0], Halted))


logging.getLogger("pykka").addFilter(_Quiet())


def wait(future, timeout=None, halted=None):
    """Returns result of future, or raises the exception it holds.

    Parameters:
        future (pykka.Future): to wait on
        timeout (float|None): seconds to wait before raising pykka.Timeout.
            None means wait without limit
        halted (threading.Event|None): when set raises Halted"""
    ends = None if timeout is None else time.monotonic() + timeout
    while True:
        if halted is not None and halted.is_set():
            raise Halted("halted while waiting")
        span = Poll if ends is None else min(Poll, ends - time.monotonic())
        try:
            return future.get(timeout=max(span, 0.0))
        except pykka.Timeout:
            if ends is not None and time.monotonic() >= ends:
                raise


class Clock:
    """Runs timed callbacks on one shared daemon thread. A callback must only
    send a message and return."""

    def __init__(self):
        self._heap = []
        self._count = itertools.count()
        self._cond = threading.Condition()
        self._thread = None

    def after(self, delay, func):
        """Calls func() after delay seconds. Returns cancel function"""
        entry = [time.monotonic() + delay, next(self._count), func]
        with self._cond:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True,
                                                name="keri-clock")
                self._thread.start()
            heapq.heappush(self._heap, entry)
            self._cond.notify()

        def cancel():
            entry[2] = None
        return cancel

    def _run(self):
        while True:
            with self._cond:
                while not self._heap:
                    self._cond.wait()
                span = self._heap[0][0] - time.monotonic()
                if span > 0:
                    self._cond.wait(span)
                    continue
                func = heapq.heappop(self._heap)[2]
            if func is not None:
                try:
                    func()
                except pykka.ActorDeadError:
                    pass
                except Exception:
                    logger.exception("Error in timed callback")


clock = Clock()


# messages handled by the Scribe
@dataclass
class Step:
    """Run func(*args, **kwa) as one indivisible step"""
    func: Callable
    args: tuple = ()
    kwa: dict = field(default_factory=dict)


@dataclass
class Watch:
    """Resolve future with value of test() once that value is truthy"""
    scribe: Any
    test: Callable
    future: Any


@dataclass
class Fault:
    """An actor failed. Fail everything that waits on a Watch of scribe"""
    scribe: Any


@dataclass
class Leave:
    """The databases of scribe are about to close. End its watches"""
    scribe: Any


class Tick:
    """Recheck watches since some depend on time or on other processes"""


class ScribeActor(pykka.ThreadingActor):
    """Performs database steps one at a time in order of arrival. See Scribe"""
    use_daemon_thread = True

    def __init__(self, period=Poll):
        super().__init__()
        self._period = period
        self._watches = []

    def on_start(self):
        _step.current = True
        self._rearm()

    def _rearm(self):
        ref = self.actor_ref
        clock.after(self._period, lambda: ref.tell(Tick()))

    def on_receive(self, message):
        match message:
            case Step(func, args, kwa):
                try:
                    return func(*args, **kwa)
                finally:
                    self._settle()
            case Watch():
                self._watches.append(message)
                self._settle()
            case Fault():
                self._settle()
            case Leave(scribe):
                self._leave(scribe)
            case Tick():
                self._settle()
                self._rearm()

    def _settle(self):
        """Resolve every watch whose test now holds"""
        watches, self._watches = self._watches, []
        for watch in watches:
            try:
                if watch.scribe.fault is not None:
                    raise watch.scribe.fault
                if value := watch.test():
                    watch.future.set(value)
                else:
                    self._watches.append(watch)
            except Exception:
                watch.future.set_exception()

    def _leave(self, scribe):
        for watch in self._watches:
            if watch.scribe is scribe:
                watch.future.set_exception(_closed())
        self._watches = [watch for watch in self._watches if watch.scribe is not scribe]

    def on_stop(self):
        for watch in self._watches:
            watch.future.set_exception(_closed())
        self._watches = []


def _closed():
    return Halted, Halted("databases closed"), None


_step = threading.local()  # .current is True in the thread of the ScribeActor


class Scribe:
    """Handle of one Habery to the actor that writes to its LMDB databases.

    Also keeps the roll of actors that work with those databases so that all of
    them are stopped before the databases close."""

    _lock = threading.Lock()
    _shared = None  # ActorRef of the ScribeActor of this process
    _users = 0  # number of open Scribes

    def __init__(self):
        with Scribe._lock:
            if Scribe._shared is None:
                Scribe._shared = ScribeActor.start()
            Scribe._users += 1
            self._ref = Scribe._shared
        self._roll = []
        self._rolling = threading.Lock()
        self._open = True
        self.closing = False  # True once close has begun
        self.fault = None  # exception that ended an actor
        self.faulted = threading.Event()

    @property
    def current(self):
        """True means called from within a step"""
        return getattr(_step, "current", False)

    def perform(self, func, *args, **kwa):
        """Returns func(*args, **kwa) run as one step. Waits for the result.
        Runs func directly when already within a step."""
        if self.current:
            return func(*args, **kwa)
        return self.submit(func, *args, **kwa).get()

    def submit(self, func, *args, **kwa):
        """Returns future for func(*args, **kwa) run as one step"""
        if self._open:
            try:
                return self._ref.ask(Step(func, args, kwa), block=False)
            except pykka.ActorDeadError as ex:
                raise Halted("databases closed") from ex
        raise Halted("databases closed")

    def when(self, test):
        """Returns future resolved with value of test() as soon as that value is
        truthy. Test is evaluated within a step after each change, so it sees no
        half made change and nothing has to poll.

        Parameters:
            test (Callable): without parameters. Must be quick and not write"""
        future = pykka.ThreadingFuture()
        try:
            if not self._open:
                raise pykka.ActorDeadError
            self._ref.tell(Watch(self, test, future))
        except pykka.ActorDeadError:
            future.set_exception(_closed())
        return future

    def enlist(self, ref):
        """Add actor ref to those to stop before the databases close. Stops it at
        once when they are closing already. Called from the threads of the actors"""
        with self._rolling:
            if not self.closing:
                self._roll = [r for r in self._roll if r.is_alive()]
                self._roll.append(ref)
                return
        ref.stop(block=False)

    def fail(self, ex):
        """Record that an actor ended on exception ex. All waits on .when fail
        with it so that a program does not wait for work no one will do."""
        if self.fault is None:
            self.fault = ex
        self.faulted.set()
        self._tell(Fault(self))

    def _tell(self, message):
        try:
            self._ref.tell(message)
        except pykka.ActorDeadError:
            pass

    def close(self):
        """Stop all enlisted actors, and the ScribeActor when no other Scribe
        needs it. Returns once the last step ended"""
        with self._rolling:
            self.closing = True
            roll, self._roll = self._roll, []
        halt(*reversed(roll))
        with Scribe._lock:
            if not self._open:
                return
            self._open = False
            Scribe._users -= 1
            if last := Scribe._users == 0:
                Scribe._shared = None

        try:
            if last:
                self._ref.stop(block=not self.current, timeout=5.0)
            elif self.current:
                self._tell(Leave(self))
            else:
                self._ref.ask(Leave(self), timeout=5.0)
        except pykka.ActorDeadError:
            pass
        except pykka.Timeout:
            logger.error("Database step still running at close")


def owned(method):
    """Decorator for a method that changes the databases. Runs the method as one
    step of the Scribe given by attribute .scribe of its instance. When there is
    no Scribe calls the method directly."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwa):
        scribe = self.scribe
        if scribe is None or scribe.current:
            return method(self, *args, **kwa)
        return scribe.perform(method, self, *args, **kwa)
    return wrapper


def engage(db):
    """Returns Scribe of database db. Starts it when there is none yet.

    Parameters:
        db (LMDBer): such as hby.db"""
    with _engaging:
        if getattr(db, "scribe", None) is None:
            db.scribe = Scribe()
        return db.scribe


_engaging = threading.Lock()


class Ref(pykka.ActorRef):
    """ActorRef of an Actor. Stopping by way of it also breaks off whatever the
    actor is waiting for, so that the stop message gets its turn."""

    def __init__(self, actor):
        super().__init__(actor)
        self._whose = actor
        self._proxy = None

    def proxy(self):
        """Returns the one proxy of the actor, also when it has already stopped, in
        which case calls fail with pykka.ActorDeadError as for any stopped actor"""
        if self._proxy is None:
            self._proxy = super().proxy()
        return self._proxy

    def interrupt(self):
        """Break off waits. The actor must be about to be stopped"""
        actor = self._whose
        actor.halted.set()
        for interrupt in list(actor._interrupts):
            try:
                interrupt()
            except Exception as ex:
                logger.debug("Error interrupting %s: %s", self, ex)

    def stop(self, *, block=True, timeout=None):
        """See pykka.ActorRef.stop"""
        self.interrupt()
        return super().stop(block=block, timeout=timeout)

    def finish(self):
        """Have the actor stop once it has handled the messages sent so far.
        Returns at once"""
        super().stop(block=False)


def halt(*actors, block=True, timeout=5.0):
    """Stop actors, interrupting any that are waiting.

    Parameters:
        actors: each a proxy or ActorRef. None is ignored
        block (bool): True means return after they have stopped
        timeout (float): seconds to wait for each to stop"""
    refs = [getattr(a, "actor_ref", a) for a in actors if a is not None]
    futures = [ref.stop(block=False) for ref in refs]
    if block:
        me = threading.current_thread()
        for ref, future in zip(refs, futures):
            if getattr(me, "actor_urn", None) == ref.actor_urn:
                continue  # stopping itself
            try:
                future.get(timeout=timeout)
            except pykka.Timeout:
                logger.error("%s did not stop in time", ref)


class Actor(pykka.ThreadingActor):
    """Base class of keri actors.

    Start with the pykka class method .start(...) which returns an ActorRef, or
    from within another actor with .spawn. Call methods through .proxy() of the
    ref, where each call returns a future and method.defer(...) sends the call
    without a future.

    Attributes:
        scribe (Scribe|None): through which this actor changes databases
        halted (threading.Event): set when told to stop. Checked by all waits

    Class Attributes:
        Vital (bool): True means that when an exception ends this actor, anything
            waiting on the Scribe fails with that exception. False is for actors
            that serve a remote, whose failure must not affect others."""
    use_daemon_thread = True
    Vital = True

    def __init__(self, db=None):
        """
        Parameters:
            db (LMDBer|None): database this actor works with. Its Scribe is
                started if not yet running"""
        super().__init__()
        self._ref = Ref(self)
        self.scribe = engage(db) if db is not None else None
        self.halted = threading.Event()
        self._interrupts = []
        self._kids = []
        self._named = {}
        self._cancels = {}

    def _start_actor_loop(self):
        self.actor_ref.proxy()  # while alive for sure, since actor may stop at any time
        super()._start_actor_loop()

    def on_start(self):
        threading.current_thread().actor_urn = self.actor_urn
        if self.scribe is not None:
            self.scribe.enlist(self.actor_ref)
        try:
            self.opened()
        except Exception as ex:  # pykka stops actor without calling on_failure
            self.on_failure(type(ex), ex, ex.__traceback__)
            raise

    def on_stop(self):
        self.halted.set()
        for cancel in self._cancels.values():
            cancel()
        halt(*reversed(self._kids))
        self.closed()

    def on_failure(self, exception_type, exception_value, traceback):
        halting = isinstance(exception_value, Halted)
        self.on_stop()  # pykka does not call it on failure
        if self.Vital and self.scribe is not None and not halting:
            self.scribe.fail(exception_value)

    @property
    def actor_ref(self):
        """Ref of this actor"""
        return self._ref

    @property
    def me(self):
        """Proxy for sending messages to this actor itself"""
        return self.actor_ref.proxy()

    def opened(self):
        """Override to set up in this actor's thread before the first message"""

    def closed(self):
        """Override to clean up in this actor's thread after the last message"""

    def spawn(self, klas, *args, **kwa):
        """Returns proxy of new actor of class klas that stops when this does"""
        ref = klas.start(*args, **kwa)
        self._kids = [kid for kid in self._kids if kid.is_alive()]
        self._kids.append(ref)
        return ref.proxy()

    def child(self, klas, *args, **kwa):
        """Returns proxy of the one actor of class klas that this actor keeps as
        assistant. Starts it at the first call, which is when it is needed."""
        if klas not in self._named:
            self._named[klas] = self.spawn(klas, *args, **kwa)
        return self._named[klas]

    def dismiss(self, *proxies):
        """Stop spawned actors that are no longer needed"""
        halt(*proxies)

    def onHalt(self, interrupt):
        """Add function called from the halting thread to break off blocking I/O
        such as by shutting down a socket. Returns function that removes it."""
        self._interrupts.append(interrupt)
        return lambda: interrupt in self._interrupts and self._interrupts.remove(interrupt)

    def later(self, delay, method, *args, **kwa):
        """Send this actor a call of its bound method after delay seconds.
        Replaces any pending call of the same method."""
        ref, name = self.actor_ref, method.__name__
        if (cancel := self._cancels.pop(name, None)) is not None:
            cancel()
        call = pykka.messages.ProxyCall(attr_path=(name,), args=args, kwargs=kwa)
        self._cancels[name] = clock.after(delay, lambda: ref.tell(call))

    def pause(self, delay):
        """Wait for delay seconds. Raises Halted when this actor is halted"""
        if self.halted.wait(delay):
            raise Halted("halted while pausing")

    def wait(self, future, timeout=None):
        """Returns result of future. Raises Halted when this actor is halted, or when
        the actor asked is gone because the databases are being closed"""
        try:
            return wait(future, timeout=timeout, halted=self.halted)
        except pykka.ActorDeadError as ex:
            if self.scribe is not None and self.scribe.closing:
                raise Halted("actor halted before it answered") from ex
            raise

    def when(self, test, timeout=None):
        """Returns value of test() once truthy. See Scribe.when"""
        return self.wait(self.scribe.when(test), timeout=timeout)

    def step(self, func, *args, **kwa):
        """Returns func(*args, **kwa) run as one step of the Scribe"""
        if self.scribe is None:
            return func(*args, **kwa)
        return self.scribe.perform(func, *args, **kwa)


class Sweeper(Actor):
    """Periodically processes escrows. Each sweep of one processor is one step
    of the Scribe."""

    def __init__(self, *processors, db, period=0.5):
        """
        Parameters:
            processors: each with a .processEscrows() such as a Regery
            db (LMDBer): database whose Scribe performs the sweeps
            period (float): seconds between sweeps"""
        super().__init__(db=db)
        self._processors = processors
        self.period = period

    def opened(self):
        self.sweep()

    def sweep(self):
        """Process escrows once and arrange for the next sweep"""
        for processor in self._processors:
            self.step(processor.processEscrows)
        self.later(self.period, self.sweep)
