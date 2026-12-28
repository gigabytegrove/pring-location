import json
import time
from concurrent.futures import CancelledError
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from app import main, settings
from app.db import DB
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
def socket(c, headers, query=""):
    """The test client sometimes cancels its own task while closing; that is not a server error."""
    done = False
    try:
        with c.websocket_connect("/api/ws" + query, headers=headers) as ws:
            yield ws
            done = True
    except CancelledError:
        if not done:
            raise


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr("app.db.DATA_DIR", tmp_path)
    monkeypatch.setattr("app.backup.DATA_DIR", tmp_path)
    monkeypatch.setattr("app.backup.BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(settings, "BACKUP_DIR", tmp_path / "backups")
    main.attempts.clear()
    with TestClient(main.app, headers=H) as c:
        code = main.db.one("SELECT value FROM kv WHERE key='setup_code'")["value"]
        body = {"name": "Alex", "username": "alex", "password": "correct horse"}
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
    assert anon.post("/api/login", json={"username": "alex", "password": "bad"}).status_code == 401
    assert anon.post("/api/login", json={"username": "ALEX", "password": "correct horse"}).status_code == 200


def test_flow(c):
    kid = c.post("/api/people", json={"name": "Sam"}).json()["id"]
    alex, sam = connect(c, 1), connect(c, kid)
    assert c.put("/api/config", json={}, headers=alex).status_code == 403  # a phone is never admin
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

    with socket(c, sam) as s, socket(c, alex) as b:
        assert s.receive_json()["type"] == "sync" and b.receive_json()["type"] == "sync"
        pid = c.post(f"/api/people/{kid}/ping", headers=alex).json()["id"]
        m = s.receive_json()
        assert m["type"] == "ping" and m["ping"] == {"id": pid, "from_name": "Alex", "created": m["ping"]["created"], "loud": 0, "message": ""}
        c.post(f"/api/pings/{pid}", json={"state": "answered"}, headers=sam)
        assert main.db.one("SELECT answered FROM pings")["answered"]

        sid = "0123456789abcdef"
        for _ in range(2):
            assert c.post("/api/sos", json={"id": sid, "lat": 40, "lon": -75}, headers=sam).status_code == 200
        m = b.receive_json()
        assert m["type"] == "sos" and m["sos"]["name"] == "Sam" and len(m["sos"]["people"]) == 1
        assert c.post(f"/api/sos/{sid}/end", headers=alex).status_code == 403
        r = c.post(f"/api/sos/{sid}/reply", json={"state": "responding"}, headers=alex).json()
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
    assert c.post("/api/places", json={"name": "x", "lat": 1, "lon": 1}, headers=ha).status_code == 200
    assert c.get("/api/config", headers=ha).status_code in (403, 405) and c.get("/api/people", headers=ha).status_code == 403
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
      INSERT INTO users VALUES(1,'Alex','b',NULL,1,'#0B7A75',1),(2,'Sam',NULL,NULL,0,'#123456',1);
      INSERT INTO places VALUES(1,'Home',1,1,100);""")
    old.close()
    for _ in range(2):
        d = DB(f)
        assert [(u["color"], u["avatar"]) for u in d.all("SELECT * FROM users")] == [("#1769C7", "bear"), ("#123456", "bunny")]
        assert d.one("SELECT icon,owner FROM places") == {"icon": "home", "owner": 1}
        d.c.close()


def test_photo(c):
    import base64
    jpg = b"\xff\xd8\xff" + b"x" * 50 + b"\xff\xd9"
    put = lambda uid, raw, **k: c.put(f"/api/people/{uid}/photo", json={"jpeg": base64.b64encode(raw).decode()}, **k)
    assert put(1, b"<svg onload=alert(1)>").status_code == 400
    key = put(1, jpg).json()["avatar"]
    assert c.get("/api/state").json()["people"][0]["avatar"] == key
    r = c.get(f"/api/people/1/photo/{key[6:]}")
    assert r.content == jpg and r.headers["content-type"] == "image/jpeg" and "immutable" in r.headers["cache-control"]
    kid = c.post("/api/people", json={"name": "Sam"}).json()["id"]
    sam = connect(c, kid)
    assert put(1, jpg, headers=sam).status_code == 403 and put(kid, jpg, headers=sam).status_code == 200
    assert c.put("/api/me/look", json={"avatar": "photo-ffffffffffff", "color": "#D6452F"}).status_code == 400
    for a in ("initials", "sym-star", key):
        assert c.put("/api/me/look", json={"avatar": a, "color": "#D6452F"}).status_code == 200


def test_search(c, monkeypatch):
    import httpx
    asked, down = [], []

    def answer(req):
        asked.append(req)
        if req.url.host in down:
            raise httpx.ConnectError("down")
        if req.url.host == "photon.komoot.io":
            place = lambda name, lat, lon, **k: {"geometry": {"coordinates": [lon, lat]}, "properties": {"name": name, "osm_key": "shop", "osm_value": "supermarket", "city": "Atlanta", "state": "Georgia"} | k}
            return httpx.Response(200, json={"features": [
                place("Walmart Supercenter", 45.5, -122.6, city="Portland", state="Oregon"), place("Walmart Way", 33.71, -84.4, osm_key="highway", osm_value="residential"),
                place("Walmart Supercenter", 33.8, -84.4, street="Decatur Road", housenumber="2525", extent=[-84.401, 33.801, -84.399, 33.799]), place("Walmart Supercenter", 33.68, -84.41)]})
        return httpx.Response(200, json=[{"lat": "33.72", "lon": "-84.4", "name": "Elm School", "type": "school", "category": "amenity",
            "display_name": "Elm School, 1 Elm St", "boundingbox": ["33.719", "33.721", "-84.401", "-84.399"],
            "address": {"house_number": "1", "road": "Elm St", "town": "Elmville", "state": "Georgia"}}])
    main.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    phone = connect(c, 1)
    look = lambda **k: c.get("/api/search", params=k, headers=phone)
    assert look(q="ab").status_code == 400
    c.post("/api/points", json={"points": [{"ts": int(time.time() * 1000), "lat": 33.70123, "lon": -84.40456, "acc": 5}]}, headers=phone)
    # While typing: around where the person is, closest first, the street after the shops, and the other end of the country last.
    r = look(q="walmart", typing=1).json()
    assert [(x["name"], x["detail"]) for x in r] == [("Walmart Supercenter", "Atlanta, Georgia"), ("Walmart Supercenter", "2525 Decatur Road, Atlanta, Georgia"),
                                                     ("Walmart Way", "Atlanta, Georgia"), ("Walmart Supercenter", "Portland, Oregon")]
    assert r[0]["category"] == "store" and 2000 < r[0]["away_m"] < 3000 and "street" not in r[0]
    assert len(asked) == 1 and asked[0].url.host == "photon.komoot.io" and "33.70123" not in str(asked[0].url)  # only the rough area leaves the server
    look(q="walmart", typing=1)
    assert len(asked) == 1  # the repeat comes from memory
    assert look(q="walmart oregon", typing=1).json()[0]["detail"] == "Portland, Oregon"  # unless they say so
    assert look(q="walmart", typing=1, lat=45.5, lon=-122.6).json()[0]["detail"] == "Portland, Oregon"  # or look at the map there
    # Pressing Search asks the address service too. That one is never asked while typing.
    assert not [x for x in asked if x.url.host == "nominatim.openstreetmap.org"]
    r = look(q="elm school").json()
    assert r[0]["name"] == "Elm School" and r[0]["detail"] == "1 Elm St, Elmville, Georgia" and r[0]["icon"] == "school" and 80 <= r[0]["radius"] <= 150
    # Either service may be out.
    down.append("photon.komoot.io")
    assert look(q="elm school 2").json()[0]["name"] == "Elm School" and look(q="elm school 2", typing=1).status_code == 502
    down[:] = ["nominatim.openstreetmap.org"]
    main.searches.clear()
    assert look(q="walmart").json()[0]["name"] == "Walmart Supercenter"


def test_phone_map_socket(c):
    kid = c.post("/api/people", json={"name": "Sam"}).json()["id"]
    sam = connect(c, kid)
    with socket(c, sam, "?view=1") as v:
        assert v.receive_json()["type"] == "state"
        c.post(f"/api/people/{kid}/ping")
        assert v.receive_json()["type"] == "ping_update"  # rings on the command socket, not here


def test_manage(c, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "APK_PATH", tmp_path / "none.apk")
    assert c.get("/manage").status_code == 200
    s = c.get("/api/server").json()
    assert s["positions"] == 0 and s["apk_built"] is None and s["database_bytes"] > 0
    assert c.get("/api/server", headers=connect(c, 1)).status_code == 403


def test_app_update_offer(c, monkeypatch, tmp_path):
    import json
    apk = tmp_path / "pring.apk"
    monkeypatch.setattr(settings, "APK_PATH", apk)
    monkeypatch.setattr(settings, "PUBLIC_URL", "https://pring.test")
    me = connect(c, 1)
    sync = lambda: c.post("/api/points", json={"points": [], "app_version": "1.3.0 (29909000)"}, headers=me).json()
    assert sync()["app"] is None and sync()["config"]["public_url"] == "https://pring.test"
    apk.write_bytes(b"12345")
    info = {"code": 29909001, "name": "1.3.1", "sha256": "ab", "size": 5, "package": "app.pring", "native": ""}
    apk.with_suffix(".json").write_text(json.dumps(info | {"source": "x"}))
    assert sync()["app"] == info and c.get("/download/pring.apk").content == b"12345"
    apk.write_bytes(b"123456")  # half-way through a new build
    assert sync()["app"] is None


def test_force_update(c, monkeypatch, tmp_path):
    apk = tmp_path / "pring.apk"
    monkeypatch.setattr(settings, "APK_PATH", apk)
    c.post("/api/people", json={"name": "Dana"}, headers=H)
    me, dana = connect(c, 1), connect(c, 2)
    up = lambda who, code, **k: c.post("/api/points", json={"points": [], "app_version": f"1.5.0 ({code})", **k}, headers=who).json()
    up(dana, 100)
    assert c.post("/api/people/2/phone/update", headers=H).status_code == 409  # nothing built
    apk.write_bytes(b"new")
    apk.with_suffix(".json").write_text(json.dumps({"code": 200, "name": "1.5.1", "sha256": "ab", "size": 3}))
    assert c.put("/api/config", json={"auto_update": False}, headers=H).status_code == 200
    assert "force" not in up(dana, 100)["app"]
    assert c.post("/api/people/2/phone/update", headers=dana).status_code == 403
    with socket(c, dana) as ws:
        assert ws.receive_json()["app"]["code"] == 200
        d = c.post("/api/people/2/phone/update", headers=H).json()
        assert d["behind"] and d["asked"] and not d["reports"]
        # An older app: the offer goes away and comes back, once.
        while (m := ws.receive_json())["app"] is not None:
            pass
        assert (m := ws.receive_json())["app"]["force"] == d["asked"] and m["config"]["auto_update"] is True
    with socket(c, dana) as ws:
        assert ws.receive_json()["app"]["force"] == d["asked"]
    assert "force" not in up(me, 100)["app"]  # only the phone that was picked
    assert up(dana, 100, update={"state": "failed", "note": "Out of storage"})["app"]["force"] == d["asked"]
    d = next(p for p in c.get("/api/people", headers=H).json() if p["id"] == 2)["device"]
    assert (d["state"], d["note"], d["reports"]) == ("failed", "Out of storage", True)
    r = up(dana, 200, update={"state": "current"})
    assert "force" not in r["app"] and r["config"]["auto_update"] is False
    d = c.get("/api/people/2/phone", headers=H).json()
    assert not d["behind"] and d["asked"] is None
    assert c.post("/api/people/2/phone/update", headers=H).status_code == 409


def test_old_app_is_not_offered_the_renamed_one(c, monkeypatch, tmp_path):
    apk = tmp_path / "pring.apk"
    apk.write_bytes(b"new")
    apk.with_suffix(".json").write_text(json.dumps({"code": 200, "name": "1.6.0", "sha256": "ab", "size": 3, "package": "com.gigabytegrove.pring"}))
    monkeypatch.setattr(settings, "APK_PATH", apk)
    me = connect(c, 1)
    up = lambda **k: c.post("/api/points", json={"points": [], "app_version": "1.5.1 (100)"} | k, headers=me).json()["app"]
    assert up() is None and c.get("/api/people/1/phone", headers=H).json()["moved"]
    assert c.post("/api/people/1/phone/update", headers=H).status_code == 409
    assert up(package="com.gigabytegrove.pring")["code"] == 200
    d = c.get("/api/people/1/phone", headers=H).json()
    assert not d["moved"] and d["behind"]


def test_members_change_only_their_own_places(c):
    kid = c.post("/api/people", json={"name": "Sam", "username": "sam", "password": "correct horse 2"}).json()["id"]
    web = TestClient(main.app, headers=H)
    web.post("/api/login", json={"username": "sam", "password": "correct horse 2"})
    phone, mine = connect(c, kid), connect(c, 1)
    body = {"name": "Home", "lat": 1, "lon": 1, "radius": 100}
    home = c.post("/api/places", json=body).json()["id"]
    for who, extra in ((web, {}), (c, {"headers": phone})):
        assert who.put(f"/api/places/{home}", json=body | {"name": "Hacked"}, **extra).status_code == 403
        assert who.delete(f"/api/places/{home}", **extra).status_code == 403
        own = who.post("/api/places", json=body | {"name": "Gym"}, **extra).json()["id"]
        assert who.put(f"/api/places/{own}", json=body | {"name": "Gym 2"}, **extra).status_code == 200
        assert c.put(f"/api/places/{own}", json=body | {"name": "Gym 3"}, headers=mine).status_code == 403  # a phone is never admin
        assert c.delete(f"/api/places/{own}").status_code == 200
    assert c.put(f"/api/places/{home}", json=body, headers=mine).status_code == 200  # but its owner may edit from it
    assert [p["name"] for p in c.get("/api/state").json()["places"]] == ["Home"]


def test_friends_and_children(c):
    add = lambda **k: c.post("/api/people", json=k).json()["id"]
    dana, sam = add(name="Dana"), add(name="Sam", child=True)
    lee = add(name="Lee", role="friend", sees=[1, dana], seen_by=[1, dana])
    kim = add(name="Kim", role="friend")
    ph = {n: connect(c, i) for n, i in (("alex", 1), ("dana", dana), ("sam", sam), ("lee", lee), ("kim", kim))}
    for name, lat in (("Home", 40), ("Cafe", 41)):
        c.post("/api/places", json={"name": name, "lat": lat, "lon": -75, "radius": 100, "friends": name == "Cafe"})
    now = int(time.time() * 1000)
    at = lambda lat: {"points": [{"ts": now - 600_000 + i * 15_000, "lat": lat, "lon": -75, "acc": 5} for i in range(40)]}
    for who in ph.values():
        c.post("/api/points", json=at(40), headers=who)
    sees = lambda n: {p["name"] for p in c.get("/api/state", headers=ph[n]).json()["people"]}
    assert sees("dana") == {"Alex", "Dana", "Sam", "Lee"} and sees("kim") == {"Alex", "Kim"}  # only whoever invited Kim
    assert sees("alex") == {"Alex", "Dana", "Sam", "Lee", "Kim"}
    assert sees("sam") == {"Alex", "Dana", "Sam"}
    assert sees("lee") == {"Alex", "Dana", "Lee"}

    # Every way of reaching a hidden child says "no such person".
    now_q = {"start": now - 86_400_000, "end": now}
    for r in (c.get(f"/api/people/{sam}/history", params=now_q, headers=ph["lee"]), c.get(f"/api/people/{sam}/at", params={"ts": now}, headers=ph["lee"]),
              c.post(f"/api/people/{sam}/ping", headers=ph["lee"]), c.get(f"/api/people/{sam}/photo/x", headers=ph["lee"]),
              c.get(f"/api/people/{kim}/history", params=now_q, headers=ph["lee"])):
        assert r.status_code == 404 and r.json()["detail"] == "No such person"

    # Friends see where someone is, but not what the family calls it.
    st = c.get("/api/state", headers=ph["lee"]).json()
    assert [p["name"] for p in st["places"]] == ["Cafe"] and st["role"] == "friend"
    assert next(p for p in st["people"] if p["name"] == "Dana")["spot"]["name"] is None
    assert "Home" not in c.get(f"/api/people/{dana}/history", params=now_q, headers=ph["lee"]).text
    assert "Home" in c.get(f"/api/people/{dana}/history", params=now_q, headers=ph["sam"]).text
    assert c.post("/api/places", json={"name": "x", "lat": 1, "lon": 1}, headers=ph["lee"]).status_code == 403

    # Live messages follow the same rule.
    with socket(c, ph["lee"], "?view=1") as w:
        assert w.receive_json()["type"] == "state"
        c.post("/api/points", json=at(40), headers=ph["sam"])
        c.post("/api/points", json=at(40), headers=ph["kim"])
        c.post("/api/points", json=at(40), headers=ph["dana"])
        assert w.receive_json()["person"]["name"] == "Dana"

    # A child's call for help reaches family only; a friend's reaches grown-ups, not the child or other friends.
    a = c.post("/api/sos", json={"id": "a" * 16}, headers=ph["sam"]).json()
    assert {p["user_id"] for p in a["people"]} == {1, dana}
    assert c.post("/api/points", json={"points": []}, headers=ph["lee"]).json()["sos"] == []
    assert c.post(f"/api/sos/{'a' * 16}/reply", json={"state": "delivered"}, headers=ph["lee"]).status_code == 404
    b = c.post("/api/sos", json={"id": "b" * 16}, headers=ph["lee"]).json()
    assert {p["user_id"] for p in b["people"]} == {1, dana}

    # An admin can approve the child for one friend, and hide a grown-up; marking someone a child hides them again.
    assert c.put(f"/api/people/{lee}", json={"name": "Lee", "role": "friend", "sees": [1, sam]}).status_code == 200
    assert sees("lee") == {"Alex", "Sam", "Lee"} and sees("kim") == {"Alex", "Kim"} and "Lee" in sees("dana")
    c.put(f"/api/people/{sam}", json={"name": "Sam", "child": False}); assert "Sam" not in sees("kim")
    c.put(f"/api/people/{sam}", json={"name": "Sam", "child": True}); assert sees("lee") == {"Alex", "Lee"}
    assert c.put(f"/api/people/{lee}", json={"name": "Lee", "admin": True, "username": "lee", "password": "0123456789"}).status_code == 400
    # An older management page that doesn't know about roles leaves them alone.
    c.put(f"/api/people/{lee}", json={"name": "Lee B"}); assert sees("lee") == {"Alex", "Lee B"}
    # One direction at a time, and within the family too.
    c.put(f"/api/people/{lee}", json={"name": "Lee", "sees": [1], "seen_by": []})
    assert "Lee" not in sees("alex") and sees("lee") == {"Alex", "Lee"}
    assert next(p for p in c.get("/api/people").json() if p["id"] == lee)["seen_by"] == []  # still managed, though not on the map
    c.put(f"/api/people/{dana}", json={"name": "Dana", "seen_by": [1]})
    assert "Dana" not in sees("sam") and "Sam" in sees("dana") and "Dana" in sees("alex")
    c.put(f"/api/people/{lee}", json={"name": "Lee", "role": "family"}); assert sees("lee") == {"Alex", "Dana", "Sam", "Lee"} and "Lee" in sees("sam")


def test_defaults_and_driving_privacy(c, tmp_path):
    home = c.post("/api/places", json={"name": "Office", "lat": 40, "lon": -75, "radius": 100}).json()["id"]
    c.post("/api/people", json={"name": "Casey"})
    c.post("/api/people", json={"name": "Taylor", "role": "friend", "speed_limit": 10})
    me, casey, pres = connect(c, 1), connect(c, 2), connect(c, 3)
    # Arrivals within the family are on without choosing; anything about friends is not.
    w = lambda h: {(x["target"], x["arrive"], x["leave"]) for x in c.get("/api/alerts", headers=h).json()["watches"]}
    assert w(me) == {(2, 1, 1)} and w(pres) == set()
    report(c, casey, 40.05, 5, 20)
    report(c, casey, 40, 5, 0)
    got = lambda h: [n["kind"] for n in c.post("/api/points", json={"points": []}, headers=h).json()["notices"]]
    assert got(me) == ["arrive"]
    c.put(f"/api/places/{home}/alerts", json=[{"target": 2, "arrive": False, "leave": True}], headers=me)
    assert w(me) == {(2, 0, 1)}  # a no stays a no
    c.put("/api/alerts", json={"places": False}, headers=me)
    assert c.get("/api/alerts", headers=me).json()["prefs"]["places"] is False and w(me) == {(2, 0, 1)}
    # Drive reports and speeds: family only, in both directions.
    t0 = int(time.time() * 1000) - 900_000
    drive = {"points": [{"ts": t0 + i * 15_000, "lat": 40 + i * .003, "lon": -75, "acc": 5, "speed": 22} for i in range(20)], "drive": [{"ts": t0 + 60_000, "kind": "brake", "value": 4}]}
    for h in (casey, pres):
        cfg = c.post("/api/points", json=drive, headers=h).json()["config"]
    assert cfg["driving_reports"] is False and c.post("/api/points", json={"points": []}, headers=casey).json()["config"]["driving_reports"] is True
    q = {"start": t0 - 1000, "end": t0 + 900_000}
    c.put("/api/people/3", json={"name": "Taylor", "sees": [1, 2], "seen_by": [1]})
    assert c.get("/api/people/2/driving", headers=me).status_code == 200
    assert c.get("/api/people/2/driving", headers=pres).status_code == 404 and c.get("/api/people/3/driving", headers=me).status_code == 404
    assert "max_speed" in c.get("/api/people/2/history", params=q, headers=me).text
    assert "max_speed" not in c.get("/api/people/2/history", params=q, headers=pres).text + c.get("/api/people/3/history", params=q, headers=me).text
    assert "speed" not in kinds(c, me)


def test_upgrade_keeps_choices(tmp_path):
    from app.db import DB
    d = DB(tmp_path / "x.db")
    for i, (n, role, admin) in enumerate((("Alex", "family", 1), ("Casey", "family", 0), ("Riley", "family", 0), ("Taylor", "friend", 0)), 1):
        d.run("INSERT INTO users(id,name,admin,color,created,role) VALUES(?,?,?,'#000000',1,?)", i, n, admin, role)
    d.run("INSERT INTO places(id,name,lat,lon,radius) VALUES(1,'Home',1,1,100)")
    d.run("INSERT INTO watches VALUES(1,2,1,1,0)")
    d.run("INSERT INTO kv VALUES('config',?)", json.dumps(d.config().model_dump() | {"auto_addresses": False, "ping_interval_s": 20}))
    d.run("DELETE FROM kv WHERE key='defaults_on'")
    d.c.close()
    d = DB(tmp_path / "x.db")
    assert d.config().auto_addresses and d.config().ping_interval_s == 20
    assert {(w["target"], w["arrive"]) for w in d.all("SELECT * FROM watches WHERE viewer=1")} == {(2, 1), (3, 0), (4, 0)}
    assert {(s["viewer"], s["target"]) for s in d.all("SELECT * FROM sees")} == {(1, 4), (4, 1)}


def test_bad_readings_and_plain_errors(c):
    me = connect(c, 1)
    now = int(time.time() * 1000)
    r = c.post("/api/points", json={"points": [{"ts": now, "lat": 999, "lon": 0}, {"ts": now - 5, "lat": 1, "lon": 1, "speed": -1}, {"ts": now - 9, "lat": 40, "lon": -75}]}, headers=me)
    assert r.status_code == 200 and main.db.one("SELECT COUNT(*) n FROM points")["n"] == 1
    r = c.get("/api/people/null/history", params={"start": 1, "end": 2})
    assert r.status_code == 422 and r.json()["detail"].startswith("That wasn't accepted. uid:")


def test_public_address(c, monkeypatch):
    import httpx
    real = {"server_id": c.get("/api/info").json()["server_id"]}
    main.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(lambda q: httpx.Response(200, json=real if q.url.host == "pring.test" else {})))
    put = lambda u: c.put("/api/server/public-url", json={"url": u})
    r = put("other.test/").json()
    assert not r["ok"] and "not this server" in r["message"]
    r = put("pring.test").json()
    assert r["url"] == "https://pring.test" and "live updates" in r["message"]
    assert c.get("/api/state").json()["config"]["public_url"] == "https://pring.test"
    assert c.post("/api/people/1/pair-code", json={"origin": "http://192.168.0.19:8420"}).json()["server"] == "https://pring.test"
    assert put("https://x.test/path").status_code == 400
    assert put("").json()["url"] is None
    r = c.get("/api/server", headers={"X-Forwarded-Proto": "https"}).json()
    assert r["untrusted_proxy"]


def report(c, who, lat, minutes, end, lon=-75.0, **k):
    """A phone standing still for some minutes, ending `end` minutes ago."""
    now = int(time.time() * 1000) - end * MIN
    pts = [{"ts": now - minutes * MIN + i * 15_000, "lat": lat, "lon": lon, "acc": 5, "speed": 0} for i in range(minutes * 4 + 1)]
    r = c.post("/api/points", json={"points": pts, "battery": 80} | k, headers=who)
    assert r.status_code == 200, r.text
    return r.json()


def test_place_alerts(c):
    sam = c.post("/api/people", json={"name": "Sam", "child": True}).json()["id"]
    lee = c.post("/api/people", json={"name": "Lee", "role": "friend"}).json()["id"]
    alex, s, l = connect(c, 1), connect(c, sam), connect(c, lee)
    home = c.post("/api/places", json={"name": "Pool", "lat": 40, "lon": -75, "radius": 100}).json()["id"]
    school = c.post("/api/places", json={"name": "School", "lat": 41, "lon": -75, "radius": 100}).json()["id"]
    assert c.put(f"/api/places/{school}/alerts", json=[{"target": sam, "arrive": True, "leave": True}], headers=alex).status_code == 200
    assert c.put(f"/api/places/{school}/alerts", json=[{"target": sam, "arrive": True}], headers=l).status_code == 404
    c.put(f"/api/places/{home}/alerts", json=[{"target": sam}], headers=alex)  # nothing about home
    report(c, s, 40, 10, 50)                      # first sight at home: not news
    report(c, s, 41, 1, 40)                       # a minute there: not yet...
    report(c, s, 41, 5, 30)                       # ...now it is
    report(c, s, 41.0011, 1, 28)                  # one minute just outside the edge is drift, not leaving
    report(c, s, 41, 3, 24)
    report(c, s, 40.5, 2, 10)
    kinds = [(e["kind"], e["place"]) for e in c.get("/api/activity").json()][::-1]
    assert kinds == [("leave", "Pool"), ("arrive", "School"), ("leave", "School")]
    n = c.post("/api/points", json={"points": []}, headers=alex).json()["notices"]
    assert [(x["kind"], x["name"], x["place"]) for x in n] == [("arrive", "Sam", "School"), ("leave", "Sam", "School")]
    c.post("/api/notices/seen", json={"ids": [x["id"] for x in n]}, headers=alex)
    assert c.post("/api/points", json={"points": []}, headers=alex).json()["notices"] == []
    assert c.get("/api/activity", headers=l).json() == []  # Lee may not see Sam at all


def test_battery_and_quiet_alerts(c):
    sam = c.post("/api/people", json={"name": "Sam"}).json()["id"]
    alex, s = connect(c, 1), connect(c, sam)
    up = lambda **k: c.post("/api/points", json={"points": []} | k, headers=s)
    for level in (30, 15, 14, 16, 12):
        up(battery=level)
    up(battery=12, charging=True); up(battery=13)
    notes = lambda: [x["kind"] for x in c.post("/api/points", json={"points": []}, headers=alex).json()["notices"]]
    assert notes() == ["low_battery", "low_battery"]
    main.db.run("UPDATE phones SET last_seen=last_seen-7200000 WHERE user_id=?", sam)
    main.minute(); main.minute()
    assert notes().count("quiet") == 1
    c.put("/api/alerts", json={"battery": False, "number": "+1 555 0100"}, headers=alex)
    up(battery=60); up(battery=5)
    assert notes().count("low_battery") == 2
    assert up().json()["contacts"] == [{"name": "Alex", "number": "+1 555 0100"}]


def test_driving(c):
    me = connect(c, 1)
    now = int(time.time() * 1000)
    f = walk(now - 60 * MIN, [(10, 40.0, 40.0), (10, 40.0, 40.1), (10, 40.1, 40.1)])
    pts = [{"ts": x.ts, "lat": x.lat, "lon": x.lon, "acc": 5, "speed": 18 if x.speed else 0} for x in f]
    drive = [{"ts": now - 45 * MIN, "kind": "brake", "value": 5}, {"ts": now - 44 * MIN, "kind": "phone", "value": 40}, {"ts": now - 5 * MIN, "kind": "brake", "value": 9}]
    assert c.post("/api/points", json={"points": pts, "drive": drive}, headers=me).status_code == 200
    r = c.get("/api/people/1/driving").json()
    assert len(r["trips"]) == 1 and r["brakes"] == 1 and r["phone_s"] == 40 and 10_000 < r["distance_m"] < 12_000 and r["max_speed"] == 18


def test_address(c):
    import httpx
    asked = []

    def answer(q):
        asked.append(q)
        return httpx.Response(200, json={"lat": "40", "lon": "-75", "name": "", "display_name": "12, Elm St", "boundingbox": ["40", "40", "-75", "-75"],
                                         "address": {"house_number": "12", "road": "Elm St", "town": "Elmville"}})
    main.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    for _ in range(2):
        assert c.post("/api/address", json={"lat": 40.5, "lon": -75}).json()["address"] == "12 Elm St, Elmville"
    assert len(asked) == 1
    me = connect(c, 1)
    report(c, me, 40.5, 10, 1)
    now = int(time.time() * 1000)
    assert c.get("/api/people/1/history", params={"start": now - 86_400_000, "end": now}).json()["segments"][0]["address"] == "12 Elm St, Elmville"


def test_backup_and_restore(c, tmp_path):
    from app import backup
    name = c.post("/api/backups").json()["name"]
    assert c.get("/api/backups").json()[0]["name"] == name
    assert c.get(f"/api/backups/{name}").content[:2] == b"\x1f\x8b"
    assert c.get("/api/backups/..%2Fpring.db").status_code == 404
    assert c.get("/api/backups", headers=connect(c, 1)).status_code == 403
    c.post("/api/people", json={"name": "Later"})
    main.db.c.close()
    backup.restore(name)
    main.db = DB(tmp_path / "pring.db")
    assert [p["name"] for p in c.get("/api/people").json()] == ["Alex"]


def test_unlock_in_app(c):
    kid = c.post("/api/people", json={"name": "Sam"}).json()["id"]
    me, sam = connect(c, 1), connect(c, kid)
    assert c.post("/api/unlock", json={"password": "correct horse"}, headers=sam).status_code == 403
    assert c.post("/api/unlock", json={"password": "wrong"}, headers=me).status_code == 403
    t = {"Authorization": "Bearer " + c.post("/api/unlock", json={"password": "correct horse"}, headers=me).json()["token"]}
    assert c.put("/api/config", json={"ping_interval_s": 20}, headers=t).status_code == 200
    cfg = c.get("/api/state").json()["config"]
    assert cfg["ping_interval_s"] == 20 and cfg["retention_days"] == 30
    c.put("/api/config", json={"retention_days": 60})
    assert c.get("/api/state").json()["config"]["ping_interval_s"] == 20  # the rest stays
    assert c.put("/api/config", json={"retention_days": 0}).status_code == 422


def clock(monkeypatch, day="2026-09-14", hm="08:16"):
    """Monday the 14th unless told otherwise. Only the routine check reads the wall clock."""
    t = time.strptime(f"{day} {hm}", "%Y-%m-%d %H:%M")
    monkeypatch.setattr(main.time, "localtime", lambda *a: t)
    monkeypatch.setattr(main, "today", lambda: day)
    monkeypatch.setattr(main, "day_start", lambda: 0)


def kinds(c, headers):
    return [e["kind"] for e in c.get("/api/activity", headers=headers).json()]


def test_expected_arrivals(c, monkeypatch):
    home = c.post("/api/places", json={"name": "Home", "lat": 40, "lon": -75, "radius": 100}, headers=H).json()["id"]
    school = c.post("/api/places", json={"name": "School", "lat": 40.05, "lon": -75.05, "radius": 100}, headers=H).json()["id"]
    c.post("/api/people", json={"name": "Riley", "child": True}, headers=H)
    c.post("/api/people", json={"name": "Casey"}, headers=H)
    me, kid, casey = connect(c, 1), connect(c, 2), connect(c, 3)
    report(c, kid, 40, 5, 20)
    clock(monkeypatch, hm="07:00")
    r = {"user_id": 2, "place_id": school, "days": [0, 1, 2, 3, 4], "by_min": 8 * 60 + 15}
    assert c.post("/api/routines", json=r, headers=kid).status_code == 403 and c.get("/api/routines", headers=kid).status_code == 403
    rid = c.post("/api/routines", json=r, headers=casey).json()["id"]
    # Off sick: silence.
    assert c.put("/api/people/2/off", json={"until": "today"}, headers=kid).status_code == 403
    c.put("/api/people/2/off", json={"until": "today"}, headers=casey)
    assert next(p for p in c.get("/api/state", headers=me).json()["people"] if p["id"] == 2)["off_until"] == "2026-09-14"
    assert "off_until" not in next(p for p in c.get("/api/state", headers=kid).json()["people"] if p["id"] == 2)
    clock(monkeypatch)
    main.check_routines()
    assert "missing" not in kinds(c, me)
    # Tuesday, back to normal, and not there.
    clock(monkeypatch, "2026-09-15", "08:14")
    main.check_routines()
    assert "missing" not in kinds(c, me)
    clock(monkeypatch, "2026-09-15")
    main.check_routines()
    main.check_routines()
    assert kinds(c, me).count("missing") == 1 and "missing" not in kinds(c, kid)
    got = c.post("/api/points", json={"points": []}, headers=casey).json()["notices"]
    assert got[0]["kind"] == "missing" and got[0]["place"] == "School" and got[0]["name"] == "Riley"
    assert c.get("/api/routines", headers=casey).json()[0]["missing"]
    report(c, kid, 40.05, 5, 0, lon=-75.05)
    assert "there" in kinds(c, me) and not c.get("/api/routines", headers=casey).json()[0]["missing"]
    # Wednesday, already there. Saturday, not a school day.
    clock(monkeypatch, "2026-09-16")
    main.check_routines()
    clock(monkeypatch, "2026-09-19")
    main.check_routines()
    assert kinds(c, me).count("missing") == 1
    assert c.delete(f"/api/routines/{rid}", headers=me).status_code == 403  # made by someone else, and a phone is never an admin
    assert c.delete(f"/api/routines/{rid}", headers=H).status_code == 200


def test_loud_ping(c):
    c.post("/api/people", json={"name": "Casey"}, headers=H)
    c.post("/api/people", json={"name": "Pat", "role": "friend", "sees": [1, 2]}, headers=H)
    me, casey, pat = connect(c, 1), connect(c, 2), connect(c, 3)
    ring = {"loud": True, "message": "Call me now"}
    assert c.post("/api/people/2/ping", json=ring, headers=me).status_code == 409  # her app is too old
    c.post("/api/points", json={"points": [], "app_version": "1.6.0 (300)"}, headers=casey)
    assert c.post("/api/people/2/ping", json=ring, headers=pat).status_code == 403
    assert c.post("/api/people/2/ping", headers=me).status_code == 200  # no body: an ordinary ping, as before
    with socket(c, casey) as ws:
        ws.receive_json()
        pid = c.post("/api/people/2/ping", json=ring, headers=me).json()["id"]
        p = ws.receive_json()["ping"]
        assert (p["loud"], p["message"], p["from_name"]) == (1, "Call me now", "Alex")
        assert c.post(f"/api/pings/{pid}/stop", headers=pat).status_code == 404
        c.post(f"/api/pings/{pid}/stop", headers=me)
        assert ws.receive_json() == {"type": "ping_stop", "id": pid}
    # My own phone: only from a browser.
    c.post("/api/points", json={"points": [], "app_version": "1.6.0 (300)"}, headers=me)
    assert c.post("/api/people/1/ping", json={"loud": True}, headers=H).status_code == 200
    assert c.post("/api/people/1/ping", json={"loud": True}, headers=me).status_code == 400
    assert c.post("/api/people/1/ping", headers=H).status_code == 400


def trip_of(c, headers, uid):
    return next(p for p in c.get("/api/state", headers=headers).json()["people"] if p["id"] == uid)["trip"]


def test_trips(c):
    home = c.post("/api/places", json={"name": "Home", "lat": 40, "lon": -75, "radius": 100}, headers=H).json()["id"]
    c.post("/api/people", json={"name": "Casey"}, headers=H)
    c.post("/api/people", json={"name": "Pat", "role": "friend", "sees": [1]}, headers=H)
    me, casey, pat = connect(c, 1), connect(c, 2), connect(c, 3)
    now = int(time.time() * 1000)
    report(c, me, 40.2, 5, 1)
    # Started by hand: Pring estimates.
    t = c.post("/api/trip", json={"place_id": home}, headers=me).json()
    assert t["name"] == "Home" and t["eta_from"] == "estimate" and 20_000 < t["left_m"] < 40_000 and t["eta"] > now + 600_000
    assert trip_of(c, casey, 1)["name"] == "Home"
    hidden = trip_of(c, pat, 1)
    assert hidden["eta"] and hidden["name"] == "" and hidden["lat"] is None
    assert [e["note"] for e in c.get("/api/activity", headers=pat).json() if e["kind"] == "trip"] == [None]
    # Google Maps knows better.
    nav = {"app": "Google Maps", "since": now, "eta": now + 900_000, "left_m": 22_000}
    c.post("/api/points", json={"points": [], "nav": nav}, headers=me)
    assert trip_of(c, casey, 1)["eta"] == now + 900_000 and trip_of(c, casey, 1)["eta_from"] == "navigation"
    at = int(time.time() * 1000) + 1000
    c.post("/api/points", json={"points": [{"ts": at, "lat": 40.0001, "lon": -75, "acc": 5}]}, headers=me)
    assert trip_of(c, casey, 1) is None and kinds(c, casey)[:1] == ["trip_end"]
    # The same navigation session, still closing: no second trip.
    c.post("/api/points", json={"points": [], "nav": nav}, headers=me)
    assert trip_of(c, casey, 1) is None
    # Navigation started in the other app: trip mode by itself, and off again when it closes far away.
    nav2 = nav | {"since": now + 5, "eta": now + 1_800_000}
    c.post("/api/points", json={"points": [], "nav": nav2}, headers=me)
    assert trip_of(c, casey, 1)["app"] == "Google Maps"
    c.post("/api/points", json={"points": []}, headers=me)
    assert trip_of(c, casey, 1) is None and kinds(c, casey).count("trip_end") == 1
    c.post("/api/points", json={"points": [], "nav": nav | {"since": now + 9}}, headers=me)
    c.post("/api/points", json={"points": [], "nav": nav | {"since": now + 9, "left_m": 150}}, headers=me)
    c.post("/api/points", json={"points": []}, headers=me)
    assert kinds(c, casey).count("trip_end") == 2
    c.post("/api/trip", json={"lat": 41, "lon": -75, "name": "Airport"}, headers=me)
    c.post("/api/trip/end", headers=me)
    assert trip_of(c, me, 1) is None and kinds(c, casey).count("trip_end") == 2


def test_speed_alerts(c):
    c.post("/api/people", json={"name": "Riley", "child": True}, headers=H)
    c.post("/api/people", json={"name": "Ann", "child": True}, headers=H)
    me, kid, ann = connect(c, 1), connect(c, 2), connect(c, 3)
    t0 = int(time.time() * 1000) - 1_200_000
    def drive(who, start, speeds):
        c.post("/api/points", json={"points": [{"ts": t0 + (start + i) * 15_000, "lat": 40 + (start + i) * .003, "lon": -75, "acc": 5, "speed": v} for i, v in enumerate(speeds)]}, headers=who)
    drive(kid, 0, [40, 40, 40])
    assert "speed" not in kinds(c, me)  # nobody asked
    c.put("/api/people/2", json={"name": "Riley", "speed_limit": 31.3}, headers=H)
    drive(kid, 3, [45, 20, 33, 34, 36])  # one spike, then for real
    drive(ann, 0, [40, 40, 40])
    assert kinds(c, me).count("speed") == 1 and kinds(c, kid).count("speed") == 1 and "speed" not in kinds(c, ann)
    drive(kid, 8, [20] * 22 + [40, 40])
    assert kinds(c, me).count("speed") == 2
    c.put("/api/people/2", json={"name": "Riley", "speed_limit": 0}, headers=H)
    drive(kid, 40, [50, 50, 50])
    assert kinds(c, me).count("speed") == 2


def test_check_in_and_messages(c):
    c.post("/api/people", json={"name": "Casey"}, headers=H)
    c.post("/api/people", json={"name": "Riley", "child": True}, headers=H)
    c.post("/api/people", json={"name": "Pat", "role": "friend"}, headers=H)
    me, casey, kid, pat = (connect(c, i) for i in (1, 2, 3, 4))
    c.post("/api/checkin", json={"message": "At practice"}, headers=kid)
    e = c.get("/api/activity", headers=casey).json()[0]
    assert e["kind"] == "checkin" and e["note"] == "At practice" and not c.get("/api/activity", headers=pat).json()
    assert [n["kind"] for n in c.post("/api/points", json={"points": []}, headers=me).json()["notices"]] == ["checkin"]

    m = c.post("/api/messages", json={"text": "Dinner at 6"}, headers=me).json()
    assert m["to_user"] is None and m["read"] == []
    assert c.get("/api/state", headers=casey).json()["unread"] == 1 and c.get("/api/state", headers=pat).json()["unread"] == 0
    assert not c.get("/api/messages", headers=pat).json()  # a friend is not family
    assert c.post("/api/points", json={"points": []}, headers=kid).json()["messages"][0]["text"] == "Dinner at 6"
    c.post("/api/messages/seen", json={"ids": [m["id"]]}, headers=kid)
    assert not c.post("/api/points", json={"points": []}, headers=kid).json()["messages"]
    c.post("/api/messages/seen", json={"ids": [m["id"]], "read": True}, headers=casey)
    assert c.get("/api/messages", headers=me).json()[0]["read"] == [2] and c.get("/api/state", headers=casey).json()["unread"] == 0

    assert c.post("/api/messages", json={"text": "hi", "to": 3}, headers=pat).status_code == 404  # a hidden child can't be written to
    assert c.post("/api/messages", json={"text": "hi"}, headers=pat).status_code == 400
    c.post("/api/messages", json={"text": "Secret", "to": 2}, headers=me)
    assert [x["text"] for x in c.get("/api/messages", headers=casey).json()] == ["Dinner at 6", "Secret"]
    assert [x["text"] for x in c.get("/api/messages", headers=kid).json()] == ["Dinner at 6"]
    assert c.put("/api/config", json={"quick_messages": ["Home?", "x" * 81]}, headers=H).status_code == 422
    assert c.put("/api/config", json={"quick_messages": ["Home?"]}, headers=H).status_code == 200


def test_face_pictures(c):
    c.post("/api/people", json={"name": "Casey"}, headers=H)
    me, casey = connect(c, 1), connect(c, 2)
    import base64
    png = base64.b64encode(b"\x89PNG\r\n\x1a\nxyz").decode()
    face = lambda: next(p for p in c.get("/api/state", headers=me).json()["people"] if p["id"] == 2)["face"]
    assert face() is None
    assert c.put("/api/people/1/face", json={"png": png}, headers=casey).status_code == 403
    assert c.put("/api/people/2/face", json={"png": base64.b64encode(b"<svg>").decode()}, headers=casey).status_code == 400
    assert c.put("/api/people/2/face", json={"png": png}, headers=casey).status_code == 200
    r = c.get(f"/api/people/2/face/{face()}", headers=me)
    assert r.headers["content-type"] == "image/png" and r.content.endswith(b"xyz")
    c.put("/api/people/2", json={"name": "Casey", "color": "#000000"}, headers=H)
    assert face() is None  # drawn again with the new color


def test_one_version_everywhere():
    from pathlib import Path
    from app import VERSION
    root = Path(main.__file__).parent.parent
    assert json.loads((root / "static/version.json").read_text())["version"] == VERSION


# ---------------------------------------------------------------- keeping strangers out

OPEN = {"/healthz", "/api/info", "/api/setup", "/api/login", "/api/pair", "/download/pring.apk", "/", "/manage", "/pair"}


def routes():
    from fastapi.routing import APIRoute
    return [(m, r.path, r) for r in main.app.routes if isinstance(r, APIRoute) for m in sorted(r.methods - {"HEAD"})]


def needs(route, what) -> bool:
    def walk(d):
        return d.call is what or any(walk(x) for x in d.dependencies)
    return walk(route.dependant)


def test_every_route_is_guarded(c):
    """A new route that forgets to ask who is calling fails here."""
    sam = c.post("/api/people", json={"name": "Sam", "username": "sam", "password": "correct horse 2"}).json()["id"]
    phone, anon, web = connect(c, sam), TestClient(main.app, headers=H), TestClient(main.app, headers=H)
    assert web.post("/api/login", json={"username": "sam", "password": "correct horse 2"}).json()["ok"]
    found = routes()
    assert len(found) > 60
    for method, path, r in found:
        url = path.replace("{z}", "0").replace("{x}", "0").replace("{y}", "0").replace("{name}", "x").replace("{uid}", "1").replace("{layer}", "photo").replace("{gid}", "1").replace("{", "").replace("}", "")
        if path in OPEN:
            continue
        assert needs(r, main.signed_in), path
        assert anon.request(method, url).status_code == 401, (method, path)
        assert anon.request(method, url, headers={"Authorization": "Bearer nonsense"}).status_code == 401, (method, path)
        if needs(r, main.admin):  # refused before the input is even looked at
            assert web.request(method, url).status_code == 403 and c.request(method, url, headers=phone).status_code == 403, (method, path)
    admin_only = {p for _, p, r in found if needs(r, main.admin)}
    assert {"/api/security", "/api/server", "/api/server/proxies", "/api/server/https-only", "/api/config", "/api/people", "/api/backups/{name}", "/api/ha/pair-code"} <= admin_only


def via(host, https=True, client="203.0.113.9"):
    """A visitor whose request reaches us from this address, with a proxy's headers."""
    x = TestClient(main.app, headers=H | {"X-Forwarded-Proto": "https" if https else "http", "X-Forwarded-For": client}, client=(host, 5000))
    return x


def test_trusting_a_proxy_in_the_ui(c):
    p = via("192.168.0.17")
    r = p.post("/api/login", json={"username": "alex", "password": "correct horse"})
    assert "secure" not in r.headers["set-cookie"].lower() and "strict-transport-security" not in r.headers
    s = p.get("/api/server").json()
    assert s["untrusted_proxy"] == "192.168.0.17" and s["proxies"] == ["127.0.0.1"] and p.get("/api/security").json()["you"] == "192.168.0.17"
    for bad in ("0.0.0.0/0", "192.0.0.0/4", "npm.local", "::/0"):
        assert p.put("/api/server/proxies", json={"proxies": [bad]}).status_code == 400
    assert p.put("/api/server/proxies", json={"proxies": ["127.0.0.1", "192.168.0.17", "192.168.0.17"]}).json() == {"proxies": ["127.0.0.1", "192.168.0.17"]}
    # At once, without a restart: https is recognized, the visitor's own address shows, and the cookie from before becomes a secure one.
    r = p.get("/api/me")
    assert "secure" in r.headers["set-cookie"].lower() and r.headers["strict-transport-security"]
    s = p.get("/api/security").json() if p.cookies else None
    q = {"Authorization": "", "Cookie": "pring=" + r.headers["set-cookie"].split("pring=")[1].split(";")[0]}
    s = p.get("/api/security", headers=q).json()
    assert s["https"] and s["untrusted_proxy"] is None and s["you"] == "203.0.113.9"
    # What a visitor writes in front of the proxy's own entry is ignored, and so is everything from an address that isn't on the list.
    assert p.get("/api/security", headers=q | {"X-Forwarded-For": "1.2.3.4, 203.0.113.50"}).json()["you"] == "203.0.113.50"
    s = via("192.168.0.99").get("/api/security", headers=q).json()
    assert not s["https"] and s["you"] == "192.168.0.99" and s["untrusted_proxy"] == "192.168.0.99"
    # Kept after a restart, and it wins over .env.
    main.access.Gate.load([])
    main.access.Gate.load(main.proxies())
    assert main.access.Gate.trusts("192.168.0.17") and main.access.Gate.trusts("::ffff:192.168.0.17") and not main.access.Gate.trusts("192.168.0.18")


def test_guessing(c):
    phone = connect(c, 1)
    anon = lambda ip="198.51.100.1": TestClient(main.app, headers=H, client=(ip, 1))
    wrong, right = {"username": "alex", "password": "bad"}, {"username": "alex", "password": "correct horse"}
    a = anon()
    assert [a.post("/api/login", json=wrong).status_code for _ in range(12)] == [401] * 10 + [429] * 2
    r = a.post("/api/login", json=right)
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 200
    # Another address doesn't help against the same account, but the owner's own browser still gets in.
    assert anon("198.51.100.2").post("/api/login", json=right).status_code == 429
    own = TestClient(main.app, headers=H, cookies={"pring_browser": c.cookies["pring_browser"]})
    assert own.post("/api/login", json=right).json() == {"ok": True}
    # The owner is told once, on their phone; the log shows it without repeating it for every try.
    texts = [m["text"] for m in c.post("/api/points", json={"points": []}, headers=phone).json()["messages"]]
    assert len(texts) == 1 and "198.51.100.1" in texts[0]
    log = [x["what"] for x in c.get("/api/security").json()["log"]]
    assert log.count("wrong") == 10 and log.count("blocked") == 2 and log[0] == "signed_in"  # one per address
    # One IPv6 visitor has billions of addresses, but one /64.
    main.attempts.clear()
    for i in range(10):
        anon(f"2001:db8:1:2::{i:x}").post("/api/login", json={"username": f"x{i}", "password": "bad"})
    assert anon("2001:db8:1:2:ffff::1").post("/api/login", json={"username": "xx", "password": "bad"}).status_code == 429
    assert anon("2001:db8:1:3::1").post("/api/login", json={"username": "xx", "password": "bad"}).status_code == 401
    # Success gives the attempt back: signing in often isn't guessing.
    main.attempts.clear()
    b = anon("198.51.100.7")
    assert all(b.post("/api/login", json=right).status_code == 200 for _ in range(15))


def test_two_step(c, monkeypatch):
    A, right = main.access, {"username": "alex", "password": "correct horse"}
    assert A.code_at("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 59 // 30) == "287082"  # from RFC 6238
    clock = [time.time()]
    monkeypatch.setattr(A.time, "time", lambda: clock[0])
    other = TestClient(main.app, headers=H)
    other.post("/api/login", json=right)
    assert c.post("/api/me/two-step", json={"password": "nope"}).status_code == 403
    secret = c.post("/api/me/two-step", json={"password": "correct horse"}).json()["secret"].replace(" ", "")
    code = lambda: A.code_at(secret, int(clock[0]) // 30)
    assert other.post("/api/login", json=right).json() == {"ok": True}  # not on until a code proves it works
    assert c.post("/api/me/two-step/confirm", json={"code": "000000" if code() != "000000" else "111111"}).status_code == 400
    codes = c.post("/api/me/two-step/confirm", json={"code": code()}).json()["codes"]
    assert len(set(codes)) == 8 and other.get("/api/me").status_code == 401 and c.get("/api/me").status_code == 200

    new = TestClient(main.app, headers=H)
    assert new.post("/api/login", json=right).json() == {"ok": False, "need_code": True} and "pring" not in new.cookies
    assert new.post("/api/login", json=right | {"code": code()}).status_code == 401  # used when turning it on
    clock[0] += 60
    assert new.post("/api/login", json=right | {"password": "bad", "code": code()}).status_code == 401
    assert new.post("/api/login", json=right | {"code": code()}).json() == {"ok": True}
    assert new.post("/api/login", json=right | {"code": code()}).status_code == 401  # each code works once
    assert new.post("/api/login", json=right | {"code": codes[0].upper().replace("-", " ")}).json() == {"ok": True}
    assert new.post("/api/login", json=right | {"code": codes[0]}).status_code == 401
    assert c.get("/api/me/access").json()["recovery_left"] == 7
    assert "totp" not in c.get("/api/people").text and secret not in c.get("/api/people").text
    assert c.delete("/api/people/1/two-step").status_code == 400
    assert c.post("/api/me/two-step/off", json={"password": "correct horse"}).status_code == 200
    assert TestClient(main.app, headers=H).post("/api/login", json=right).json() == {"ok": True}


def test_sessions(c):
    sam = c.post("/api/people", json={"name": "Sam", "username": "sam", "password": "correct horse 2"}).json()["id"]
    phone = connect(c, sam)
    web = TestClient(main.app, headers=H | {"user-agent": "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/140.0 Safari/537.36"})
    web.post("/api/login", json={"username": "sam", "password": "correct horse 2"})
    assert "Chrome on Windows" in c.post("/api/points", json={"points": []}, headers=phone).json()["messages"][0]["text"]
    mine = web.get("/api/me/access").json()["sessions"]
    assert [(x["label"], x["current"]) for x in mine] == [("Chrome on Windows", True)]
    everyone = c.get("/api/security").json()["sessions"]
    assert {x["name"] for x in everyone} == {"Alex", "Sam"}
    brads = next(x["id"] for x in everyone if x["name"] == "Alex")
    assert web.delete(f"/api/sessions/{brads}").status_code == 404 and c.get("/api/me").status_code == 200
    assert c.delete(f"/api/sessions/{mine[0]['id']}").status_code == 200 and web.get("/api/me").status_code == 401
    assert c.post("/api/points", json={"points": []}, headers=phone).status_code == 200  # phones aren't affected
    # Unused for a month
    web.post("/api/login", json={"username": "sam", "password": "correct horse 2"})
    main.db.run("UPDATE tokens SET last_used=last_used-31*86400000 WHERE user_id=? AND kind='web'", sam)
    assert web.get("/api/me").status_code == 401


def test_open_connection_ends_with_its_sign_in(c, monkeypatch):
    monkeypatch.setattr(main, "RECHECK_S", 0.2)
    with socket(c, {"Origin": "http://testserver"}) as ws:
        assert ws.receive_json()["type"] == "state"
        main.db.run("UPDATE tokens SET expires=1 WHERE kind='web'")
        from starlette.websockets import WebSocketDisconnect
        with pytest.raises(WebSocketDisconnect) as e:
            while True:
                ws.receive_json()
        assert e.value.code == 4401


def test_https_only_and_limits(c):
    assert c.put("/api/server/https-only", json={"on": True}).status_code == 409
    safe = TestClient(main.app, base_url="https://testserver", headers=H)
    login = {"username": "alex", "password": "correct horse"}
    safe.post("/api/login", json=login)
    assert safe.put("/api/server/https-only", json={"on": True}).status_code == 200
    r = TestClient(main.app, headers=H).post("/api/login", json=login)
    assert r.status_code == 403 and "https" in r.json()["detail"]
    assert TestClient(main.app, base_url="https://testserver", headers=H).post("/api/login", json=login).status_code == 200
    # Requests without end
    assert c.post("/api/login", content=b"x" * (main.access.MAX_BODY + 1)).status_code == 413
    assert c.post("/api/login", content=(b"x" * 65536 for _ in range(40)), headers={"Content-Type": "application/json"}).status_code in (400, 413)
    for pw in ("password123", "aaaaaaaaaaaa", "1234567890", "alex-is-great"):
        assert c.post("/api/me/password", json={"current": "correct horse", "new": pw}).status_code == 400, pw
        main.attempts.clear()
    assert "version" not in c.get("/api/info").json()


def test_routines_follow_who_sees_whom(c):
    a, b = (c.post("/api/people", json={"name": n, "username": n.lower(), "password": "correct horse 2"}).json()["id"] for n in ("Ann", "Bob"))
    place = c.post("/api/places", json={"name": "Work", "lat": 40, "lon": -75}).json()["id"]
    c.post("/api/routines", json={"user_id": b, "place_id": place, "days": [0], "by_min": 500})
    ann = TestClient(main.app, headers=H)
    ann.post("/api/login", json={"username": "ann", "password": "correct horse 2"})
    assert len(ann.get("/api/routines").json()) == 1
    c.put(f"/api/people/{a}", json={"name": "Ann", "username": "ann", "sees": [1]})
    assert ann.get("/api/routines").json() == [] and len(c.get("/api/routines").json()) == 1


def test_rescue(c):
    from app import rescue
    main.db.run("UPDATE users SET totp='x'")
    assert "Alex" not in rescue.main(["two-step-off", "nobody"]) and main.db.one("SELECT totp FROM users")["totp"]
    assert "just the password" in rescue.main(["two-step-off", "ALEX"]) and main.db.one("SELECT totp FROM users")["totp"] is None
    assert "Nothing was changed" in rescue.main(["password", "alex"], ask=lambda _: "short")
    assert rescue.main(["password", "alex"], ask=lambda _: "purple tractor lamp") == "Password changed."
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/login", json={"username": "alex", "password": "purple tractor lamp"}).status_code == 200
    main.db.run("INSERT INTO kv VALUES('https_only','1')")
    rescue.main(["reset-access"])
    assert not main.flag("https_only") and "sign-out-all" in rescue.main([])


# ---------------------------------------------------------------- together, home, categories

def family(c, *names):
    ids = [c.post("/api/people", json={"name": n}).json()["id"] for n in names]
    return ids, [connect(c, i) for i in ids], connect(c, 1)


def at(c, who, lat, minutes=3, ago=0, speed=0, lon=-75):
    """Standing somewhere for some minutes until `ago` seconds ago."""
    now = int(time.time() * 1000) - ago * 1000
    n = int(minutes * 4)
    return c.post("/api/points", json={"battery": 80, "points": [{"ts": now - (n - i) * 15_000, "lat": lat, "lon": lon, "acc": 5, "speed": speed} for i in range(n + 1)]}, headers=who).json()


def move_back(minutes):
    """As if everything so far had happened earlier."""
    ms = minutes * MIN
    for sql in ("UPDATE OR IGNORE points SET ts=ts-?", "UPDATE events SET ts=ts-?"):
        main.db.run(sql, ms)
    for p in main.db.all("SELECT * FROM presence"):
        st = json.loads(p["state"])
        st["last_ts"] -= ms
        if st.get("at_end"):
            st["at_end"] -= ms
        for k in ("start", "end"):
            st["spot"][k] -= ms
        main.db.run("UPDATE presence SET state=? WHERE user_id=?", json.dumps(st), p["user_id"])


def news(c, who):
    n = c.post("/api/points", json={"points": []}, headers=who).json()["notices"]
    c.post("/api/notices/seen", json={"ids": [x["id"] for x in n]}, headers=who)
    return [(x["kind"], x["name"], x["place"]) for x in n]


def test_one_alert_for_everyone_who_comes_along(c):
    (casey, riley, morgan), (j, k, s), b = family(c, "Casey", "Riley", "Morgan")
    for n, lat in (("Home", 40), ("Camp", 40.2)):
        c.post("/api/places", json={"name": n, "lat": lat, "lon": -75, "radius": 100, "alerts": True})
    for w in (b, j, k):
        at(c, w, 40.2)
    at(c, s, 40)          # Morgan stays home
    move_back(30)
    at(c, s, 40)
    for w in (k, j, b):
        at(c, w, 40.1, 1, ago=5, speed=20)                    # all on the road, in one car
    main.db.run("UPDATE notices SET due=1 WHERE due IS NOT NULL"); main.settle()
    everyone = lambda got, kind, place: len(got) == 1 and got[0][::2] == (kind, place) and sorted(got[0][1].replace(" and ", ", ").split(", ")) == ["Alex", "Casey", "Riley"]
    assert everyone(news(c, s), "leave", "Camp") and news(c, b) == [] and news(c, j) == []
    move_back(4)
    at(c, s, 40, 1)
    at(c, j, 40.0011, 0, ago=110); at(c, b, 40.0011, 0, ago=110)  # 120 m from the door
    at(c, k, 40.0001, 3)  # Riley's phone is the first to notice that they are home
    assert news(c, s) == []                                   # the others are pulling up: wait
    at(c, j, 40.0002, 1.5); at(c, b, 40.0002, 1.5)
    assert everyone(news(c, s), "arrive", "Home")
    assert news(c, s) == [] and not [x for x in news(c, b) if x[0] == "arrive"] and not [x for x in news(c, j) if x[0] == "arrive"]  # they were there
    # The list still has everyone.
    assert sum(e["kind"] == "arrive" for e in c.get("/api/activity").json()) == 3


def test_nobody_waits_for_long(c):
    (casey, riley), (j, k), b = family(c, "Casey", "Riley")
    c.post("/api/places", json={"name": "Home", "lat": 40, "lon": -75, "radius": 100})
    at(c, b, 40); at(c, j, 40.5); at(c, k, 40.5)
    move_back(30)
    at(c, b, 40)
    at(c, j, 40)                                              # alone: told at once
    assert news(c, b) == [("arrive", "Casey", "Home")]
    move_back(30)
    at(c, b, 40); at(c, j, 40)
    at(c, k, 40.0015, 0)                                      # someone waiting outside...
    main.db.run("UPDATE events SET ts=ts-1")
    main.happened(casey, "arrive", main.now_ms() - 60_000, 1)
    assert news(c, b) == []
    main.db.run("UPDATE notices SET due=1 WHERE due IS NOT NULL")  # ...who never comes in
    main.settle()
    assert news(c, b) == [("arrive", "Casey", "Home")]


def test_staying_home_is_no_reason_to_wait(c):
    (casey,), (j,), b = family(c, "Casey")
    c.post("/api/places", json={"name": "Home", "lat": 40, "lon": -75, "radius": 100})
    at(c, b, 40); at(c, j, 40)
    move_back(5)
    at(c, b, 40, 2, ago=60)
    at(c, j, 40.004, 1, speed=12)
    assert news(c, b) == []                                   # Alex's phone hasn't spoken since: he may be in the car
    assert main.db.one("SELECT COUNT(*) n FROM notices WHERE due IS NOT NULL")["n"] == 1
    at(c, b, 40, 0)
    # A report made after Casey left, still inside: he stayed.
    main.db.run("UPDATE notices SET due=due-20000 WHERE due IS NOT NULL"); main.settle()
    assert news(c, b) == [("leave", "Casey", "Home")]


def test_home_is_fixed(c):
    (casey,), (j,), b = family(c, "Casey")
    taylor = c.post("/api/people", json={"name": "Taylor", "role": "friend"}).json()["id"]
    p = connect(c, taylor)
    body = lambda n, **k: {"name": n, "lat": 40, "lon": -75, "radius": 100, "friends": True} | k
    home, gym = c.post("/api/places", json=body("Home")).json()["id"], c.post("/api/places", json=body("Gym", lat=41)).json()["id"]
    cat = lambda: {x["name"]: x["category"] for x in c.get("/api/state").json()["places"]}
    assert cat() == {"Home": "home", "Gym": "fitness"}
    # Family always hears about it, whatever they choose. Friends are not part of that, in either direction.
    c.put("/api/alerts", json={"places": False}, headers=b)
    c.put(f"/api/places/{home}/alerts", json=[{"target": casey}, {"target": taylor}], headers=b)
    c.put(f"/api/places/{gym}/alerts", json=[{"target": casey}], headers=b)
    me = {"id": 1, "role": "family", "prefs": json.dumps({"places": False})}
    assert main.place_alerts(me, casey, home) == {"arrive": 1, "leave": 1} and not main.place_alerts(me, casey, gym)["arrive"] and not main.place_alerts(me, taylor, home)["arrive"]
    assert c.get("/api/alerts", headers=p).json()["watches"] == []
    # It stays until another place takes over.
    assert c.delete(f"/api/places/{home}").status_code == 409 and c.put(f"/api/places/{home}", json=body("Home", category="work")).status_code == 409
    assert c.put(f"/api/places/{gym}", json=body("Gym", category="nonsense")).status_code == 400
    own = c.post("/api/places", json=body("My place"), headers=j).json()["id"]
    assert c.put(f"/api/places/{own}", json=body("My place", category="home"), headers=j).status_code == 403
    assert c.put(f"/api/places/{own}", json=body("Dr. Patel", category="health"), headers=j).status_code == 200
    assert c.put(f"/api/places/{gym}", json=body("New house", category="home")).status_code == 200
    assert cat() == {"Home": "family", "New house": "home", "Dr. Patel": "health"}
    assert c.delete(f"/api/places/{home}").status_code == 200


def test_categories(tmp_path):
    import re
    from pathlib import Path
    from app.db import CATEGORIES, DB, guess_category
    js = (Path(main.__file__).parent.parent / "static/family.js").read_text()
    js = js[js.index("CATEGORIES = {"):js.index("/* Plain symbols")]
    assert re.findall(r"(\w+): \['", js) == list(CATEGORIES)
    for name, want in (("Dr. Patel", "health"), ("Walmart", "store"), ("Grandma's house", "family"), ("Lincoln High School", "school"), ("Xyz", "other"), ("CVS Pharmacy", "health")):
        assert guess_category(name) == want, name
    # Places from before get one, and exactly one of them is Home.
    d = DB(tmp_path / "x.db")
    d.run("INSERT INTO users(id,name,admin,color,created) VALUES(1,'Alex',1,'#000000',1)")
    for n, i in (("Grandma's house", "home"), ("Home", "home"), ("Target", "star"), ("Main St", "tooth")):
        d.run("INSERT INTO places(name,lat,lon,radius,icon) VALUES(?,1,1,100,?)", n, i)
    d.run("ALTER TABLE places DROP COLUMN category")
    d.c.close()
    d = DB(tmp_path / "x.db")
    assert {p["name"]: p["category"] for p in d.all("SELECT * FROM places")} == {"Grandma's house": "family", "Home": "home", "Target": "store", "Main St": "health"}


def test_connections_are_kept_alive(c, monkeypatch):
    phone = connect(c, 1)
    with socket(c, phone) as ws:
        ws.receive_json()
        ws.send_text('{"type":"alive"}')
        assert ws.receive_json() == {"type": "alive"}
        with socket(c, phone) as again:  # the phone came back on another network: the old connection goes
            again.receive_json()
            from starlette.websockets import WebSocketDisconnect
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
    monkeypatch.setattr(main, "ALIVE_S", 0.1)
    with socket(c, {"Origin": "http://testserver"}) as ws:  # a quiet screen hears something before a proxy gives up on it
        while ws.receive_json()["type"] != "alive":
            pass


def test_couple_comes_home(c):
    """Alex and Casey come home together: nothing for the two of them, one alert each for Riley, who is out, and Morgan, who is home."""
    (casey, riley, morgan), (j, k, s), b = family(c, "Casey", "Riley", "Morgan")
    c.post("/api/places", json={"name": "Home", "lat": 40, "lon": -75, "radius": 100})
    at(c, b, 40.2); at(c, j, 40.2); at(c, k, 41); at(c, s, 40)
    move_back(5)
    at(c, k, 41); at(c, s, 40)
    at(c, j, 40.0011, 0, ago=100)                             # turning into the street
    at(c, b, 40.0001, 1.5); at(c, j, 40.0001, 1.5)
    main.db.run("UPDATE notices SET due=1 WHERE due IS NOT NULL"); main.settle()
    assert news(c, b) == [] and news(c, j) == []
    for who in (k, s):
        (kind, name, place), = news(c, who)
        assert kind == "arrive" and place == "Home" and name in ("Alex and Casey", "Casey and Alex")


def test_late_phone_joins_the_alert(c):
    (casey, riley, morgan), (j, k, s), b = family(c, "Casey", "Riley", "Morgan")
    c.post("/api/places", json={"name": "Home", "lat": 40, "lon": -75, "radius": 100})
    for w in (b, j, k):
        at(c, w, 40.2)
    at(c, s, 40)
    move_back(5)
    ver = lambda v: main.db.run("UPDATE phones SET app_version=?", v)
    ver("1.9.1 (700)")
    get = lambda who, v="1.9.1 (700)": c.post("/api/points", json={"points": [], "app_version": v}, headers=who).json()["notices"]
    at(c, s, 40, 1); at(c, j, 40.0001, 3)
    main.db.run("UPDATE notices SET due=1 WHERE due IS NOT NULL"); main.settle()
    ver("1.9.1 (700)")
    first, = get(s)
    assert first["name"] == "Casey" and "quiet" not in first
    c.post("/api/notices/seen", json={"ids": [first["id"]]}, headers=s)
    ver("1.9.1 (700)")
    got = at(c, k, 40.0002, 3)["notices"]  # Riley was in the car without signal
    assert got == []                       # and isn't told what he was there for
    changed, = get(s)
    assert changed == first | {"name": "Casey and Riley", "quiet": True}
    # An app that can't change an alert gets a second one instead.
    ver("1.8.0 (600)")
    at(c, b, 40.0001, 2.5)
    ver("1.8.0 (600)")
    extra = [n["name"] for n in get(s, "1.8.0 (600)") if n["id"] != first["id"]]
    assert extra == ["Alex"]


def test_markers(c, tmp_path):
    (casey,), (j,), b = family(c, "Casey")
    add = lambda n, lat, **k: c.post("/api/places", json={"name": n, "lat": lat, "lon": -75, "radius": 100} | k).json()["id"]
    home, shop, school = add("Home", 40), add("Walmart", 40.1), add("School", 40.2)
    on = lambda: {p["name"]: p["alerts"] for p in c.get("/api/state").json()["places"]}
    assert on() == {"Home": 1, "Walmart": 0, "School": 1}
    at(c, j, 40)
    move_back(5)
    at(c, j, 40.1, 3)
    main.db.run("UPDATE notices SET due=1 WHERE due IS NOT NULL"); main.settle()
    assert [(k, p) for k, _, p in news(c, b)] == [("leave", "Home")]                        # nobody is told about the store...
    assert ("arrive", "Walmart") in [(e["kind"], e["place"]) for e in c.get("/api/activity").json()]  # ...but it is on the list
    body = {"name": "Walmart", "lat": 40.1, "lon": -75, "radius": 100}
    c.put(f"/api/places/{shop}", json=body | {"alerts": True}); assert on()["Walmart"] == 1
    c.put(f"/api/places/{shop}", json=body); assert on()["Walmart"] == 1                    # an older app changes nothing
    c.put(f"/api/places/{home}", json={"name": "Home", "lat": 40, "lon": -75, "radius": 100, "category": "home", "alerts": False}); assert on()["Home"] == 1
    assert {w["place_id"] for w in c.get("/api/alerts", headers=b).json()["watches"]} == {home, shop, school}
    # Existing stores become markers, except where someone had chosen alerts.
    from app.db import DB
    d = DB(tmp_path / "x.db")
    d.run("INSERT INTO users(id,name,admin,color,created) VALUES(1,'Alex',1,'#000000',1),(2,'Casey',0,'#000000',1)")
    d.run("INSERT INTO places(id,name,lat,lon,radius,category) VALUES(1,'Target',1,1,100,'store'),(2,'Aldi',1,1,100,'store'),(3,'School',1,1,100,'school')")
    d.run("INSERT INTO watches VALUES(1,2,2,1,0)")
    d.run("ALTER TABLE places DROP COLUMN alerts")
    d.c.close()
    assert {p["name"]: p["alerts"] for p in DB(tmp_path / "x.db").all("SELECT * FROM places")} == {"Target": 0, "Aldi": 1, "School": 1}
    import re
    from pathlib import Path
    from app.db import MARKERS
    js = (Path(main.__file__).parent.parent / "static/app.js").read_text()
    assert re.findall(r"'(\w+)'", re.search(r"const MARKERS = \[(.*?)\]", js)[1]) == list(MARKERS)


def topic(c, uid, kind="place", pid=0, headers=None):
    return next(t for t in c.get(f"/api/people/{uid}/told", headers=headers).json()["topics"] if (t["topic"], t["place_id"]) == (kind, pid))


def test_admin_chooses_who_is_told(c, monkeypatch):
    """Alex's comings and goings reach only Casey, except at home, where everyone in the family is told."""
    monkeypatch.setattr(main, "HOLD_MS", {"arrive": 0, "leave": 0})
    casey, riley, pat = (c.post("/api/people", json={"name": n} | k).json()["id"] for n, k in (("Casey", {}), ("Riley", {"child": True}), ("Pat", {"role": "friend"})))
    phones = {n: connect(c, i) for n, i in (("alex", 1), ("casey", casey), ("riley", riley))}
    home = c.post("/api/places", json={"name": "Home", "lat": 40, "lon": -75, "radius": 100, "category": "home"}).json()["id"]
    work = c.post("/api/places", json={"name": "Work", "lat": 41, "lon": -75, "radius": 100}).json()["id"]
    assert topic(c, 1)["arrive"] == [casey, riley] and topic(c, 1, pid=home)["always"] and not topic(c, 1, pid=work)["own"]
    put = lambda **b: c.put("/api/people/1/told", json={"topic": "place"} | b)
    assert put(place_id=home, arrive=[], leave=[]).status_code == 409
    assert put(place_id=99, arrive=[], leave=[]).status_code == 404
    assert c.put("/api/people/1/told", json={"topic": "place", "arrive": []}, headers=phones["casey"]).status_code == 403  # not an admin
    assert put(arrive=[casey], leave=[casey]).status_code == 200
    assert topic(c, 1, pid=work)["arrive"] == [casey] == topic(c, 1, pid=work)["leave"]
    gym = c.post("/api/places", json={"name": "Gym", "lat": 42, "lon": -75, "radius": 100}).json()["id"]
    assert topic(c, 1, pid=gym)["arrive"] == [casey]  # new places follow
    # Riley can't get round it himself, and his page says so.
    assert {"target": 1, "place_id": work, "arrive": True, "leave": True} in c.get("/api/alerts", headers=phones["riley"]).json()["closed"]
    c.put(f"/api/places/{work}/alerts", json=[{"target": 1, "arrive": True, "leave": True}], headers=phones["riley"])
    assert topic(c, 1, pid=work)["arrive"] == [casey]
    report(c, phones["alex"], 40, 10, 60); report(c, phones["alex"], 41, 8, 40)
    main.settle()
    got = lambda n: [(x["kind"], x["place"]) for x in c.post("/api/points", json={"points": []}, headers=phones[n]).json()["notices"]]
    assert ("arrive", "Work") in got("casey") and ("leave", "Home") in got("casey")
    assert got("riley") == [("leave", "Home")]
    # One place can differ, and go back to following the rest. Turning someone on undoes their own "no".
    c.put(f"/api/places/{work}/alerts", json=[{"target": 1}], headers=phones["casey"])
    assert topic(c, 1, pid=work)["arrive"] == []
    put(place_id=work, arrive=[casey, riley], leave=[casey])
    t = topic(c, 1, pid=work)
    assert t["own"] and t["arrive"] == [casey, riley] and t["leave"] == [casey]
    put(place_id=work, same=True)
    assert topic(c, 1, pid=work)["arrive"] == [casey] and not topic(c, 1, pid=work)["own"]
    # The other kinds.
    c.put("/api/people/1/told", json={"topic": "battery", "who": [casey]})
    c.post("/api/points", json={"points": [], "battery": 50}, headers=phones["alex"]); c.post("/api/points", json={"points": [], "battery": 5}, headers=phones["alex"])
    assert "low_battery" in [k for k, _ in got("casey")] and "low_battery" not in [k for k, _ in got("riley")]
    assert topic(c, 1, "speed")["can"] == [casey]
    c.put("/api/alerts", json={"battery": False}, headers=phones["casey"])
    assert topic(c, 1, "battery")["muted"] == [casey]


def test_map_layers(c):
    import io
    import httpx
    from PIL import Image
    asked, down = [], set()

    def pic(size, color, kind):
        out = io.BytesIO(); Image.new("RGB", size, color).save(out, kind); return out.getvalue()

    def answer(q):
        asked.append(str(q.url))
        if any(d in str(q.url) for d in down):
            return httpx.Response(500)
        if "exportImage" in str(q.url):
            return httpx.Response(200, content=pic((1024, 1024), "green", "JPEG"), headers={"content-type": "image/jpeg"})
        if "nationalmap" in str(q.url):
            return httpx.Response(200, content=pic((256, 256), "red", "JPEG"), headers={"content-type": "image/jpeg"})
        if "own.test" in str(q.url):
            return httpx.Response(200, content=pic((256, 256), "blue", "JPEG"), headers={"content-type": "image/jpeg"})
        if "bad.test" in str(q.url):
            return httpx.Response(200, text="<html>", headers={"content-type": "text/html"})
        return httpx.Response(200, content=pic((256, 256), "white", "PNG"), headers={"content-type": "image/png"})
    main.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    z, x, y = 18, 69000, 104000
    color = lambda r: Image.open(io.BytesIO(r.content)).convert("RGB").getpixel((128, 128))
    assert c.get(f"/tiles/{z}/{x}/{y}.png").headers["content-type"] == "image/png"  # what older apps ask for
    down.add("exportImage")
    r = c.get(f"/tiles/photo/{z}/{x}/{y}.png")
    assert color(r)[0] > 200 and r.headers["x-tile"] == "draft" and "max-age=60" in r.headers["cache-control"]  # enlarged for now
    down.clear(); main.maps.resting.clear()
    r = c.get(f"/tiles/photo/{z}/{x}/{y}.png")
    assert color(r)[1] > 100 and color(r)[0] < 40 and r.headers["x-tile"] == "final"
    n = len(asked)
    assert c.get(f"/tiles/photo/{z}/{x + 1}/{y}.png").status_code == 200 and len(asked) == n  # cut from the same photo
    assert c.get(f"/tiles/hybrid/{z}/{x}/{y}.png").headers["content-type"] == "image/jpeg"
    n = len(asked)
    assert c.get(f"/tiles/hybrid/{z}/{x}/{y}.png").status_code == 200 and len(asked) == n
    for bad in (f"nope/{z}/{x}/{y}", "photo/20/1/1", "photo/2/9/1"):
        assert c.get(f"/tiles/{bad}.png").status_code == 404
    assert c.put("/api/maps", json={"photo": "https://own.test/{z}/{x}"}).status_code == 400
    assert c.put("/api/maps", json={"photo": "https://bad.test/{z}/{x}/{y}"}).status_code == 400
    assert c.put("/api/maps", json={"photo": "https://own.test/{z}/{y}/{x}?key=SECRET", "photo_credit": "Own"}).status_code == 200
    assert color(c.get(f"/tiles/photo/{z}/{x}/{y}.png"))[2] > 200
    st = c.get("/api/state")
    assert st.json()["config"]["photo_attribution"] == "Own" and "SECRET" not in st.text


def visits(uid, lat, days, lon=-75.0):
    for d in days:
        main.db.run("INSERT INTO stops VALUES(?,?,?,?)", uid, int(time.time() * 1000) - d * 86_400_000, lat, lon)


def test_place_suggestions(c):
    sam, kid = (c.post("/api/people", json={"name": n} | k).json()["id"] for n, k in (("Sam", {}), ("Kid", {"child": True})))
    s, k, alex = connect(c, sam), connect(c, kid), connect(c, 1)
    main.db.run("INSERT INTO kv VALUES('stops_filled','1')")
    for uid, phone in ((sam, s), (kid, k)):
        visits(uid, 43.0, (3, 5))
        report(c, phone, 43.0003, 12, 0)
    main.minute(); main.minute()
    g = c.get("/api/suggestions", headers=s).json()
    assert len(g) == 1 and g[0]["visits"] == 3 and abs(g[0]["lat"] - 43) < .001
    assert c.get("/api/suggestions", headers=k).json() == [] == c.get("/api/suggestions", headers=alex).json()  # children aren't asked, others don't see it
    sync = lambda: c.post("/api/points", json={"points": []}, headers=s).json()["suggestions"]
    assert len(sync()) == 1
    assert c.post(f"/api/suggestions/{g[0]['id']}", json={"answer": "no"}, headers=alex).status_code == 404
    c.post(f"/api/suggestions/{g[0]['id']}", json={"answer": "seen"}, headers=s)
    assert sync() == [] and len(c.get("/api/suggestions", headers=s).json()) == 1  # shown once, still listed under Places
    c.post(f"/api/suggestions/{g[0]['id']}", json={"answer": "no"}, headers=s)
    main.minute()
    assert c.get("/api/suggestions", headers=s).json() == []  # never again for this spot
    who = {p["id"]: p["suggest"] for p in c.get("/api/people").json()}
    assert who[sam] and not who[kid]
    assert c.put(f"/api/people/{kid}", json={"name": "Kid", "child": True, "suggest": True}).status_code == 200
    main.minute()
    assert len(c.get("/api/suggestions", headers=k).json()) == 1
    c.post("/api/places", json={"name": "Karate", "lat": 43.0001, "lon": -75})
    assert c.get("/api/suggestions", headers=k).json() == []  # it has a name now


def test_suggestions_from_history(c):
    """The first run after the update looks back, so nobody has to start over."""
    sam = c.post("/api/people", json={"name": "Sam"}).json()["id"]
    s = connect(c, sam)
    for days in (4, 2):
        report(c, s, 43, 15, days * 1440); report(c, s, 43.2, 3, days * 1440 - 60)
    report(c, s, 43, 15, 0)
    main.minute()
    assert [g["visits"] for g in c.get("/api/suggestions", headers=s).json()] == [3]


def test_home_assistant_may_show_pring(c):
    code = c.post("/api/ha/pair-code", json={"origin": "https://x.test"}).json()["code"]
    ha = {"Authorization": "Bearer " + c.post("/api/pair", json={"code": code, "kind": "ha"}).json()["token"]}
    csp = lambda path="/": c.get(path).headers["content-security-policy"]
    assert "frame-ancestors 'none'" in csp() and c.get("/").headers["x-frame-options"] == "DENY"
    assert c.put("/api/ha/frame", json={"origins": ["https://evil.test"]}).status_code == 403  # a person can't open it up
    for bad in ("https://a.test; script-src *", "*", "https://*.test", "javascript:x"):
        assert c.put("/api/ha/frame", json={"origins": [bad]}, headers=ha).status_code == 422
    assert c.put("/api/ha/frame", json={"origins": ["https://ha.test:8123"]}, headers=ha).status_code == 200
    assert csp().endswith("frame-ancestors https://ha.test:8123") and "x-frame-options" not in c.get("/").headers
    assert "frame-ancestors 'none'" in csp("/api/state")
    assert c.get("/api/people/1/told", headers=ha).status_code == 200
    c.delete("/api/ha/connections/" + c.get("/api/ha/connections").json()[0]["id"])
    assert "frame-ancestors 'none'" in csp()


# ---------------------------------------------------------------- battery and resilience

def test_reports_over_the_open_connection(c, monkeypatch):
    phone = connect(c, 1)
    now = int(time.time() * 1000)
    body = {"points": [{"ts": now - 1000, "lat": 40, "lon": -75, "acc": 5}], "battery": 70, "power": "asleep", "app_version": "1.11.0 (5)"}
    with socket(c, phone) as ws:
        assert ws.receive_json()["live"] == 1

        def ask(m):
            ws.send_text(json.dumps({"type": "points", "n": 7, "body": m}, separators=(",", ":")) if isinstance(m, dict) else m)
            while (r := ws.receive_json())["type"] != "points":
                pass
            return r
        r = ask(body)
        assert r["n"] == 7 and r["code"] == 200 and r["reply"]["config"]["rest_interval_s"] == 60 and "sos" in r["reply"]
        ask(body)  # the same one again changes nothing
        assert main.db.one("SELECT COUNT(*) AS n FROM points")["n"] == 1
        d = c.get("/api/people/1/phone").json()
        assert d["power"] == "asleep" and d["version"] == "1.11.0"
        # Whatever else comes in is answered, and the connection survives it.
        for bad in ({"points": "x"}, {}, body | {"gps": "?"}, '{"type":"points","n":1', '{"type":"points","n":"x","body":[]}', '{"type":"points"' + "[" * 30000):
            assert ask(bad)["code"] == 422
        monkeypatch.setattr(main, "UPLOADS", (1, 60))
        assert ask(body)["code"] == 429
        main.attempts.clear()
        main.db.run("DELETE FROM tokens WHERE kind='device'")
        assert ask(body)["code"] == 401  # disconnected in the meantime
    # Only a phone's own connection takes them.
    with socket(c, {"Origin": "http://testserver"}) as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "points", "n": 1, "body": body}, separators=(",", ":")))
        assert c.post("/api/points", json=body).status_code == 403
    assert main.db.one("SELECT COUNT(*) AS n FROM points")["n"] == 1


