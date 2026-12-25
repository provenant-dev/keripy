# -*- encoding: utf-8 -*-
"""
keri.app.querying module

"""
from keri.kering import Ilks, Roles, Schemes, Vrsn_1_0, Vrsn_2_0, Kinds
from keri.app import KeyStateNoticer, SeqNoQuerier, AnchorQuerier, openHby

from keri.core import SerderKERI, Parser, Kevery
from keri.db import dgKey

from tests.crewing import Recorder, crewing


class Asked:
    """Queries that reached the subject's endpoint, oldest first"""

    def __init__(self, version):
        self.recorder = Recorder()
        self.version = version

    def queries(self):
        found = []
        for stream in self.recorder.streams("/"):
            for parsed in Parser(version=self.version).parse(ims=stream, framed=True,
                                                             processive=False) or []:
                if parsed.serder.ilk == Ilks.qry:
                    found.append(parsed.serder)
        return found


def checkQuerying(crew, hby, hby1, inqHab, subHab, asked, **kwa):
    """Runs every querier against a subject whose endpoint only listens.

    asked is what that endpoint received. kwa are the version and kind of queries.
    """
    ends = dict(hby=hby, hab=inqHab, pre=subHab.pre)
    version = kwa.get("version", Vrsn_1_0)

    def query(route, count):
        """Wait until the subject was sent count queries, and return the last"""
        serder = crew.wait(lambda: len(asked.queries()) >= count and asked.queries()[-1],
                           what=f"query {count}")
        assert len(asked.queries()) == count
        assert serder.pvrsn == version
        assert serder.kind == kwa.get("kind", Kinds.json)
        assert serder.ked["r"] == route
        assert serder.ked["q"]["i"] == subHab.pre
        return serder.ked["q"]

    def saved():
        """The notice that the subject's key state was saved"""
        return dict(kin="keyStateSaved", ksn=subHab.kever.state()._asdict())

    # What we have is up to date, so the notice ends the wait
    hby.kvy.cues.clear()
    noticer = crew.start(KeyStateNoticer, cues=hby.kvy.cues, **ends, **kwa)
    noticing = noticer.query()
    q = query("ksn", 1)
    assert q["s"] == q["fn"] == "0"
    assert crew.pending(noticing)
    hby.kvy.cues.append(saved())
    crew.get(noticing)
    assert len(hby.kvy.cues) == 0
    assert crew.alive(noticer)
    crew.wait(lambda: crew.running("WitnessInquisitor") == 0, what="inquisitor removed")

    # We are behind, so the notice makes it ask for the logs and wait for them
    rot = subHab.rotate(framed=True, version=version, kind=subHab.iserder.kind, gvrsn=version)
    noticer = crew.start(KeyStateNoticer, cues=hby.kvy.cues, **ends, **kwa)
    noticing = noticer.query()
    query("ksn", 2)
    hby.kvy.cues.append(saved())
    q = query("logs", 3)
    assert q["s"] == q["fn"] == "0"
    assert len(hby.kvy.cues) == 0
    assert crew.pending(noticing)
    Parser(version=version).parseOne(ims=bytearray(rot), kvy=inqHab.kvy)
    crew.get(noticing)

    # A sequence number that we do not have yet
    q = crew.start(SeqNoQuerier, sn=5, **ends, **kwa)
    waiting = q.query()
    q = query("logs", 4)
    assert (q["fn"], q["s"]) == ("0", "5")
    assert crew.pending(waiting)

    q = crew.start(SeqNoQuerier, fn=2, sn=4, **ends, **kwa)
    waiting = q.query()
    q = query("logs", 5)
    assert (q["fn"], q["s"]) == ("2", "4")
    assert crew.pending(waiting)

    # An anchor that does not exist yet
    anchorer = crew.start(AnchorQuerier, anchor={'s': '5'}, **ends, **kwa)
    waiting = anchorer.query()
    assert query("logs", 6)["a"] == {'s': '5'}
    assert crew.pending(waiting)

    # A sequence number that we already have needs no question
    crew.get(crew.start(SeqNoQuerier, sn=1, **ends, **kwa).query())

    # Nobody knows where to ask about an unknown AID, so these ask nothing and wait
    ends["pre"] = "ExxCHAI9bkl50F5SCKl2AWQbFGKeJtz0uxM2diTMxMQA"
    for unknown in (crew.start(SeqNoQuerier, sn=1, **ends, **kwa),
                    crew.start(AnchorQuerier, anchor={'s': '5'}, **ends, **kwa)):
        assert crew.pending(unknown.query())
        assert crew.alive(unknown)
    assert len(asked.queries()) == 6


