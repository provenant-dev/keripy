# -*- encoding: utf-8 -*-
"""
tests.app.agenting module

"""
from base64 import urlsafe_b64decode
from io import BytesIO
from types import SimpleNamespace

import falcon
import pytest

from keri.kering import Ilks, Roles, Schemes, Vrsn_1_0, Vrsn_2_0, Kinds
from keri.core import Counter, Codens, Parser, Salter, SerderKERI, Siger
from keri.app import (Receiptor, WitnessReceiptor, WitnessPublisher, WitnessInquisitor,
                      openHby)
from keri.app import agenting, indirecting
from keri.help import nowIso8601

from tests.crewing import Recorder, crewing


@pytest.mark.parametrize("messengerKlas", [agenting.TCPMessenger, agenting.TCPStreamMessenger])
def test_tcp_messenger_idle_tracks_delivery(messengerKlas, unused_tcp_port):
    with openHby(name="sender") as senderHby, openHby(name="receiver") as receiverHby, \
            crewing() as crew:
        sender = senderHby.makeHab(name="sender")
        receiver = receiverHby.makeHab(name="receiver")
        msg = bytearray(sender.msgOwnEvent(sn=0))

        messenger = crew.start(messengerKlas, hab=sender, wit=receiver.pre,
                               url=f"tcp://127.0.0.1:{unused_tcp_port}")
        # nobody listens yet, so the message is accepted but stays in progress
        sending = messenger.send(bytes(msg))
        assert crew.pending(sending)
        assert sender.pre not in receiverHby.kevers

        crew.listen(receiver, unused_tcp_port)
        crew.get(sending)
        crew.wait(lambda: sender.pre in receiverHby.kevers, what="delivery")
        assert receiverHby.kevers[sender.pre].serder.raw == sender.kever.serder.raw


@pytest.mark.parametrize("version,kind,binary", [
    (Vrsn_2_0, Kinds.cesr, False),
    (Vrsn_2_0, Kinds.cesr, True),
    (Vrsn_2_0, Kinds.json, False),
    (Vrsn_1_0, Kinds.json, False),
])
def test_http_messenger_key_history(version, kind, binary, unused_tcp_port):
    with openHby(name="sender", version=version) as shby, \
            openHby(name="receiver", version=version) as rhby:
        sender = shby.makeHab(name="sender", version=version, kind=kind)
        receiver = rhby.makeHab(name="receiver", version=version)
        sender.interact(version=version, gvrsn=version, kind=kind)
        stream = sender.replay(gvrsn=version)
        if binary:
            stream = urlsafe_b64decode(stream)

        end = indirecting.HttpEnd()
        seen = []

        class Witness:
            """Keeps what each request looked like, then lets HttpEnd answer it"""

            def seeing(self, req, rep, answer):
                body = req.bounded_stream.read()
                seen.append(SimpleNamespace(method=req.method, headers=req.headers, body=body))
                req.env["wsgi.input"] = BytesIO(body)
                req = falcon.Request(req.env)
                answer(req, rep)
                assert rep.status_code == 204

            def on_post(self, req, rep):
                self.seeing(req, rep, end.on_post)

            def on_put(self, req, rep):
                self.seeing(req, rep, end.on_put)

        app = falcon.App()
        app.add_route("/", Witness())

        with crewing() as crew:
            messenger = crew.start(agenting.HTTPMessenger, hab=sender, wit=receiver.pre,
                                   url=f"http://127.0.0.1:{unused_tcp_port}", auth="test-auth")
            # nobody listens yet, so the message is accepted but stays in progress
            sending = messenger.send(bytes(stream))
            assert crew.pending(sending)

            crew.http(app, unused_tcp_port)
            replies = crew.get(sending)  # comes once every request is answered

        assert len(seen) == (1 if kind == Kinds.cesr else 2)
        assert [reply.status for reply in replies] == [204] * len(seen)
        for request in seen:
            assert request.method == ("PUT" if kind == Kinds.cesr else "POST")
            assert request.headers["AUTHORIZATION"] == "test-auth"
            assert request.headers["CESR-DESTINATION"] == receiver.pre
            if kind == Kinds.cesr:
                assert request.body == stream

        receiver.psr.parse(ims=end.rxbs, local=False, version=version)
        assert rhby.kevers[sender.pre].sn == sender.kever.sn == 1
        assert rhby.kevers[sender.pre].serder.said == sender.kever.serder.said


