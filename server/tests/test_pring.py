import time
from concurrent.futures import CancelledError
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from app import main, settings
from app.tracking import Fix, Place, locate, timeline

HOME, WORK = Place(1, "Home", 40.0, -75.0, 100), Place(2, "Work", 40.05, -75.0, 120)
MIN = 60_000


def walk(start, legs, step=15_000):
    """legs: (minutes, from_lat, to_lat)"""
    out, t = [], start
    for minutes, a, b in legs:
        n = int(minutes * MIN / step)
        for i in range(n):
            out.append(Fix(t, a + (b - a) * i / n + (0.00005 if i % 2 else 0), -75.0, 8, 10.0 if a != b else 0.0))
            t += step
    return out


def test_timeline_stays_and_trip():
    f = walk(0, [(60, 40.0, 40.0), (10, 40.0, 40.05), (30, 40.05, 40.05), (5, 40.05, 40.09), (20, 40.09, 40.09)])
    s = timeline(f, [HOME, WORK], 75, 5 * MIN)
    assert [(x["kind"], x.get("name")) for x in s] == [
        ("stay", "Home"), ("trip", None), ("stay", "Work"), ("trip", None), ("stay", None)]
    assert abs(s[0]["end"] - s[0]["start"] - 60 * MIN) < MIN
    assert abs(s[2]["end"] - s[2]["start"] - 30 * MIN) < MIN
    assert 5000 < s[1]["distance_m"] < 5800


def test_one_bad_fix_does_not_end_a_stay():
    f = walk(0, [(30, 40.0, 40.0)])
    f[50] = Fix(f[50].ts, 40.02, -75.0, 10)
    s = timeline(f, [HOME], 75, 5 * MIN)
    assert len(s) == 1 and s[0]["name"] == "Home"


def test_gap():
    f = walk(0, [(10, 40.0, 40.0)]) + walk(60 * MIN, [(10, 40.05, 40.05)])
    assert [x["kind"] for x in timeline(f, [HOME, WORK], 75, 5 * MIN)] == ["stay", "gap", "stay"]
    # Silent, but in the same place afterwards: still one stay.
    f = walk(0, [(10, 40.0, 40.0)]) + walk(60 * MIN, [(10, 40.0, 40.0)])
    assert [x["kind"] for x in timeline(f, [HOME], 75, 5 * MIN)] == ["stay"]


def test_locate():
    f = [Fix(0, 40, -75), Fix(10_000, 41, -75)]
    assert locate(f, 5000)["lat"] == 40.5 and locate(f, 5000)["kind"] == "interpolated"
    assert locate(f, 99_000)["kind"] == "last_known" and locate(f, -1) is None


H = {"X-Pring": "1"}


@contextmanager
def socket(c, headers):
    """The test client sometimes cancels its own task while closing; that is not a server error."""
    done = False
    try:
        with c.websocket_connect("/api/ws", headers=headers) as ws:
            yield ws
            done = True
    except CancelledError:
        if not done:
            raise


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr("app.db.DATA_DIR", tmp_path)
    main.attempts.clear()
    with TestClient(main.app, headers=H) as c:
        code = main.db.one("SELECT value FROM kv")["value"]
        body = {"name": "Brad", "username": "brad", "password": "correct horse"}
        assert c.post("/api/setup", json=body | {"code": "nope"}).status_code == 403
        assert c.post("/api/setup", json=body | {"code": code.lower()}).status_code == 200
        assert c.post("/api/setup", json=body | {"code": code}).status_code == 409
        yield c


def connect(c, uid):
    code = c.post(f"/api/people/{uid}/pair-code", json={"origin": "https://x.test"}).json()["code"]
    r = c.post("/api/pair", json={"code": code, "kind": "device", "label": "Pixel"})
    assert r.status_code == 200
    assert c.post("/api/pair", json={"code": code, "kind": "device"}).status_code == 403  # single use
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_auth(c):
    anon = TestClient(main.app)
    assert anon.get("/api/state").status_code == 401
    assert anon.get("/tiles/0/0/0.png").status_code == 401
    assert c.post("/api/places", json={"name": "x", "lat": 1, "lon": 1}, headers={"X-Pring": "0"}).status_code == 403
    assert anon.post("/api/login", json={"username": "brad", "password": "bad"}).status_code == 401
    assert anon.post("/api/login", json={"username": "BRAD", "password": "correct horse"}).status_code == 200


