# -*- encoding: utf-8 -*-
"""
tests.cli.commands.multisig.test_proposing module

"""
from contextlib import nullcontext

import pytest

from keri.app import openHby
from keri.cli.commands.ends import add
from keri.cli.commands.multisig import incept, interact, rotate
from keri.kering import Vrsn_1_0

from tests.crewing import stubActor


class Listening(Exception):
    """Raised instead of listening to mailboxes"""


def test_own_proposal_is_logged_before_listening(monkeypatch):
    """A proposal of another member that is already waiting in the mailbox must find the
    own proposal for the same event. Otherwise it leaves a needless notification."""

    with openHby(name="one", temp=True, version=Vrsn_1_0) as hby:
        mine = hby.makeHab(name="mine", transferable=True, icount=1, ncount=1)
        other = hby.makeHab(name="other", transferable=True, icount=1, ncount=1)
        aids = [mine.pre, other.pre]

        def init(**kwa):
            raise Listening(sum(1 for _ in hby.db.maids.getTopItemIter()))

        for command in (incept, interact, rotate, add):
            if command is not rotate:  # gets its Habery as an argument
                monkeypatch.setattr(command, "setupHby", lambda **kwa: hby)
                monkeypatch.setattr(command, "closing", nullcontext)
            monkeypatch.setattr(command, "MailboxDirector", stubActor("MailboxDirector", init=init))

        def proposals(func, **kwa):
            with pytest.raises(Listening) as info:
                func(alias="group", version=Vrsn_1_0, **kwa)
            return info.value.args[0]

        with pytest.raises(Listening) as info:
            incept.inceptGroup(name="one", base="", alias="mine", bran=None, group="group", wait=0,
                               aids=aids, version=Vrsn_1_0, isith="1", nsith="1", toad=0, wits=[])
        assert info.value.args == (1,)

        assert proposals(interact.interactGroup, name="one", aids=None, base="", bran=None,
                         data=[dict(a="b")]) == 2
        mine.rotate()
        other.rotate()
        assert proposals(rotate.rotateGroup, hby=hby, smids=aids, isith="1", nsith="1") == 3
        assert proposals(add.addRole, name="one", base="", bran=None, role="mailbox",
                         eid=other.pre) == 4