def test_receiptor_v2_propagates_witness_receipts(monkeypatch, seeder, witnessPorter):
    propagated = []
    streamCESRRequests = agenting.streamCESRRequests

    def capturePropagation(client, ims, dest, path=None, headers=None):
        if path != "/receipts":
            propagated.append((dest, bytes(ims)))
        return streamCESRRequests(client=client, ims=ims, dest=dest,
                                  path=path, headers=headers)

    monkeypatch.setattr(agenting, "streamCESRRequests", capturePropagation)

    with openHby(name="wan-v2", salt=Salter(raw=b'wann-the-witness').qb64) as wanHby, \
            openHby(name="wil-v2", salt=Salter(raw=b'will-the-witness').qb64) as wilHby, \
            openHby(name="wes-v2", salt=Salter(raw=b'wess-the-witness').qb64) as wesHby, \
            openHby(name="pal-v2", salt=Salter(raw=b'0123456789abcdef').qb64) as palHby, \
            crewing() as crew:
        witnessPorts, witnessUrls = witnessPorter("wan-v2", "wil-v2", "wes-v2")
        witHabs = [crew.witness(alias=alias, hby=hby,
                                tcpPort=witnessPorts[alias]["tcp"],
                                httpPort=witnessPorts[alias]["http"]).hab
                   for alias, hby in (("wan-v2", wanHby), ("wil-v2", wilHby), ("wes-v2", wesHby))]
        seeder.seedWitEnds(palHby.db, witHabs=witHabs,
                           protocols=[Schemes.http], witnessUrls=witnessUrls)
        singleHab = palHby.makeHab(name="single-v2", wits=[witHabs[0].pre],
                                   transferable=True)
        palHab = palHby.makeHab(name="pal-v2",
                                wits=[witHab.pre for witHab in witHabs],
                                transferable=True)
        receiptor = crew.start(Receiptor, hby=palHby)

        assert list(crew.get(receiptor.receipt(singleHab.pre))) == [witHabs[0].pre]
        singleSerder = singleHab.kever.serder
        wigers = witHabs[0].db.wigs.get(keys=(singleSerder.preb, singleSerder.saidb))
        assert {wiger.index for wiger in wigers} == {0}
        assert propagated == []

        assert list(crew.get(receiptor.receipt(palHab.pre))) == [witHab.pre for witHab in witHabs]
        serder = palHab.kever.serder
        assert serder.pvrsn == Vrsn_2_0
        assert serder.gvrsn == Vrsn_2_0

        expected = {0, 1, 2}
        for witHab in witHabs:
            # a witness answers the request before it has processed the receipts
            crew.wait(lambda: len(witHab.db.wigs.get(keys=(serder.preb, serder.saidb))) == 3,
                      what="propagated receipts")
            wigers = witHab.db.wigs.get(keys=(serder.preb, serder.saidb))
            assert {wiger.index for wiger in wigers} == expected

        assert {dest for dest, _ in propagated} == {witHab.pre for witHab in witHabs}
        for _, stream in propagated:
            ims = bytearray(stream)
            receiptAttachments = []
            while ims:
                rserder = SerderKERI(raw=ims)
                del ims[:rserder.size]
                attachments = bytearray()
                while ims and ims[0] != ord("{"):
                    attachments.append(ims.pop(0))
                if rserder.ked["t"] == "rct":
                    receiptAttachments.append(attachments)

            assert len(receiptAttachments) == 1
            attachments = receiptAttachments[0]
            counter = Counter(qb64b=attachments, version=Vrsn_2_0)
            assert counter.name == Codens.WitnessIdxSigs
            assert counter.count == (len(attachments) - len(counter.qb64b)) // 4