def test_flow(c):
    kid = c.post("/api/people", json={"name": "Sam"}).json()["id"]
    brad, sam = connect(c, 1), connect(c, kid)
    assert c.put("/api/config", json={}, headers=brad).status_code == 403  # a phone is never admin
    assert c.post("/api/places", json={"name": "Home", "lat": 40, "lon": -75, "radius": 100}).status_code == 200

    now = int(time.time() * 1000)
    pts = [{"ts": f.ts, "lat": f.lat, "lon": f.lon, "acc": 5, "speed": f.speed}
           for f in walk(now - 100 * MIN, [(40, 40.02, 40.02), (10, 40.02, 40.0), (50, 40.0, 40.0)])]
    for _ in range(2):  # a resend changes nothing
        r = c.post("/api/points", json={"points": pts, "battery": 50}, headers=sam)
        assert r.status_code == 200 and r.json()["config"]["ping_interval_s"] == 15
    p = c.get("/api/state").json()["people"][1]
    assert p["spot"]["name"] == "Home" and p["battery"] == 50
    assert abs(now - p["spot"]["since"] - 50 * MIN) < 2 * MIN
    h = c.get(f"/api/people/{kid}/history", params={"start": now - 86_400_000, "end": now}).json()
    assert len(h["points"]) == len(pts) and [s["kind"] for s in h["segments"]] == ["stay", "trip", "stay"]
    assert h["segments"][-1]["ongoing"]
    a = c.get(f"/api/people/{kid}/at", params={"ts": now - 80 * MIN}).json()
    assert abs(a["lat"] - 40.02) < 1e-3 and a["segment"]["kind"] == "stay"

    with socket(c, sam) as s, socket(c, brad) as b:
        assert s.receive_json()["type"] == "sync" and b.receive_json()["type"] == "sync"
        pid = c.post(f"/api/people/{kid}/ping", headers=brad).json()["id"]
        m = s.receive_json()
        assert m["type"] == "ping" and m["ping"] == {"id": pid, "from_name": "Brad", "created": m["ping"]["created"]}
        c.post(f"/api/pings/{pid}", json={"state": "answered"}, headers=sam)
        assert main.db.one("SELECT answered FROM pings")["answered"]

        sid = "0123456789abcdef"
        for _ in range(2):
            assert c.post("/api/sos", json={"id": sid, "lat": 40, "lon": -75}, headers=sam).status_code == 200
        m = b.receive_json()
        assert m["type"] == "sos" and m["sos"]["name"] == "Sam" and len(m["sos"]["people"]) == 1
        assert c.post(f"/api/sos/{sid}/end", headers=brad).status_code == 403
        r = c.post(f"/api/sos/{sid}/reply", json={"state": "responding"}, headers=brad).json()
        assert r["people"][0]["responding"]
        assert c.post(f"/api/sos/{sid}/end", headers=sam).json()["ended"]
        assert c.post("/api/sos", json={"id": sid}, headers=sam).json()["ended"]  # a late retry can't reopen it
    assert c.delete(f"/api/people/{kid}").status_code == 200
    assert c.post("/api/points", json={"points": []}, headers=sam).status_code == 401


def test_ha(c):
    code = c.post("/api/ha/pair-code", json={"origin": "https://x.test"}).json()["code"]
    t = c.post("/api/pair", json={"code": code, "kind": "ha"}).json()["token"]
    ha = {"Authorization": "Bearer " + t}
    assert c.get("/api/state", headers=ha).status_code == 200
    assert c.post("/api/places", json={"name": "x", "lat": 1, "lon": 1}, headers=ha).status_code == 403
    with socket(c, ha) as w:
        assert w.receive_json()["type"] == "state"
        tid = c.get("/api/ha/connections").json()[0]["id"]
        c.delete("/api/ha/connections/" + tid)
    assert c.get("/api/state", headers=ha).status_code == 401


def test_family_look_and_browser_help(c):
    assert c.get("/api/state").json()["people"][0]["avatar"] == "bear"
    assert c.put("/api/me/look", json={"avatar": "mom-3", "color": "#D6452F"}).status_code == 200
    assert c.put("/api/me/look", json={"avatar": "<svg>", "color": "#D6452F"}).status_code == 422
    assert c.get("/api/state").json()["people"][0]["avatar"] == "mom-3"
    c.post("/api/places", json={"name": "Grandma's house", "lat": 1, "lon": 1})
    c.post("/api/places", json={"name": "Elm Street School", "lat": 2, "lon": 1})
    assert {p["name"][0]: p["icon"] for p in c.get("/api/state").json()["places"]} == {"E": "school", "G": "home"}
    phone = connect(c, 1)
    c.post("/api/points", json={"points": [{"ts": int(time.time() * 1000), "lat": 40, "lon": -75}]}, headers=phone)
    s = c.post("/api/sos", json={"id": "f" * 32}).json()
    assert s["lat"] == 40 and not s["ended"]


def test_upgrade_from_1_0(tmp_path):
    import sqlite3
    from app.db import DB
    f = tmp_path / "old.db"
    old = sqlite3.connect(f)
    old.executescript("""CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, username TEXT, pw_hash TEXT,
      admin INTEGER, color TEXT NOT NULL, created INTEGER NOT NULL);
      CREATE TABLE places(id INTEGER PRIMARY KEY, name TEXT NOT NULL, lat REAL, lon REAL, radius REAL);
      INSERT INTO users VALUES(1,'Brad','b',NULL,1,'#0B7A75',1),(2,'Sam',NULL,NULL,0,'#123456',1);
      INSERT INTO places VALUES(1,'Home',1,1,100);""")
    old.close()
    for _ in range(2):
        d = DB(f)
        assert [(u["color"], u["avatar"]) for u in d.all("SELECT * FROM users")] == [("#1769C7", "bear"), ("#123456", "bunny")]
        assert d.one("SELECT icon FROM places")["icon"] == "home"
        d.c.close()
