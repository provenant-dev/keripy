# -*- encoding: utf-8 -*-
"""
tests.cli.commands.test_escrow_first module

Commands that report on local state must first process the escrows once. In upstream keripy the
MailboxDirector is the first doer of these commands, so its escrow pass always runs before the
command looks. With actors the pass runs in another thread, and the command has to wait for it.
"""
import builtins
import glob
import os
import shutil

import multicommand
import pytest

from keri.app import openHby
from keri.app.configing import Configer
from keri.cli import commands
from keri.cli.common import existingHby
from keri.core import Diger, Kevery, Number, Parser, Salter
from keri.kering import Vrsn_1_0
from keri.db import LMDBer
from keri.vdr import Regery

from tests.crewing import runCommand

NAME = "test-escrow-first"


def clear():
    """Remove the keystore, also from the directory that a parallel test process has of its own"""
    for cls in (LMDBer, Configer):
        for root in (os.path.join(cls.HeadDirPath, "keri"), os.path.join(cls.AltHeadDirPath, ".keri")):
            for path in glob.glob(os.path.join(root, "*", NAME)):
                shutil.rmtree(path)
            for path in glob.glob(os.path.join(root, "*", f"{NAME}.json")):
                os.remove(path)


@pytest.fixture
def kli():
    """Yields a function that runs one kli command line on a fresh keystore with one identifier"""
    clear()
    parser = multicommand.create_parser(commands)

    def run(*words):
        runCommand(parser.parse_args([*words, "--name", NAME]))

    with openHby(name=NAME, temp=False, clear=False, salt=Salter(raw=b'0123456789abcdef').qb64,
                 version=Vrsn_1_0) as hby:
        hby.makeHab(name="local", version=Vrsn_1_0)
    yield run
    clear()


def test_kevers_shows_event_released_from_escrow(kli, capsys):
    """An event that arrived before its predecessor is reported once the predecessor is there"""
    with openHby(name="escrow-first-remote", base="test", salt=Salter(raw=b'0123456789remote').qb64,
                 version=Vrsn_1_0) as remoteHby:
        remote = remoteHby.makeHab(name="remote", version=Vrsn_1_0)
        icp = remote.msgOwnEvent(sn=0, framed=True)
        ixn = remote.interact(framed=True)

    with existingHby(NAME) as hby:
        kvy = Kevery(db=hby.db, lax=False, local=False)
        parser = Parser(framed=True, kvy=kvy)
        parser.parse(ims=bytearray(ixn))
        assert remote.pre not in hby.kevers
        parser.parse(ims=bytearray(icp))
        assert hby.kevers[remote.pre].sn == 0  # interaction event is still in escrow

    capsys.readouterr()
    kli("kevers", "--prefix", remote.pre)
    out = capsys.readouterr().out
    assert remote.pre in out
    assert "Seq No:\t1" in out


@pytest.mark.parametrize("words", [
    ("kevers", "--prefix", "LOCAL"),
    ("vc", "list", "--alias", "local"),
    ("vc", "registry", "status", "--registry-name", "reg"),
    ("ipex", "list", "--alias", "local"),
], ids=lambda words: "-".join(w for w in words[:3] if not w.startswith("--")))
def test_escrows_processed_before_report(kli, monkeypatch, words):
    """The first line a command prints comes after a complete pass over the escrows"""
    with existingHby(NAME) as hby:
        hab = hby.habByName("local")
        rgy = Regery(hby=hby, name=NAME)
        try:
            registry = rgy.makeRegistry(name="reg", prefix=hab.pre)
            hab.interact(data=[dict(i=registry.regk, s="0", d=registry.regd)])
            registry.anchorMsg(pre=registry.regk, regd=registry.regd,
                               seqner=Number(sn=hab.kever.sner.num),
                               saider=Diger(qb64=hab.kever.serder.said))
            rgy.processEscrows()
        finally:
            rgy.close()
        words = [hab.pre if word == "LOCAL" else word for word in words]

    log = []
    processEscrows = Kevery.processEscrows

    def logged(self, *pa, **kwa):
        processEscrows(self, *pa, **kwa)
        log.append("escrows")

    monkeypatch.setattr(Kevery, "processEscrows", logged)
    monkeypatch.setattr(builtins, "print", lambda *pa, **kwa: log.append("print"))
    kli(*words)
    monkeypatch.undo()

    assert "print" in log  # else the command reported nothing and this proves nothing
    assert "escrows" in log[:log.index("print")]