def test_receiptor_catchup_sends_full_kel(seeder, witnessPorter):
    """Regression test for issue #1745: Receiptor.catchup() must replay every
    KEL event to the witness, not only the inception event."""
    with openHby(name="wan-cup", salt=Salter(raw=b'wann-the-witness').qb64) as wanHby, \
            openHby(name="pal-cup", salt=Salter(raw=b'0123456789abcdef').qb64) as palHby, \
            crewing() as crew:
        palHab = palHby.makeHab(name="pal-cup", transferable=True)
        # events after inception: without consuming each response, catchup()
        # stops waiting after the first one and the rest are never sent
        palHab.interact()
        palHab.interact()
        expected = palHab.kever.serder
        assert expected.sn == 2

        witnessPorts, witnessUrls = witnessPorter("wan-cup")
        wanHab = crew.witness(alias="wan-cup", hby=wanHby,
                              tcpPort=witnessPorts["wan-cup"]["tcp"],
                              httpPort=witnessPorts["wan-cup"]["http"]).hab
        seeder.seedWitEnds(palHby.db, witHabs=[wanHab],
                           protocols=[Schemes.http], witnessUrls=witnessUrls)

        receiptor = crew.start(Receiptor, hby=palHby)
        crew.get(receiptor.catchup(palHab.pre, wanHab.pre))

        def witnessHasKel():
            kever = wanHby.kevers.get(palHab.pre)
            return kever is not None and kever.sn == expected.sn

        crew.wait(witnessHasKel, what="full KEL at the witness")

        assert palHab.pre in wanHby.kevers
        actual = wanHby.kevers[palHab.pre].serder
        assert actual.sn == expected.sn
        assert actual.said == expected.said


@pytest.mark.parametrize("version", [Vrsn_1_0, Vrsn_2_0])
def test_receiptor_propagates_only_verified_receipts(version, seeder, witnessPorter):
    kwa = dict(version=version, kind=Kinds.json)

    with openHby(name="wan-bad", salt=Salter(raw=b'wann-the-witness').qb64,
                 version=version) as wanHby, \
            openHby(name="wil-bad", salt=Salter(raw=b'will-the-witness').qb64,
                    version=version) as wilHby, \
            openHby(name="wes-bad", salt=Salter(raw=b'wess-the-witness').qb64,
                    version=version) as wesHby, \
            openHby(name="pal-bad", salt=Salter(raw=b'0123456789abcdef').qb64,
                    version=version) as palHby, \
            crewing() as crew:
        witHabs = [wanHby.makeHab(name="wan-bad", transferable=False, **kwa),
                   wilHby.makeHab(name="wil-bad", transferable=False, **kwa),
                   wesHby.makeHab(name="wes-bad", transferable=False, **kwa)]
        palHab = palHby.makeHab(name="pal-bad",
                                wits=[witHab.pre for witHab in witHabs],
                                transferable=True, **kwa)
        serder = palHab.kever.serder
        receipts = [witHab.receipt(serder=serder, framed=True,
                                   gvrsn=version, **kwa)
                    for witHab in witHabs]
        receipts[2][-1] = ord("A") if receipts[2][-1] != ord("A") else ord("B")
        ports, urls = witnessPorter("wan-bad", "wil-bad", "wes-bad")
        seeder.seedWitEnds(palHby.db, witHabs=witHabs, protocols=[Schemes.http],
                           witnessUrls=urls, **kwa)
        # stand-ins that answer with the prepared receipts, one of them forged
        recorders = {}
        for witHab, receipt in zip(witHabs, receipts):
            recorders[witHab.pre] = Recorder(reply={"/receipts": receipt})
            crew.http(recorders[witHab.pre].app, ports[witHab.name]["http"])

        receiptor = crew.start(Receiptor, hby=palHby)
        assert list(crew.get(receiptor.receipt(palHab.pre))) == [witHab.pre for witHab in witHabs]
        propagated = {}
        for wit, recorder in recorders.items():
            for request in recorder.requests:
                assert request.headers["CESR-DESTINATION"] == wit
            propagated[wit] = recorder.streams("/")[-1]  # receipts follow any introductions
        wigers = palHab.db.wigs.get(keys=(serder.preb, serder.saidb))
        assert {wiger.index for wiger in wigers} == {0, 1}

        expected = {
            witHabs[0].pre: {1},
            witHabs[1].pre: {0},
            witHabs[2].pre: {0, 1},
        }
        assert propagated.keys() == expected.keys()
        for wit, msg in propagated.items():
            ims = bytearray(msg)
            rserder = SerderKERI(raw=ims)
            del ims[:rserder.size]
            attachmentSize = len(ims)
            counter = Counter(qb64b=ims, strip=True, version=version)
            assert counter.name == Codens.WitnessIdxSigs
            if version == Vrsn_1_0:
                assert counter.count == len(expected[wit])
            else:
                assert counter.count == (attachmentSize - len(counter.qb64b)) // 4
            indices = set()
            while ims:
                indices.add(Siger(qb64b=ims, strip=True).index)
            assert indices == expected[wit]