def endpoint(crew, inqHab, subHab, port, version, **kwa):
    """Tell the inquisitor where to ask the subject, and listen there"""
    kwa.update(version=version, gvrsn=version)
    parser = Parser(version=version)
    parser.parse(ims=bytearray(subHab.msgOwnInception(framed=True, gvrsn=version)), kvy=inqHab.kvy)
    for msg in (subHab.makeEndRole(eid=subHab.pre, role=Roles.controller, **kwa),
                subHab.makeLocScheme(url=f"http://127.0.0.1:{port}", scheme=Schemes.http, **kwa)):
        inqHab.psr.parse(ims=bytearray(msg))
    asked = Asked(version)
    crew.http(asked.recorder.app, port)
    return asked


def test_querying(unused_tcp_port):
    with openHby(version=Vrsn_1_0) as hby, \
            openHby(version=Vrsn_1_0) as hby1, \
            crewing() as crew:
        v1 = dict(version=Vrsn_1_0, kind=Kinds.json)
        inqHab = hby.makeHab(name="inquisitor", **v1)
        subHab = hby1.makeHab(name="subject", **v1)
        asked = endpoint(crew, inqHab, subHab, unused_tcp_port, Vrsn_1_0, kind=Kinds.json)

        checkQuerying(crew, hby, hby1, inqHab, subHab, asked, gvrsn=Vrsn_1_0, **v1)


def test_querying_v2(unused_tcp_port):
    with openHby() as hby, \
            openHby() as hby1, \
            crewing() as crew:
        inqHab = hby.makeHab(name="inquisitor", kind=Kinds.cesr)
        subHab = hby1.makeHab(name="subject", kind=Kinds.cesr)
        asked = endpoint(crew, inqHab, subHab, unused_tcp_port, Vrsn_2_0, kind=Kinds.cesr)

        checkQuerying(crew, hby, hby1, inqHab, subHab, asked,
                      version=Vrsn_2_0, kind=Kinds.cesr, gvrsn=Vrsn_2_0)

        # KRAM assertions for a v2 query parsed by the receiver
        icp = inqHab.msgOwnInception(framed=True)
        Parser().parseOne(ims=bytearray(icp), kvy=hby1.kvy)
        assert inqHab.pre in hby1.kevers

        qry = inqHab.query(subHab.pre, route="ksn", src=inqHab.pre,
                           kind=Kinds.cesr)
        serder = SerderKERI(raw=qry)
        assert serder.pvrsn == Vrsn_2_0
        assert serder.gvrsn == Vrsn_2_0
        assert serder.kind == Kinds.cesr

        cf = {
            "kram": {
                "enabled": True,
                "denials": [],
                "caches": {
                    "~": [1000, 5000, 60000, 300000, 5000, 60000, 300000]
                }
            }
        }

        hby1.cf.put(cf)
        kvy = Kevery(db=hby1.db, cf=hby1.cf, enableKram=True, lax=False, local=False)
        assert kvy.kramer.enabled is True

        Parser().parse(ims=bytearray(qry), kvy=kvy)
        cache = hby1.db.kramMSGC.get(keys=(inqHab.pre, serder.said))
        assert cache is not None
        assert cache.mdt == serder.stamp
        assert cache.d == 1000


def test_query_not_found_escrow():
    with openHby(version=Vrsn_1_0) as hby, \
            openHby(version=Vrsn_1_0) as hby1:
        inqHab = hby.makeHab(name="inquisitor", version=Vrsn_1_0, kind=Kinds.json)
        subHab = hby1.makeHab(name="subject", version=Vrsn_1_0, kind=Kinds.json)

        icp = inqHab.msgOwnInception(framed=True, gvrsn=Vrsn_1_0)
        subHab.psr.parseOne(ims=icp)
        assert inqHab.pre in subHab.kevers

        qry = inqHab.query(subHab.pre, route="/foo", src=inqHab.pre, version=Vrsn_1_0, kind=Kinds.json, gvrsn=Vrsn_1_0)
        serder = SerderKERI(raw=qry)
        dgkey = dgKey(inqHab.pre, serder.saidb)

        subHab.db.evts.put(keys=(inqHab.pre, serder.saidb), val=serder)
        subHab.db.qnfs.add(keys=(inqHab.pre, serder.said), val=serder.saidb)

        subHab.kvy.processQueryNotFound()
        assert subHab.db.qnfs.get(dgkey) == []
