# -*- encoding: utf-8 -*-
"""
tests.db.dbing module

"""
import logging
import os

from keri.help import ogler

from keri.kering import Vrsn_1_0, Kinds
from keri.core import Salter, Diger, MtrDex, incept
from keri.app import openHby
from keri.demo import BobDirector, EveDirector, SamDirector, CamDirector

from tests.crewing import crewing, refused


def checkParty(crew, node, hab, hby):
    """Every actor of a direct mode party works for hab, on hab's database"""
    actors = [node.director, node.reactor]
    if hasattr(node, "directant"):
        actors.append(node.directant)
    for actor in actors:
        assert crew.get(actor.hab) is hab
    assert hab.kvy.db is hby.db
    assert hab.kvy.kevers is hab.kevers
    assert crew.get(node.reactor.kevery).db is hby.db



def test_direct_mode_bob_eve_demo(unused_tcp_port_factory):
    """
    Test direct mode bob and eve
    """
    ogler.resetLevel(level=logging.DEBUG)

    raw = b"raw salt to test"

    #  create bob signers and secrecies
    bobSigners = Salter(raw=raw).signers(count=8, path="bob", temp=True)
    bobSecrecies = [[signer.qb64] for signer in bobSigners]

    # bob inception transferable (nxt digest not empty)
    bobSerder = incept(keys=[bobSigners[0].verfer.qb64],
                                ndigs=[Diger(ser=bobSigners[1].verfer.qb64b).qb64],
                                code=MtrDex.Blake3_256, version=Vrsn_1_0, kind=Kinds.json)

    bob = bobSerder.ked["i"]
    assert bob == 'EFa1wAk_coghxxGCID6jEN79Kmvyj0Y1wWN_ndUv3LjW'

    #  create eve signers and secrecies
    eveSigners = Salter(raw=raw).signers(count=8, path="eve", temp=True)
    eveSecrecies = [[signer.qb64] for signer in eveSigners]

    # eve inception transferable (nxt digest not empty)
    eveSerder = incept(keys=[eveSigners[0].verfer.qb64],
                                ndigs=[Diger(ser=eveSigners[1].verfer.qb64b).qb64],
                                code=MtrDex.Blake3_256, version=Vrsn_1_0, kind=Kinds.json)

    eve = eveSerder.ked["i"]
    assert eve == 'EFhg5my9DuMU6gw1CVk6QgkmZKBttWSXDzVzWVmxh0_K'

    with (openHby(name="eve", base="test", version=Vrsn_1_0) as eveHby,
          openHby(name="bob", base="test", version=Vrsn_1_0) as bobHby):

        bobPort = unused_tcp_port_factory()
        evePort = unused_tcp_port_factory()

        bobHab = bobHby.makeHab(name="Bob", secrecies=bobSecrecies, version=Vrsn_1_0, kind=Kinds.json)
        assert bobHab.iserder.said == bobSerder.said
        assert bobHab.pre == bob

        eveHab = eveHby.makeHab(name="Eve", secrecies=eveSecrecies, version=Vrsn_1_0, kind=Kinds.json)
        assert eveHab.iserder.said == eveSerder.said
        assert eveHab.pre == eve

        with crewing() as crew:
            bobNode = crew.direct(bobHab, BobDirector, remotePort=evePort, localPort=bobPort)
            checkParty(crew, bobNode, bobHab, bobHby)
            eveNode = crew.direct(eveHab, EveDirector, remotePort=bobPort, localPort=evePort)
            checkParty(crew, eveNode, eveHab, eveHby)

            crew.get(bobNode.director.direct())  # the whole script is sent
            crew.wait(lambda: bobHab.pre in eveHab.kevers, what="bob's inception at eve")

        assert refused(bobPort)
        assert refused(evePort)

        assert bobHab.pre in bobHab.kevers
        assert eveHab.pre in eveHab.kevers
        assert bobHab.pre in eveHab.kevers

        #  verify final event states

    assert not os.path.exists(eveHby.db.path)
    assert not os.path.exists(bobHby.db.path)

    ogler.resetLevel(level=ogler.level)
    """End Test"""