def test_witness_receiptor(seeder, witnessPorter):
    with openHby(name="wan1", salt=Salter(raw=b'wann-the-witness').qb64) as wanHby, \
            openHby(name="wil1", salt=Salter(raw=b'will-the-witness').qb64) as wilHby, \
            openHby(name="wes1", salt=Salter(raw=b'wess-the-witness').qb64) as wesHby, \
            openHby(name="pal1", salt=Salter(raw=b'0123456789abcdef').qb64) as palHby, \
            crewing() as crew:

        witnessPorts, witnessUrls = witnessPorter("wan", "wil", "wes")
        wanHab, wilHab, wesHab = [
            crew.witness(alias=alias, hby=hby,
                         tcpPort=witnessPorts[alias]["tcp"],
                         httpPort=witnessPorts[alias]["http"]).hab
            for alias, hby in (("wan", wanHby), ("wil", wilHby), ("wes", wesHby))]
        seeder.seedWitEnds(palHby.db, witHabs=[wanHab, wilHab, wesHab],
                           protocols=[Schemes.tcp], witnessUrls=witnessUrls)

        palHab = palHby.makeHab(name="pal", wits=[wanHab.pre, wilHab.pre], transferable=True)
        receiptor = crew.start(WitnessReceiptor, hby=palHby)

        def receipted(habs):
            ser = palHab.kever.serder
            return all(len(hab.db.wigs.get(keys=(ser.preb, ser.saidb))) == len(habs)
                       for hab in habs)

        crew.get(receiptor.receipt(pre=palHab.pre))
        crew.wait(lambda: receipted([wanHab, wilHab]), what="both witnesses hold both receipts")

        # Controller should send endpoints between witnesses.  Check for Endpoints for each other:
        assert wilHab.db.lans.get(keys=(wanHab.pre, Schemes.tcp)) is not None
        assert wanHab.db.lans.get(keys=(wilHab.pre, Schemes.tcp)) is not None

        palHab.rotate(adds=[wesHab.pre], framed=True)
        crew.get(receiptor.receipt(pre=palHab.pre, sn=1))
        crew.wait(lambda: receipted([wanHab, wilHab, wesHab]),
                  what="all three witnesses hold all three receipts")