def test_one_phone_cannot_keep_the_server_busy(c, monkeypatch):
    phone = connect(c, 1)
    codes = [c.post("/api/points", json={"points": []}, headers=phone).status_code for _ in range(main.UPLOADS[0] + 1)]
    assert set(codes[:-1]) == {200} and codes[-1] == 429
    monkeypatch.setattr(main, "MAX_SOCKETS", 2)
    from starlette.websockets import WebSocketDisconnect
    me = {"Origin": "http://testserver"}
    with socket(c, me) as a, socket(c, me) as b:
        a.receive_json(), b.receive_json()
        with socket(c, me) as third:
            assert third.receive_json()["type"] == "state"
            with pytest.raises(WebSocketDisconnect):  # the oldest makes room
                while True:
                    a.receive_json()


def test_battery_use():
    from app.power import usage
    h = 3_600_000
    row = lambda t, level, charging=0, v="1.10.0": {"ts": int(t * h), "level": level, "charging": charging, "version": v}
    rows = [row(0, 90), row(1, 86), row(2, 82), row(3, 78), row(3.5, 78, 1), row(5, 100, 1), row(6, 100), row(6.5, 99, 0, "1.11.0"), row(8.5, 98, 0, "1.11.0"), row(10.5, 97, 0, "1.11.0"), row(40, 20, 0, "1.11.0")]
    new, old = usage(rows)
    assert (new["version"], new["per_hour"], new["hours"]) == ("1.11.0", 0.5, 4)  # the day it was off isn't counted
    assert old["version"] == "1.10.0" and 3.3 < old["per_hour"] < 3.6
    assert usage([]) == [] == usage(rows[:2])