def test_direct_mode_sam_eve_demo(unused_tcp_port_factory):
    """
    Test direct mode sam and eve
    """
    ogler.resetLevel(level=logging.DEBUG)

    raw = b"raw salt to test"

    #  create sam signers and secrecies
    samSigners = Salter(raw=raw).signers(count=8, path="sam", temp=True)
    samSecrecies = [[signer.qb64] for signer in samSigners]

    # sam inception transferable (nxt digest not empty)
    samSerder = incept(keys=[samSigners[0].verfer.qb64],
                                ndigs=[Diger(ser=samSigners[1].verfer.qb64b).qb64],
                                code=MtrDex.Blake3_256, version=Vrsn_1_0, kind=Kinds.json)

    sam = samSerder.ked["i"]
    assert sam == 'EDkU2U_TPKca14VElEItpj7twohQL60GIaUPvSHAghga'

    #  create eve signers and secrecies
    eveSigners = Salter(raw=raw).signers(count=8, path="eve", temp=True)
    eveSecrecies = [[signer.qb64] for signer in eveSigners]

    # eve inception transferable (nxt digest not empty)
    eveSerder = incept(keys=[eveSigners[0].verfer.qb64],
                                ndigs=[Diger(ser=eveSigners[1].verfer.qb64b).qb64],
                                code=MtrDex.Blake3_256, version=Vrsn_1_0, kind=Kinds.json)

    eve = eveSerder.ked["i"]
    assert eve == 'EFhg5my9DuMU6gw1CVk6QgkmZKBttWSXDzVzWVmxh0_K'


    with openHby(name="eve", base="test", version=Vrsn_1_0) as eveHby, \
         openHby(name="sam", base="test", version=Vrsn_1_0) as samHby:

        samPort = unused_tcp_port_factory()
        evePort = unused_tcp_port_factory()

        samHab = samHby.makeHab(name="Sam", secrecies=samSecrecies, version=Vrsn_1_0, kind=Kinds.json)
        assert samHab.iserder.said == samSerder.said
        assert samHab.pre == sam

        eveHab = eveHby.makeHab(name="Eve", secrecies=eveSecrecies, version=Vrsn_1_0, kind=Kinds.json)
        assert eveHab.iserder.said == eveSerder.said
        assert eveHab.pre == eve

        with crewing() as crew:
            samNode = crew.direct(samHab, SamDirector, remotePort=evePort, localPort=samPort)
            checkParty(crew, samNode, samHab, samHby)
            eveNode = crew.direct(eveHab, EveDirector, remotePort=samPort, localPort=evePort)
            checkParty(crew, eveNode, eveHab, eveHby)

            crew.get(samNode.director.direct())  # the whole script is sent
            crew.wait(lambda: samHab.pre in eveHab.kevers, what="sam's inception at eve")

        assert refused(samPort)
        assert refused(evePort)

        assert samHab.pre in samHab.kevers
        assert eveHab.pre in eveHab.kevers
        assert samHab.pre in eveHab.kevers

        #  verify final event states


    assert not os.path.exists(eveHby.db.path)
    assert not os.path.exists(samHby.db.path)

    ogler.resetLevel(level=ogler.level)
    """End Test"""



def test_run_bob_eve_demo(unused_tcp_port_factory):
    """
    Test demo setupController with a whole controller on each side
    """
    ogler.resetLevel(level=logging.DEBUG)

    raw = b"raw salt to test"

    ports = dict(bob=unused_tcp_port_factory(), eve=unused_tcp_port_factory())

    with crewing() as crew:
        hbys = {}
        for name, other in (("bob", "eve"), ("eve", "bob")):
            secrecies = [[signer.qb64] for signer in
                         Salter(raw=raw).signers(count=8, path=name, temp=True)]
            hbys[name] = crew.demo(secrecies=secrecies,
                                   name=name,
                                   remotePort=ports[other],
                                   localPort=ports[name],
                                   version=Vrsn_1_0, kind=Kinds.json)
        bobPre = hbys["bob"].habByName("bob").pre
        crew.wait(lambda: bobPre in hbys["eve"].kevers, what="bob's inception at eve")

    for name, hby in hbys.items():
        assert not hby.db.opened
        assert refused(ports[name])

    ogler.resetLevel(level=ogler.level)
    """End Test"""


def test_run_sam_eve_demo(unused_tcp_port_factory):
    """
    Test demo setupController with a whole controller on each side
    """
    ogler.resetLevel(level=logging.DEBUG)

    raw = b"raw salt to test"

    ports = dict(sam=unused_tcp_port_factory(), eve=unused_tcp_port_factory())

    with crewing() as crew:
        hbys = {}
        for name, other in (("sam", "eve"), ("eve", "sam")):
            secrecies = [[signer.qb64] for signer in
                         Salter(raw=raw).signers(count=8, path=name, temp=True)]
            hbys[name] = crew.demo(secrecies=secrecies,
                                   name=name,
                                   remotePort=ports[other],
                                   localPort=ports[name],
                                   version=Vrsn_1_0, kind=Kinds.json)
        samPre = hbys["sam"].habByName("sam").pre
        crew.wait(lambda: samPre in hbys["eve"].kevers, what="sam's inception at eve")

    for name, hby in hbys.items():
        assert not hby.db.opened
        assert refused(ports[name])

    ogler.resetLevel(level=ogler.level)
    """End Test"""