def test_receiptor_catches_up_added_witness(seeder, witnessPorter):
    """New here: upstream has no test that fails when an added witness is not
    given the earlier events, without which it cannot receipt the rotation."""
    with openHby(name="wan3", salt=Salter(raw=b'wann-the-witness').qb64) as wanHby, \
            openHby(name="wes3", salt=Salter(raw=b'wess-the-witness').qb64) as wesHby, \
            openHby(name="pal3", salt=Salter(raw=b'0123456789abcdef').qb64) as palHby, \
            crewing() as crew:

        witnessPorts, witnessUrls = witnessPorter("wan", "wes")
        wanHab, wesHab = [
            crew.witness(alias=alias, hby=hby,
                         tcpPort=witnessPorts[alias]["tcp"],
                         httpPort=witnessPorts[alias]["http"]).hab
            for alias, hby in (("wan", wanHby), ("wes", wesHby))]
        seeder.seedWitEnds(palHby.db, witHabs=[wanHab, wesHab],
                           protocols=[Schemes.http], witnessUrls=witnessUrls)

        palHab = palHby.makeHab(name="pal", wits=[wanHab.pre], transferable=True)
        receiptor = crew.start(Receiptor, hby=palHby)
        assert list(crew.get(receiptor.receipt(palHab.pre))) == [wanHab.pre]

        palHab.interact()
        assert list(crew.get(receiptor.receipt(palHab.pre))) == [wanHab.pre]
        assert palHab.pre not in wesHab.kevers

        palHab.rotate(adds=[wesHab.pre], framed=True)
        assert list(crew.get(receiptor.receipt(palHab.pre))) == [wanHab.pre, wesHab.pre]
        assert wesHab.kevers[palHab.pre].sn == 2
        crew.wait(lambda: crew.running("HttpClient") == 0, what="clients removed")


def test_witness_sender(seeder, witnessPorter):
    with openHby(name="wan2", salt=Salter(raw=b'wann-the-witness').qb64) as wanHby, \
            openHby(name="wil2", salt=Salter(raw=b'will-the-witness').qb64) as wilHby, \
            openHby(name="wes2", salt=Salter(raw=b'wess-the-witness').qb64) as wesHby, \
            openHby(name="pal2", salt=Salter(raw=b'0123456789abcdef').qb64) as palHby, \
            crewing() as crew:

        witnessPorts, witnessUrls = witnessPorter("wan", "wil", "wes")
        witHabs = [crew.witness(alias=alias, hby=hby,
                                tcpPort=witnessPorts[alias]["tcp"],
                                httpPort=witnessPorts[alias]["http"]).hab
                   for alias, hby in (("wan", wanHby), ("wil", wilHby), ("wes", wesHby))]
        seeder.seedWitEnds(palHby.db, witHabs=witHabs,
                           protocols=[Schemes.tcp], witnessUrls=witnessUrls)

        palHab = palHby.makeHab(name="pal", wits=[hab.pre for hab in witHabs], transferable=True)
        publisher = crew.start(WitnessPublisher, hby=palHby)

        serder, _, _ = palHab.getOwnEvent(sn=0)
        msg = palHab.msgOwnEvent(sn=0, framed=True, gvrsn=serder.pvrsn)
        crew.get(publisher.publish(pre=palHab.pre, msg=msg))

        for hab in witHabs:
            crew.wait(lambda: palHab.pre in hab.kevers, what=f"event at {hab.name}")


