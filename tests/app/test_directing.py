# -*- encoding: utf-8 -*-
"""
tests.db.dbing module

"""

import logging
import os


from keri import Version, Kinds
from keri.help import ogler
from keri.core import Salter, Diger, MtrDex, incept
from keri.app import Director, openHby

from tests.crewing import crewing, refused



def test_directing_defaults_use_hab_version_and_kind(unused_tcp_port):
    with openHby(name="director-defaults", base="test") as hby, crewing() as crew:
        hab = hby.makeHab(name="director-defaults", kind=Kinds.cesr)
        node = crew.direct(hab, Director, remotePort=unused_tcp_port)

        assert crew.get(node.director.version) == Version
        assert crew.get(node.director.kind) == Kinds.cesr
        assert crew.get(node.reactor.parser).version == Version


def test_directing_basic(unused_tcp_port_factory):
    """
    Test directing
    """
    ogler.resetLevel(level=logging.INFO)

    raw = b"raw salt to test"

    #  create bob signers and secrecies
    bobSigners = Salter(raw=raw).signers(count=8, path="bob", temp=True)
    bobSecrecies = [[signer.qb64] for signer in bobSigners]

    # bob inception transferable (nxt digest not empty)
    bobSerder = incept(keys=[bobSigners[0].verfer.qb64],
                                ndigs=[Diger(ser=bobSigners[1].verfer.qb64b).qb64],
                                code=MtrDex.Blake3_256, kind=Kinds.cesr)

    bob = bobSerder.ked["i"]
    assert bob == 'EOzUwijAAd525ZSKOID4E-wEtOeJdzxcjfDBfyd3JiB1'


    #  create eve signers and secrecies
    eveSigners = Salter(raw=raw).signers(count=8, path="eve", temp=True)
    eveSecrecies = [[signer.qb64] for signer in eveSigners]

    # eve inception transferable (nxt digest not empty)
    eveSerder = incept(keys=[eveSigners[0].verfer.qb64],
                                ndigs=[Diger(ser=eveSigners[1].verfer.qb64b).qb64],
                                code=MtrDex.Blake3_256, kind=Kinds.cesr)

    eve = eveSerder.ked["i"]
    assert eve == 'EBHhT6J7lAlaMPL4IseuNbvTuDktQ5epySJNwXL1Je61'


    with (openHby(name="eve", base="test") as eveHby,
          openHby(name="bob", base="test") as bobHby):

        bobPort = unused_tcp_port_factory()
        evePort = unused_tcp_port_factory()

        bobHab = bobHby.makeHab(name="Bob", secrecies=bobSecrecies, kind=Kinds.cesr)
        assert bobHab.iserder.said == bobSerder.said
        assert bobHab.pre == bob

        eveHab = eveHby.makeHab(name="Eve", secrecies=eveSecrecies, kind=Kinds.cesr)
        assert eveHab.iserder.said == eveSerder.said
        assert eveHab.pre == eve

        with crewing() as crew:
            parties = {}
            for hab, hby, local, remote in ((bobHab, bobHby, bobPort, evePort),
                                            (eveHab, eveHby, evePort, bobPort)):
                node = crew.direct(hab, Director, remotePort=remote, localPort=local)
                for actor in (node.director, node.reactor, node.directant):
                    assert crew.get(actor.hab) is hab
                    assert crew.alive(actor)
                assert crew.get(node.reactor.kevery).db is hby.db
                parties[hab.pre] = node

            for node, msg in ((parties[bob], b"Hi Eve I am  Bob"),
                              (parties[eve], b"Hi Bob its me Eve")):
                crew.get(node.client.send(msg))

            # A greeting is not CESR, so the other side flushes it. Prove that by
            # sending an event after it until the event is accepted.
            for node, pre, other in ((parties[bob], bob, eveHab), (parties[eve], eve, bobHab)):
                def accepted():
                    crew.get(node.director.sendOwnInception())
                    return pre in other.kevers
                crew.wait(accepted, what="event after a flushed greeting")

            for node in parties.values():  # bad input stopped nobody
                assert all(crew.alive(actor) for actor in vars(node).values())

        # every socket is closed
        assert refused(bobPort)
        assert refused(evePort)

    assert not os.path.exists(eveHby.db.path)
    assert not os.path.exists(bobHby.db.path)

    ogler.resetLevel(level=ogler.level)
    """End Test"""


def test_reactor_receipts_events_of_remote(unused_tcp_port):
    """New here: upstream has no test that fails when the connecting side does
    not receipt the events it gets back over its own connection."""
    with openHby(name="eve", base="test") as eveHby, \
            openHby(name="bob", base="test") as bobHby, \
            crewing() as crew:
        eveHab = eveHby.makeHab(name="Eve")
        bobHab = bobHby.makeHab(name="Bob")
        crew.listen(eveHab, unused_tcp_port)
        node = crew.direct(bobHab, Director, remotePort=unused_tcp_port)

        crew.get(node.director.sendOwnInception())
        crew.wait(lambda: bobHab.pre in eveHab.kevers, what="Bob's inception at Eve")
        crew.wait(lambda: eveHab.pre in bobHab.kevers, what="Eve's inception at Bob")

        def receiptors():
            """Who receipted Eve's inception, as Eve's own database has it"""
            return {keys[2] for keys, _ in eveHab.db.vrcs.getTopItemIter(
                keys=(eveHab.pre, eveHab.kever.serder.said))}

        crew.wait(lambda: bobHab.pre in receiptors(), what="Bob's receipt at Eve")


def test_runcontroller_demo(unused_tcp_port_factory):
    """
    Test demo runController function
    """
    ogler.resetLevel(level=logging.DEBUG)

    name = "bob"  # must be one of 'bob', 'sam', 'eve'
    remote = unused_tcp_port_factory()
    local = unused_tcp_port_factory()
    expire = 1.0

    raw = b"raw salt to test"

    #  create secrecies
    secrecies = [[signer.qb64] for signer in
                 Salter(raw=raw).signers(count=8,
                                                path=name,
                                                temp=True)]

    with crewing() as crew:
        hby = crew.runDemo(expire=expire,
                           secrecies=secrecies,
                           name=name,
                           remotePort=remote,
                           localPort=local,
                           kind=Kinds.cesr)
    assert not hby.db.opened
    assert refused(local)

    ogler.resetLevel(level=ogler.level)
    """End Test"""



if __name__ == "__main__":
    pass
    #test_runcontroller_demo_fix()
