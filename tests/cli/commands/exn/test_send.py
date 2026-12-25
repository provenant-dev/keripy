import os

import pytest

from keri.app import openHby
from keri.cli.commands.exn import send as send_cmd

from tests.crewing import runCommand, stubActor


def patch_poster(monkeypatch):
    calls = []

    def send(*, src, dest, topic, serder, attachment):
        calls.append(
            {
                "src": src,
                "dest": dest,
                "topic": topic,
                "serder": serder,
                "attachment": bytes(attachment),
            }
        )
        return True  # delivered

    monkeypatch.setattr(send_cmd, "Poster", stubActor("Poster", send=send))
    return calls


def test_exn_send_with_json_obj(monkeypatch, capsys, helpers):
    calls = patch_poster(monkeypatch)

    name = f"test-exn-send-{os.urandom(4).hex()}"

    with openHby(name=name, temp=False) as hby:
        alice = hby.makeHab(name="alice")
        bob = hby.makeHab(name="bob")
        alice_pre = alice.pre
        bob_pre = bob.pre

    args = send_cmd.parser.parse_args(
        [
            "--name",
            name,
            "--sender",
            "alice",
            "--recipient",
            bob_pre,
            "--route",
            "/challenge/response",
            "--data",
            '{"words":["red","blue"]}',
        ]
    )
    try:
        runCommand(args)

        assert len(calls) == 1
        call = calls[0]
        assert call["src"] == alice_pre
        assert call["dest"] == bob_pre
        assert call["topic"] == "challenge"
        assert call["serder"].ked["r"] == "/challenge/response"
        assert call["serder"].ked["a"] == {"words": ["red", "blue"]}

        out = capsys.readouterr().out
        assert "Sent EXN message" in out
    finally:
        helpers.remove_test_dirs(name)


def test_exn_send_with_data_items(monkeypatch, capsys, helpers):
    calls = patch_poster(monkeypatch)

    name = f"test-exn-send-{os.urandom(4).hex()}"

    with openHby(name=name, temp=False) as hby:
        alice = hby.makeHab(name="alice")
        bob = hby.makeHab(name="bob")
        alice_pre = alice.pre
        bob_pre = bob.pre

    args = send_cmd.parser.parse_args(
        [
            "--name",
            name,
            "--sender",
            "alice",
            "--recipient",
            bob_pre,
            "--route",
            "/challenge/response",
            "--data",
            'words=["red","blue"]',
            "--data",
            "number=42",
        ]
    )
    try:
        runCommand(args)

        assert len(calls) == 1
        call = calls[0]
        assert call["src"] == alice_pre
        assert call["dest"] == bob_pre
        assert call["topic"] == "challenge"
        assert call["serder"].ked["r"] == "/challenge/response"
        assert call["serder"].ked["a"] == {"words": ["red", "blue"], "number": 42}

        out = capsys.readouterr().out
        assert "Sent EXN message" in out
    finally:
        helpers.remove_test_dirs(name)


def test_exn_send_invalid_sender(monkeypatch, helpers):
    patch_poster(monkeypatch)

    name = f"test-exn-send-{os.urandom(4).hex()}"

    with openHby(name=name, temp=False) as hby:
        bob = hby.makeHab(name="bob")
        bob_pre = bob.pre

    args = send_cmd.parser.parse_args(
        [
            "--name",
            name,
            "--sender",
            "alice",  # Alice does not exist
            "--recipient",
            bob_pre,
            "--route",
            "/challenge/response",
            "--data",
            'words=["red","blue"]',
        ]
    )
    try:
        with pytest.raises(ValueError, match="invalid sender alias"):
            runCommand(args)
    finally:
        helpers.remove_test_dirs(name)


def test_exn_send_invalid_recipient(monkeypatch, capsys, helpers):
    patch_poster(monkeypatch)

    name = f"test-exn-send-{os.urandom(4).hex()}"

    with openHby(name=name, temp=False) as hby:
        hby.makeHab(name="alice")

    args = send_cmd.parser.parse_args(
        [
            "--name",
            name,
            "--sender",
            "alice",
            "--recipient",
            "invalid_recipient",  # Invalid recipient
            "--route",
            "/challenge/response",
            "--data",
            'words=["red","blue"]',
        ]
    )
    try:
        with pytest.raises(ValueError, match="no contact found with alias"):
            runCommand(args)
    finally:
        helpers.remove_test_dirs(name)