def test_indirect_mode_sam_cam_wit_demo(unused_tcp_port_factory):
    """ Test indirect mode, sam and cam with witness """

    ogler.resetLevel(level=logging.DEBUG)

    raw = b"raw salt to test"

    #  create sam signers and secrecies
    samSigners = Salter(raw=raw).signers(count=8, path="sam", temp=True)
    samSecrecies = [[signer.qb64] for signer in samSigners]

    #  create cam signers and secrecies
    camSigners = Salter(raw=raw).signers(count=8, path="cam", temp=True)
    camSecrecies = [[signer.qb64] for signer in camSigners]

    with (openHby(name="cam", base="test", salt=Salter(raw=b'0123456789abcdef').qb64, version=Vrsn_1_0) as camHby,
          openHby(name="sam", base="test", salt=Salter(raw=b'0123456789abcdef').qb64, version=Vrsn_1_0) as samHby,
          openHby(name="wit", base="test", salt=Salter(raw=b'0123456789abcdef').qb64, version=Vrsn_1_0) as witHby):

        samPort = unused_tcp_port_factory()
        witPort = unused_tcp_port_factory()

        # setup the witness
        witHab = witHby.makeHab(name="Wit",
                                 isith='1',
                                 icount=1,
                                 transferable=False,
                                 version=Vrsn_1_0, kind=Kinds.json)

        wit = witHab.pre

        # setup sam with witness
        sam = 'EIlGc6ZMlYj_v4Tr0j2LMonB-b6akMjIw6ThJLT2-cJe'
        samHab = samHby.makeHab(name="Sam", wits=[wit], secrecies=samSecrecies, version=Vrsn_1_0, kind=Kinds.json)
        assert samHab.pre == sam

        # confirm that makeHab works the same as manual setup
        # sam inception transferable (nxt digest not empty)
        serder = incept(keys=[samSigners[0].verfer.qb64], wits=[wit],
                                     ndigs=[Diger(ser=samSigners[1].verfer.qb64b).qb64],
                                            code=MtrDex.Blake3_256, version=Vrsn_1_0, kind=Kinds.json)

        assert samHab.iserder.said == serder.said  # same setup
        assert serder.ked["i"] == sam

        # setup cam no witness
        camHab = camHby.makeHab(name="Cam", secrecies=camSecrecies, version=Vrsn_1_0, kind=Kinds.json)
        cam = camHab.pre

        # confirm that makeHab works same as manual setup
        # cam inception transferable (nxt digest not empty)
        serder = incept(keys=[camSigners[0].verfer.qb64],
                                        ndigs=[Diger(ser=camSigners[1].verfer.qb64b).qb64],
                                        code=MtrDex.Blake3_256, version=Vrsn_1_0, kind=Kinds.json)

        assert camHab.iserder.said == serder.said  # same setup
        assert cam == serder.ked["i"] == 'EB1f36VmoizOIpBIBv3X4ZiWJQWjtKJ7TMmsZltT0B32'

        with crewing() as crew:
            # start sam and the witness, and only then cam
            crew.listen(witHab, witPort)
            samNode = crew.direct(samHab, SamDirector, remotePort=witPort, localPort=samPort)
            checkParty(crew, samNode, samHab, samHby)

            directing = samNode.director.direct()
            crew.wait(lambda: sam in witHab.kevers, what="sam's events at the witness")
            assert samHab.pre in samHab.kevers
            assert sam not in camHab.kevers

            camNode = crew.direct(camHab, CamDirector, remotePort=witPort, indirect=True,
                                  remotePre=sam)
            checkParty(crew, camNode, camHab, camHby)

            # cam learns of sam from the witness alone, and then its script is over
            directed = camNode.director.direct()
            crew.wait(lambda: sam in camHab.kevers, what="sam's events at cam")
            crew.get(directed)
            crew.get(directing)
            for actor in (samNode.client, samNode.reactor, samNode.directant,
                          camNode.client, camNode.reactor):
                assert crew.alive(actor)

            assert camHab.pre in camHab.kevers

        assert refused(witPort)
        assert refused(samPort)

    assert not os.path.exists(camHby.db.path)
    assert not os.path.exists(samHby.db.path)
    assert not os.path.exists(witHby.db.path)

    ogler.resetLevel(level=ogler.level)
    """End Test"""


if __name__ == "__main__":
    test_direct_mode_bob_eve_demo()
    test_direct_mode_sam_eve_demo()
    test_run_bob_eve_demo()
    test_run_sam_eve_demo()
    test_indirect_mode_sam_cam_wit_demo()
