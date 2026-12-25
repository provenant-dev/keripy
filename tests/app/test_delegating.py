# -*- encoding: utf-8 -*-
"""
tests.app.delegating module

"""
from types import SimpleNamespace

import pytest

from keri.kering import Schemes, Version, Vrsn_1_0, Vrsn_2_0, Kinds
from keri.core import Salter, Kevery, Parser, Seqner, Diger, delcept

from keri.app import (Anchorer, DelegateRequestHandler, Receiptor,
                      Notifier, openHby,
                      openHab, delegateRequestExn)
from keri.peer import Exchanger

from tests.crewing import crewing, stubActor


def test_anchorer_explicit_version_propagates_to_postman():
    with openHby(name="del", salt=Salter(raw=b'0123456789ghijkl').qb64) as delHby:
        bts = Anchorer(hby=delHby, version=Version)

        assert bts.postman.version.get() == Version
        assert bts.postman.kind.get() == Kinds.json


def test_anchorer_does_not_complete_skipped_witness_publication():
    with openHby(name="delegation-publication", temp=True) as hby:
        hab = hby.makeHab(name="delegated")
        serder = hab.kever.serder
        anchorer = Anchorer(hby=hby)
        hby.db.dpub.pin(keys=(hab.pre, serder.said), val=serder)

        anchorer.processWitnessPublication()

        assert hby.db.dpub.get(keys=(hab.pre, serder.said)) is not None
        assert hby.db.cdel.get(keys=hab.pre, on=serder.sn) is None


def test_anchorer_completes_only_once_published(monkeypatch):
    """An approved delegation stays in escrow until the publisher reports that
    the delegator's events were sent to the witnesses."""
    published = []
    monkeypatch.setattr("keri.app.delegating.WitnessPublisher",
                        stubActor("WitnessPublisher",
                                  publish=lambda **kwa: published.append(kwa)))
    with openHby(name="del", temp=True) as delHby, crewing() as crew:
        palHab = delHby.makeHab(name="pal")
        proxyHab = delHby.makeHab(name="proxy")
        delHab = delHby.makeHab(name="del", delpre=palHab.pre)
        serder = delHab.kever.serder
        anchorer = crew.start(Anchorer, hby=delHby, version=Version)

        crew.get(anchorer.delegation(pre=delHab.pre, proxy=proxyHab))
        crew.get(anchorer.processEscrows())
        assert not published  # not approved yet
        palHab.interact(data=[dict(i=delHab.pre, s="0", d=serder.said)])
        crew.wait(lambda: published, what="publication")

        crew.get(anchorer.processEscrows())  # handed over, but not yet sent
        assert delHby.db.dpub.get(keys=(delHab.pre, serder.said)) is not None
        assert delHby.db.cdel.get(keys=delHab.pre, on=serder.sn) is None

        done = [kwa for kwa in published if kwa["done"] is not None]
        assert done == published[-1:]
        done[0]["done"](done[0]["said"]).get(timeout=5)
        crew.get(anchorer.processEscrows())
        assert delHby.db.dpub.get(keys=(delHab.pre, serder.said)) is None
        assert delHby.db.cdel.get(keys=delHab.pre, on=serder.sn).qb64 == serder.said