def test_witness_publisher_removes_completed_messengers(seeder, witnessPorter):
    with openHby(name="publisher-lifecycle", temp=True) as hby, crewing() as crew:
        first_wit = hby.makeHab(name="first-witness", transferable=False)
        second_wit = hby.makeHab(name="second-witness", transferable=False)
        hab = hby.makeHab(name="controller", wits=[first_wit.pre, second_wit.pre])
        ports, urls = witnessPorter(first_wit.name, second_wit.name)
        seeder.seedWitEnds(hby.db, witHabs=[first_wit, second_wit],
                           protocols=[Schemes.http], witnessUrls=urls)
        first, second = Recorder(), Recorder()
        crew.http(second.app, ports[second_wit.name]["http"])  # the first witness is down

        publisher = crew.start(WitnessPublisher, hby=hby)
        evt = dict(pre=hab.pre, said=hab.pre, msg=hab.msgOwnInception())
        assert crew.running("Messenger") == 0

        publishing = publisher.publish(**evt)
        crew.wait(lambda: second.requests and crew.running("Messenger") == 1,
                  what="second messenger finished and removed")
        assert not first.requests
        assert crew.pending(publishing)

        crew.http(first.app, ports[first_wit.name]["http"])  # the first witness is back
        assert crew.get(publishing) is True
        assert first.requests
        crew.wait(lambda: crew.running("Messenger") == 0, what="first messenger removed")
        assert crew.alive(publisher)


def test_witness_publisher_skipped_request_does_not_remain_active():
    with openHby(name="publisher-skipped", temp=True) as hby, crewing() as crew:
        publisher = crew.start(WitnessPublisher, hby=hby)
        assert crew.get(publisher.publish(pre="missing", msg=b"event")) is False  # not published
        assert crew.alive(publisher)


def test_witness_publisher_completes_without_witnesses():
    with openHby(name="publisher-no-witnesses", temp=True) as hby, crewing() as crew:
        hab = hby.makeHab(name="controller", wits=[])
        publisher = crew.start(WitnessPublisher, hby=hby)
        evt = dict(pre=hab.pre, said=hab.pre, msg=hab.msgOwnInception())
        assert crew.get(publisher.publish(**evt)) is True


def test_witness_inquisitor(mockHelpingNowUTC, seeder, witnessPorter):
    with openHby(name="wan3", salt=Salter(raw=b'wann-the-witness').qb64) as wanHby, \
            openHby(name="wil3", salt=Salter(raw=b'will-the-witness').qb64) as wilHby, \
            openHby(name="wes3", salt=Salter(raw=b'wess-the-witness').qb64) as wesHby, \
            openHby(name="pal3", salt=Salter(raw=b'0123456789abcdef').qb64) as palHby, \
            openHby(name="qin3", salt=Salter(raw=b'abcdef0123456789').qb64) as qinHby, \
            crewing() as crew:
        witnessPorts, witnessUrls = witnessPorter("wan", "wil", "wes")
        witHabs = [crew.witness(alias=alias, hby=hby,
                                tcpPort=witnessPorts[alias]["tcp"],
                                httpPort=witnessPorts[alias]["http"]).hab
                   for alias, hby in (("wan", wanHby), ("wil", wilHby), ("wes", wesHby))]
        wits = [hab.pre for hab in witHabs]
        for hby in (palHby, qinHby):
            seeder.seedWitEnds(hby.db, witHabs=witHabs,
                               protocols=[Schemes.tcp], witnessUrls=witnessUrls)

        palHab = palHby.makeHab(name="pal", wits=wits, transferable=True)
        qinHab = qinHby.makeHab(name="qin", wits=wits, transferable=True)

        receipting = [crew.start(WitnessReceiptor, hby=hby).receipt(pre=hab.pre)
                      for hby, hab in ((palHby, palHab), (qinHby, qinHab))]
        for reply in receipting:
            crew.get(reply)

        def receipts(hab):
            ser = hab.kever.serder
            return [len(witHab.db.wigs.get(keys=(ser.preb, ser.saidb))) for witHab in witHabs]

        crew.wait(lambda: receipts(palHab) + receipts(qinHab) == [3] * 6,
                  what="every witness holds every receipt")

        stamp = nowIso8601()
        for hby, hab, other in ((qinHby, qinHab, palHab), (palHby, palHab, qinHab)):
            inquisitor = crew.start(WitnessInquisitor, hby=hby)
            crew.get(inquisitor.query(src=hab.pre, pre=other.pre, stamp=stamp,
                                      wits=other.kever.wits, kind=Kinds.json))

        crew.wait(lambda: palHab.pre in qinHab.kevers and qinHab.pre in palHab.kevers,
                  what="answers to both queries")


