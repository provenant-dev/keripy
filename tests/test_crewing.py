# -*- encoding: utf-8 -*-
"""
tests.test_crewing module

The helper that the actor tests rely on must itself fail loudly.
"""
import pykka
import pytest

from tests.crewing import Shared, crewing, stubActor, sweepActors


def running():
    """Actors alive, without the database writer that other tests may have left"""
    return [ref for ref in pykka.ActorRegistry.get_all()
            if ref.actor_class.__name__ not in Shared]


class Echo(pykka.ThreadingActor):
    stopped = 0

    def __init__(self):
        super().__init__()
        self.heard = []

    def say(self, word):
        self.heard.append(word)
        return word

    def boom(self):
        raise ValueError("boom")

    def child(self):
        self.kid = Echo.start()

    def on_stop(self):
        Echo.stopped += 1


def test_reply_and_state():
    with crewing() as crew:
        echo = crew.start(Echo)
        assert crew.get(echo.say("hi")) == "hi"
        assert crew.get(echo.heard) == ["hi"]
        assert crew.alive(echo)
        with pytest.raises(ValueError):
            crew.get(echo.boom())
    assert not crew.alive(echo)


def test_stops_all_when_the_test_fails():
    before = Echo.stopped
    with pytest.raises(KeyError):
        with crewing() as crew:
            crew.start(Echo)
            crew.start(Echo)
            raise KeyError("the test failed")
    assert Echo.stopped == before + 2
    assert not running()


def test_wait_fails_at_the_deadline():
    with crewing() as crew:
        assert crew.wait(lambda: 7) == 7
        with pytest.raises(AssertionError, match="never not reached"):
            crew.wait(lambda: False, timeout=0.02, what="never")


def test_reports_stray_children():
    with pytest.raises(AssertionError, match="left running"):
        with crewing() as crew:
            crew.get(crew.start(Echo).child())
    crew.wait(lambda: not running(), timeout=2)


def test_sweep_stops_all_and_reports_all_but_stubs():
    class Left(pykka.ThreadingActor):
        pass

    left = Left.start()
    stub = stubActor("Stubbed").start()

    assert sweepActors() == [left]
    assert not left.is_alive()
    assert not stub.is_alive()