def test_anchorer(seeder, witnessPorter):
    with openHby(name="wes", salt=Salter(raw=b'wess-the-witness').qb64) as wesHby, \
            openHby(name="pal", salt=Salter(raw=b'0123456789abcdef').qb64) as palHby, \
            openHby(name="del", salt=Salter(raw=b'0123456789ghijkl').qb64) as delHby, \
            crewing() as crew:

        witnessPorts, witnessUrls = witnessPorter("wes")
        wesHab = crew.witness(alias="wes", hby=wesHby,
                              tcpPort=witnessPorts["wes"]["tcp"],
                              httpPort=witnessPorts["wes"]["http"]).hab
        for hby in (palHby, delHby):
            seeder.seedWitEnds(hby.db, witHabs=[wesHab],
                               protocols=[Schemes.http], witnessUrls=witnessUrls)

        receiptor = crew.start(Receiptor, hby=palHby)
        anchorer = crew.start(Anchorer, hby=delHby, version=Version)

        # the delegator, receipted by the witness and then known to the delegate
        palHab = palHby.makeHab(name="pal", wits=[wesHab.pre], transferable=True)
        assert palHab.pre == "ECF_sIdpuhOhnEw9zV6cq6ZWLKGJbjH052_xiJT7Uh6z"
        assert list(crew.get(receiptor.receipt(palHab.pre))) == [wesHab.pre]

        def learn(fn):
            """Give the delegate the witnessed event of the delegator at fn"""
            msg = next(wesHab.db.clonePreIter(pre=palHab.pre, fn=fn,
                                              version=palHab.kever.serder.pvrsn))
            Parser().parseOne(ims=bytearray(msg), kvy=Kevery(db=delHby.db, local=True), local=True)

        learn(fn=0)
        assert palHab.pre in delHby.kevers

        proxyHab = delHby.makeHab(name="proxy", icount=1, isith='1', ncount=1, nsith='1',
                                  wits=[wesHab.pre])
        assert proxyHab.pre == "EGZAaQojJNOisD7281bjtBIitqVZe_pcQicrCg67ydZk"

        delHab = delHby.makeHab(name="del", icount=1, isith='1', ncount=1, nsith='1',
                                wits=[wesHab.pre],
                                delpre=palHab.pre)
        assert delHab.pre == "EMpwOy9MNXUPMBBTSYr6_qsdPsloIVlZJx_LbdLi4fwQ"

        crew.get(anchorer.delegation(pre=delHab.pre, proxy=proxyHab))
        palHab.rotate(data=[dict(i=delHab.pre, s="0", d=delHab.kever.serder.said)],
                      framed=True)
        crew.get(receiptor.receipt(palHab.pre))
        learn(fn=1)

        # the seal of the delegator's anchoring event is what the anchorer must save
        couple = Seqner(sn=palHab.kever.sn).qb64b + Diger(qb64b=palHab.kever.serder.saidb).qb64b

        def saved():
            return delHby.db.aess.get(keys=(delHab.kever.prefixer.qb64b, delHab.kever.serder.saidb))

        crew.wait(saved, what="authorizing event seal")
        rnumber, rdiger = saved()
        assert rnumber.qb64b + rdiger.qb64b == couple


def test_delegation_request(mockHelpingNowUTC):
    # V1 /delegate/request embeds the event via specialExchange.
    with openHab(name="test", temp=True, salt=b'0123456789abcdef', version=Vrsn_1_0, kind=Kinds.json) as (hby, hab):

        delpre = "EArzbTSWjccrTdNRsFUUfwaJ2dpYxu9_5jI2PJ-TRri0"
        serder = delcept(keys=["DUEFuPeaDH2TySI-wX7CY_uW5FF41LRu3a59jxg1_pMs"], delpre=delpre,
                                  ndigs=["DLONLed3zFEWa0p21fvi1Jf5-x-EoyEPqFvOki3YhP1k"],
                                  version=Vrsn_1_0, kind=Kinds.json)
        evt = hab.endorse(serder=serder, framed=False, gvrsn=Vrsn_1_0)
        exn, atc = delegateRequestExn(hab=hab, delpre=delpre, evt=evt,
                                      version=Vrsn_1_0, kind=Kinds.json)

        assert atc == (b'-FABEIaGMMWJFPmtXznY1IIiKDIrg-vIyge6mBl2QV8dDjI30AAAAAAAAAAA'
                       b'AAAAAAAAAAAAEIaGMMWJFPmtXznY1IIiKDIrg-vIyge6mBl2QV8dDjI3-AAB'
                       b'AACzeUyP6__0oDca-Oiv2iGXKghBw_8sI4ZHyyeMedvz0iZIIQYqJd2Zt7cD'
                       b'HRh7xBGWI85J_oOixLET3mFZUu0A')

        assert exn.ked["r"] == '/delegate/request'
        assert exn.saidb == b'EHPkcmdLGql9_1WD0wl0OalYk8PcF4HMMd7gGi-iqfSe'
        assert atc == (b'-FABEIaGMMWJFPmtXznY1IIiKDIrg-vIyge6mBl2QV8dDjI30AAAAAAAAAAA'
                       b'AAAAAAAAAAAAEIaGMMWJFPmtXznY1IIiKDIrg-vIyge6mBl2QV8dDjI3-AAB'
                       b'AACzeUyP6__0oDca-Oiv2iGXKghBw_8sI4ZHyyeMedvz0iZIIQYqJd2Zt7cD'
                       b'HRh7xBGWI85J_oOixLET3mFZUu0A')
        data = exn.ked["a"]
        assert data["delpre"] == delpre
        embeds = exn.ked['e']
        assert embeds["evt"] == serder.ked