def test_battery_use_from_before(tmp_path):
    d = DB(tmp_path / "x.db")
    d.run("INSERT INTO users(id,name,admin,color,created) VALUES(1,'Alex',1,'#1769C7',1)")
    for i in range(600):
        d.run("INSERT INTO points(user_id,ts,lat,lon,battery) VALUES(1,?,40,-75,?)", i * 60_000, 90 - i // 20)
    d.run("DELETE FROM kv WHERE key='battery_log'")
    d.c.close()
    d = DB(tmp_path / "x.db")
    from app.power import usage
    assert usage(d.all("SELECT * FROM battery_log ORDER BY ts"))[0] | {"last": 0} == {"version": "", "per_hour": 3.0, "hours": 9, "last": 0}


def test_a_damaged_database_does_not_push_out_good_backups(c, monkeypatch):
    from app import backup
    good = backup.make(3)
    real = backup.sqlite3.connect

    class Broken:
        def __init__(self, x): self.x = x
        def __getattr__(self, n): return getattr(self.x, n)
        def __enter__(self): return self.x.__enter__()
        def __exit__(self, *a): return self.x.__exit__(*a)
        def execute(self, q, *a): return self.x.execute("SELECT 'row 3 missing'") if "quick_check" in q else self.x.execute(q, *a)
        def backup(self, to, **k): return self.x.backup(to.x, **k)
    monkeypatch.setattr(backup.sqlite3, "connect", lambda p: Broken(real(p)))
    monkeypatch.setattr(main.time, "localtime", lambda *a: time.struct_time((2026, 1, 1, 3, 0, 0, 3, 1, 0)))
    main.minute()
    assert [b["name"] for b in backup.listing()] == [good] and not (settings.DATA_DIR / "backup.tmp").exists()
    assert "backup failed" in c.get("/api/messages").json()[-1]["text"]


def test_new_connections_are_announced(c):
    said = lambda: [m["text"] for m in c.get("/api/messages").json()]
    connect(c, 1)
    assert said() == []  # a first phone is no surprise
    connect(c, 1)
    assert "moved to another phone" in said()[-1]
    code = c.post("/api/ha/pair-code", json={"origin": "https://x.test"}).json()["code"]
    assert c.post("/api/pair", json={"code": code, "kind": "ha"}).json().keys() == {"token", "name"}
    assert "Home Assistant was just connected" in said()[-1]