def test_witness_inquisitor_v2(mockHelpingNowUTC, seeder, witnessPorter):

    with openHby(name="wan3", salt=Salter(raw=b'wann-the-witness').qb64) as wanHby, \
            openHby(name="wil3", salt=Salter(raw=b'will-the-witness').qb64) as wilHby, \
            openHby(name="wes3", salt=Salter(raw=b'wess-the-witness').qb64) as wesHby, \
            openHby(name="pal3", salt=Salter(raw=b'0123456789abcdef').qb64) as palHby, \
            openHby(name="qin3", salt=Salter(raw=b'abcdef0123456789').qb64) as qinHby, \
            crewing() as crew:
        cf = {
            "kram": {
                "enabled": True,
                "denials": [],
                "caches": {
                    "~": [1000, 5000, 60000, 300000, 5000, 60000, 300000]
                }
            }
        }

        for hby in (wanHby, wilHby, wesHby):
            hby.cf.put(cf)

        witnessPorts, witnessUrls = witnessPorter("wan", "wil", "wes")
        witHabs = [crew.witness(alias=alias, hby=hby,
                                tcpPort=witnessPorts[alias]["tcp"],
                                httpPort=witnessPorts[alias]["http"]).hab
                   for alias, hby in (("wan", wanHby), ("wil", wilHby), ("wes", wesHby))]
        wits = [hab.pre for hab in witHabs]
        for hby in (palHby, qinHby):
            seeder.seedWitEnds(hby.db, witHabs=witHabs,
                               protocols=[Schemes.tcp], witnessUrls=witnessUrls)

        palHab = palHby.makeHab(name="pal", wits=wits, transferable=True)
        qinHab = qinHby.makeHab(name="qin", wits=wits, transferable=True)

        receipting = [crew.start(WitnessReceiptor, hby=hby).receipt(pre=hab.pre)
                      for hby, hab in ((palHby, palHab), (qinHby, qinHab))]
        for reply in receipting:
            crew.get(reply)

        def receipts(hab):
            ser = hab.kever.serder
            return [len(witHab.db.wigs.get(keys=(ser.preb, ser.saidb))) for witHab in witHabs]

        crew.wait(lambda: receipts(palHab) + receipts(qinHab) == [3] * 6,
                  what="every witness holds every receipt")

        stamp = nowIso8601()
        for hby, hab, other in ((qinHby, qinHab, palHab), (palHby, palHab, qinHab)):
            inquisitor = crew.start(WitnessInquisitor, hby=hby)
            crew.get(inquisitor.query(src=hab.pre, pre=other.pre, stamp=stamp,
                                      wits=other.kever.wits, kind=Kinds.json))

        crew.wait(lambda: palHab.pre in qinHab.kevers and qinHab.pre in palHab.kevers,
                  what="answers to both queries")

        expected_senders = [palHab.pre, qinHab.pre]
        kram_entries = [(keys, cache)
                        for hby in (wanHby, wilHby, wesHby)
                        for keys, cache in hby.db.kramMSGC.getTopItemIter()
                        if keys[0] in expected_senders]

        senders = []
        for keys, cache in kram_entries:
            senders.append(keys[0])
            assert keys[0] in expected_senders
            assert cache.mdt == stamp
            assert cache.d == 1000

        assert len(senders) == len(expected_senders)
        assert palHab.pre in senders
        assert qinHab.pre in senders