def test_delegation_request_handler(mockHelpingNowUTC):
    # V1 handler path reads the event from the `e` embeds.
    with openHab(name="test", temp=True, version=Vrsn_1_0, kind=Kinds.json) as (hby, hab):

        serder = delcept(keys=["DUEFuPeaDH2TySI-wX7CY_uW5FF41LRu3a59jxg1_pMs"], delpre=hab.pre,
                                  ndigs=["DLONLed3zFEWa0p21fvi1Jf5-x-EoyEPqFvOki3YhP1k"],
                                  version=Vrsn_1_0, kind=Kinds.json)

        evt = hab.endorse(serder=serder, framed=False, gvrsn=Vrsn_1_0)
        notifier = Notifier(hby=hby)
        handler = DelegateRequestHandler(hby=hby, notifier=notifier)
        exn, _ = delegateRequestExn(hab, hab.pre, evt=evt,
                                    version=Vrsn_1_0, kind=Kinds.json)

        handler.handle(serder=exn)

        assert len(notifier.getNotes()) == 1


@pytest.mark.parametrize("version", [None, Vrsn_2_0])
@pytest.mark.parametrize("childVersion", [Vrsn_1_0, Vrsn_2_0])
def test_delegation_request_v2(mockHelpingNowUTC, version, childVersion):
    # V2 (the default) binds the event SAID in `a` and nests the signed event.
    with openHab(name="test", temp=True, salt=b'0123456789abcdef', version=childVersion,
                 kind=Kinds.json) as (hby, hab):
        serder = delcept(keys=["DUEFuPeaDH2TySI-wX7CY_uW5FF41LRu3a59jxg1_pMs"], delpre=hab.pre,
                         ndigs=["DLONLed3zFEWa0p21fvi1Jf5-x-EoyEPqFvOki3YhP1k"],
                         version=childVersion, kind=Kinds.json)
        evt = hab.endorse(serder=serder, framed=False, gvrsn=childVersion)
        original = Parser(version=childVersion).parse(ims=bytearray(evt), processive=False)[0]

        kwa = dict(version=version) if version is not None else {}
        exn, atc = delegateRequestExn(hab=hab, delpre=hab.pre, evt=evt, aids=[hab.pre], **kwa)

        assert exn.pvrsn == Vrsn_2_0
        assert exn.gvrsn == Vrsn_2_0
        assert exn.ked["r"] == "/delegate/request"
        assert "e" not in exn.ked
        assert exn.ked["a"] == dict(delpre=hab.pre, evt=serder.said, aids=[hab.pre])

        parsed = Parser(version=Vrsn_2_0).parse(ims=bytearray(exn.raw + atc), processive=False)
        assert len(parsed) == 1
        assert len(parsed[0].nests) == 1
        child = parsed[0].nests[0]
        assert child.serder.raw == serder.raw
        assert [siger.qb64b for siger in child.tsgs[0][3]] == [
            siger.qb64b for siger in original.tsgs[0][3]]

        # Round trip through the Exchanger to the handler
        notifier = Notifier(hby=hby)
        exc = Exchanger(hby=hby, handlers=[DelegateRequestHandler(hby=hby, notifier=notifier)])
        Parser(exc=exc, version=Vrsn_2_0).parse(ims=bytearray(exn.raw + atc), local=True)

        notes = notifier.getNotes()
        assert len(notes) == 1
        attrs = notes[0].attrs
        assert attrs["r"] == "/delegate/request"
        assert attrs["delpre"] == hab.pre
        assert attrs["aids"] == [hab.pre]
        assert attrs["ked"] == serder.ked


def test_delegation_request_handler_v2_rejects_mismatched_nest(mockHelpingNowUTC):
    with openHab(name="test", temp=True, version=Vrsn_2_0, kind=Kinds.json) as (hby, hab):
        serder = delcept(keys=["DUEFuPeaDH2TySI-wX7CY_uW5FF41LRu3a59jxg1_pMs"], delpre=hab.pre,
                         ndigs=["DLONLed3zFEWa0p21fvi1Jf5-x-EoyEPqFvOki3YhP1k"],
                         version=Vrsn_2_0, kind=Kinds.json)
        evt = hab.endorse(serder=serder, framed=False, gvrsn=Vrsn_2_0)
        exn, atc = delegateRequestExn(hab=hab, delpre=hab.pre, evt=evt)
        notifier = Notifier(hby=hby)
        handler = DelegateRequestHandler(hby=hby, notifier=notifier)

        handler.handle(serder=exn)  # no nests
        other = SimpleNamespace(serder=SimpleNamespace(said="Eother", ked={}))
        handler.handle(serder=exn, nests=[other])  # wrong SAID
        assert len(notifier.getNotes()) == 0

        nest = SimpleNamespace(serder=serder)
        handler.handle(serder=exn, nests=[nest])
        assert len(notifier.getNotes()) == 1