def test_messenger_prefers_https():
    """Verify messengerFrom and streamMessengerFrom prefer HTTPS over HTTP.

    Regression test for https://github.com/WebOfTrust/keripy/issues/1008
    """
    from unittest.mock import MagicMock, patch
    from keri.app.agenting import messengerFrom, streamMessengerFrom

    hab = MagicMock()
    pre = "EtyPSuUjLyLdXAtGMrsTt0-ELyWeU8fJcymHiGOfuaSA"

    # Both HTTP and HTTPS available
    urls = {
        Schemes.http: "http://example.com:5632",
        Schemes.https: "https://example.com:5643",
    }

    with patch("keri.app.agenting.HTTPMessenger") as MockHTTP:
        messengerFrom(hab, pre, urls)
        MockHTTP.start.assert_called_once()
        call_url = MockHTTP.start.call_args[1]["url"]
        assert call_url == "https://example.com:5643", f"Expected HTTPS URL, got {call_url}"

    with patch("keri.app.agenting.HTTPStreamMessenger") as MockStream:
        streamMessengerFrom(hab, pre, urls, msg=b"test")
        MockStream.start.assert_called_once()
        call_url = MockStream.start.call_args[1]["url"]
        assert call_url == "https://example.com:5643", f"Expected HTTPS URL, got {call_url}"

    # Only HTTP available - should still work
    http_only = {Schemes.http: "http://example.com:5632"}

    with patch("keri.app.agenting.HTTPMessenger") as MockHTTP:
        messengerFrom(hab, pre, http_only)
        call_url = MockHTTP.start.call_args[1]["url"]
        assert call_url == "http://example.com:5632"

    # Only HTTPS available - should still work
    https_only = {Schemes.https: "https://example.com:5643"}

    with patch("keri.app.agenting.HTTPStreamMessenger") as MockStream:
        streamMessengerFrom(hab, pre, https_only, msg=b"test")
        call_url = MockStream.start.call_args[1]["url"]
        assert call_url == "https://example.com:5643"


def test_telquery_uses_pre_not_wits(monkeypatch, unused_tcp_port):
    """Test that WitnessInquisitor.telquery asks the endpoints of `pre`
    instead of picking from `wits`, matching KERIA behavior.

    Regression test for issue #1160: kli admit fails when issuer has no witness
    because telquery was called with wits=[] (empty list) instead of pre=issr.
    When wits is an empty list, random.choice([]) raises IndexError.
    When pre is provided, WitnessInquisitor resolves endpoints via
    hab.endsFor(pre=pre) which works for issuers with or without witnesses.
    """
    with openHby(name="test", temp=True) as hby, crewing() as crew:
        hab = hby.makeHab(name="test")
        assert not hab.kever.wits  # so only the endpoints of pre can be asked

        issuer = Recorder()
        crew.http(issuer.app, unused_tcp_port)
        asked = []

        def endsFor(pre):
            asked.append(pre)
            return {Roles.controller: {pre: {Schemes.http: f"http://127.0.0.1:{unused_tcp_port}"}}}

        monkeypatch.setattr(hab, "endsFor", endsFor)
        witq = crew.start(WitnessInquisitor, hby=hby)

        issr_pre = hab.pre  # use hab's own prefix as a stand-in issuer
        ri = "EAbcdefghijklmnopqrstuvwxyz012345678901234567"
        acdc_said = "EBcdefghijklmnopqrstuvwxyz0123456789012345678"

        # Call telquery with pre= (the fix) instead of wits=
        witq.telquery(src=hab.pre, pre=issr_pre, ri=ri, i=acdc_said)

        def queries():
            """Queries the endpoint got, leaving out our introduction"""
            return [parsed.serder for stream in issuer.streams()
                    for parsed in Parser(version=hby.version).parse(ims=stream, processive=False)
                    if parsed.serder.ilk == Ilks.qry]

        crew.wait(queries, what="query at the issuer's endpoint")
        assert set(asked) == {issr_pre}
        serder, = queries()
        assert serder.ked["i"] == hab.pre
        assert serder.ked["r"] == "tels"
        assert serder.ked["q"]["i"] == acdc_said
        assert serder.ked["q"]["ri"] == ri
