"""Runs the integration inside a real Home Assistant core, with a stand-in server."""
import json
from datetime import timedelta

import pytest
from aiohttp import WSMsgType, web
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_capture_events


def person(uid=1, name="Sam", place="Home", mins=90):
    now = int(dt_util.utcnow().timestamp() * 1000)
    spot = {"kind": "place" if place else "moving", "place_id": 1 if place else None, "name": place, "since": now - mins * 60000 - 500}
    return {"id": uid, "name": name, "color": "#000000", "paired": True, "battery": 40, "charging": False, "gps": "ok",
            "last_seen": now, "phone": "Pixel", "app_version": "1.0.0", "spot": spot, "face": "0123456789ab",
            "trip": {"name": "Work", "eta": now + 600000, "eta_from": "navigation", "lat": 41.0, "lon": -75.0, "place_id": None},
            "fix": {"ts": now, "lat": 40.0, "lon": -75.0, "acc": 6.4, "alt": 1, "speed": 0.0, "bearing": 0}}


@pytest.fixture
async def server(aiohttp_server, socket_enabled):
    app, st = web.Application(), {"pings": [], "sockets": []}
    st["state"] = {"type": "state", "version": "1.0.0", "config": {"offline_after_s": 300}, "people": [person()], "places": [{"id": 5, "name": "Work", "lat": 1.0, "lon": 2.0, "radius": 80, "icon": "work", "category": "work", "friends": 0, "alerts": 1}], "sos": []}

    async def pair(r):
        ok = (await r.json())["code"] == "GOOD"
        return web.json_response({"token": "t", "name": "Pring"} if ok else {"detail": "no"}, status=200 if ok else 403)

    async def state(r):
        assert r.headers["Authorization"] == "Bearer t"
        return web.json_response(st["state"])

    async def ping(r):
        st["pings"].append(r.match_info["id"])
        if r.can_read_body:
            st["loud"] = await r.json()
        return web.json_response({})

    async def message(r):
        st["message"] = await r.json()
        return web.json_response({})

    async def off(r):
        st["off"] = (r.match_info["id"], (await r.json())["until"])
        return web.json_response({})

    async def picture(r):
        assert r.headers["Authorization"] == "Bearer t"
        photo = "/photo/" in r.path or "/hybrid/" in r.path
        return web.Response(body=b"PNG" + r.path.encode(), content_type="image/jpeg" if photo else "image/png", headers={"X-Tile": "draft"} if photo else {})

    async def at(r):
        t = int(r.query["ts"])
        return web.json_response({"lat": 1.5, "lon": 2, "acc": 5, "kind": "exact", "segment": {"kind": "stay", "name": "Home", "start": t - 600000, "end": t + 600000}})

    async def frame(r):
        st["frame"] = (await r.json())["origins"]
        return web.json_response({"url": "https://pring.example.com"})

    async def change(r):
        st["change"] = (r.method, r.path, await r.json() if r.can_read_body else None)
        return web.json_response({"id": 9})

    async def told(r):
        place = {"topic": "place", "place_id": 0, "name": None, "arrive": [2], "leave": [2, 3], "muted": [3]}
        return web.json_response({"people": [{"id": 2, "name": "Dana"}, {"id": 3, "name": "Lee"}], "topics": [place, {"topic": "battery", "who": [3], "muted": []}]})

    async def ws(r):
        s = web.WebSocketResponse()
        await s.prepare(r)
        st["sockets"].append(s)
        await s.send_json(st["state"])
        async for _ in s:
            pass
        return s

    app.add_routes([web.post("/api/messages", message), web.put("/api/people/{id}/off", off), web.get("/tiles/{z}/{x}/{y}", picture), web.get("/tiles/{layer}/{z}/{x}/{y}", picture), web.put("/api/ha/frame", frame), web.post("/api/places", change), web.put("/api/places/{id}", change),
                    web.delete("/api/places/{id}", change), web.put("/api/people/{id}/told", change), web.get("/api/people/{id}/told", told), web.post("/api/suggestions/{id}", change),
                    web.get("/api/people/{id}/face/{key}", picture), web.post("/api/pair", pair), web.get("/api/state", state), web.post("/api/people/{id}/ping", ping),
                    web.get("/api/people/{id}/at", at), web.get("/api/ws", ws)])
    st["url"] = str((await aiohttp_server(app)).make_url("/"))
    return st


async def settle(hass, cond):
    import asyncio
    for _ in range(100):
        await hass.async_block_till_done()
        if cond():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("Timed out")


async def test_everything(hass, server, hass_client_no_auth, hass_ws_client):
    r = await hass.config_entries.flow.async_init("pring", context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": server["url"], "code": "BAD"})
    assert r["errors"] == {"code": "invalid_code"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": server["url"], "code": "GOOD"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await settle(hass, lambda: server["sockets"])

    val = lambda e: hass.states.get(e).state
    assert val("sensor.sam_place") == "Home" and val("sensor.sam_time_at_place") == "90"
    assert val("sensor.sam_battery") == "40" and val("binary_sensor.sam_phone_reporting") == "on"
    assert hass.states.get("device_tracker.sam").attributes["latitude"] == 40.0
    assert val("binary_sensor.sam_call_for_help") == "off"

    await hass.services.async_call("button", "press", {"entity_id": "button.sam_ping"}, blocking=True)
    assert server["pings"] == ["1"] and "loud" not in server

    assert val("sensor.sam_destination") == "Work" and val("sensor.sam_arrival_time") not in ("unknown", "unavailable")
    await hass.services.async_call("button", "press", {"entity_id": "button.sam_ring_on_silent"}, blocking=True)
    assert server["loud"] == {"loud": True, "message": ""}
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.sam_day_off"}, blocking=True)
    assert server["off"] == ("1", "today")
    sam = next(iter(dr.async_get(hass).devices.get_devices_for_config_entry_id(r["result"].entry_id))).id
    await hass.services.async_call("pring", "ring", {"device_id": sam, "message": "Dinner"}, blocking=True)
    assert server["loud"]["message"] == "Dinner"
    await hass.services.async_call("pring", "send_message", {"message": "Garage is open"}, blocking=True)
    assert server["message"] == {"to": None, "text": "Garage is open"}

    # What the dashboard cards use.
    page = await hass_ws_client(hass)
    await page.send_json_auto_id({"type": "pring/subscribe"})
    assert (await page.receive_json())["success"]
    d = (await page.receive_json())["event"]["servers"][0]
    assert d["people"][0]["name"] == "Sam" and d["ok"]
    await page.send_json_auto_id({"type": "pring/ping", "server": d["id"], "person": 1, "loud": True})
    assert (await page.receive_json())["success"] and server["pings"][-1] == "1"
    http = await hass_client_no_auth()
    pic = lambda path, key: http.get(f"/api/pring/{d['id']}/{path}?key={key}")
    ok = await pic("tiles/10/300/400.png", d["key"])
    assert ok.status == 200 and await ok.read() == b"PNG/tiles/10/300/400.png"
    sharp = await pic("tiles/hybrid/10/300/400.png", d["key"])
    assert sharp.status == 200 and sharp.content_type == "image/jpeg" and "max-age=60" in sharp.headers["Cache-Control"]
    assert (await pic("tiles/other/10/300/400.png", d["key"])).status == 404
    assert (await http.get(hass.states.get("device_tracker.sam").attributes["entity_picture"])).status == 200
    for path, key in (("tiles/10/300/400.png", "wrong"), ("tiles/10/300/400.png", ""), ("state", d["key"]), ("tiles/../api/state", d["key"])):
        assert (await pic(path, key)).status == 404
    assert "pring-map-card" in await (await http.get("/pring_cards/pring-cards.js")).text()

    sock, sos, moved = server["sockets"][0], async_capture_events(hass, "pring_sos"), async_capture_events(hass, "pring_place_changed")
    alert = {"id": "a", "user_id": 1, "name": "Sam", "started": 1, "ended": None, "lat": 1, "lon": 2, "people": []}
    await sock.send_json({"type": "sos", "sos": alert})
    await sock.send_json({"type": "sos", "sos": alert})
    await settle(hass, lambda: val("binary_sensor.sam_call_for_help") == "on")
    await sock.send_json({"type": "sos", "sos": alert | {"ended": 5}})
    await sock.send_json({"type": "person", "person": person(place=None, mins=1)})
    await settle(hass, lambda: val("sensor.sam_place") == "Moving")
    assert [e.data["active"] for e in sos] == [True, False]
    assert moved[0].data["from"] == "Home" and moved[0].data["to"] is None

    news = async_capture_events(hass, "pring_alert")
    await sock.send_json({"type": "event", "event": {"id": 1, "ts": 1, "user_id": 1, "name": "Sam", "kind": "low_battery", "place": None, "value": "9"}})
    await settle(hass, lambda: news)
    assert news[0].data["kind"] == "low_battery" and news[0].data["value"] == "9"

    hint = async_capture_events(hass, "pring_suggestion")
    await sock.send_json({"type": "suggest", "suggestion": {"id": 4, "user_id": 1, "name": "Sam", "ts": 1, "lat": 40.0, "lon": -75.0, "visits": 3, "address": "12 Elm St"}})
    await settle(hass, lambda: hint)
    assert hint[0].data["visits"] == 3 and hint[0].data["address"] == "12 Elm St"

    async def act(action, **data):
        await hass.services.async_call("pring", action, data, blocking=True)
        return server["change"]
    assert await act("dismiss_suggestion", suggestion=4) == ("POST", "/api/suggestions/4", {"answer": "no"})
    assert await act("add_place", name="Karate", location={"latitude": 40, "longitude": -75, "radius": 10}, category="fun") == (
        "POST", "/api/places", {"name": "Karate", "radius": 30, "lat": 40.0, "lon": -75.0, "category": "fun"})
    assert await act("update_place", place="work", name="Office", alerts=False) == (
        "PUT", "/api/places/5", {"name": "Office", "lat": 1.0, "lon": 2.0, "radius": 80, "icon": "work", "category": "work", "friends": False, "alerts": False})
    assert (await act("remove_place", place="Work"))[:2] == ("DELETE", "/api/places/5")
    assert await act("set_alerts", device_id=sam, tell=[sam]) == ("PUT", "/api/people/1/told", {"topic": "place", "place_id": 0, "arrive": [1], "leave": [1]})
    assert await act("set_alerts", device_id=sam, place="Work", when="leaves") == ("PUT", "/api/people/1/told", {"topic": "place", "place_id": 5, "leave": []})
    assert await act("set_alerts", device_id=sam, about="battery", tell=[sam]) == ("PUT", "/api/people/1/told", {"topic": "battery", "who": [1]})
    with pytest.raises(ServiceValidationError):
        await act("remove_place", place="Nowhere")
    a = await hass.services.async_call("pring", "who_is_told", {"device_id": sam}, blocking=True, return_response=True)
    assert a == {"places": {"All other places": {"arrives": ["Dana"], "leaves": ["Dana"]}}, "battery": ["Lee"]}

    # The whole of Pring in the sidebar, only for this Home Assistant's own addresses, and gone when switched off.
    assert hass.data["frontend_panels"]["pring"].config == {"url": "https://pring.example.com"}
    await hass.config.async_update(external_url="https://ha.example.com", internal_url="http://192.168.1.4:8123")
    await settle(hass, lambda: "https://ha.example.com" in server["frame"])
    assert "http://192.168.1.4:8123" in server["frame"]
    f = await hass.config_entries.options.async_init(r["result"].entry_id)
    await hass.config_entries.options.async_configure(f["flow_id"], {"panel": False})
    await settle(hass, lambda: "pring" not in hass.data["frontend_panels"] and len(server["sockets"]) > 1)
    sock = server["sockets"][-1]

    dev = dr.async_get(hass).devices.get_devices_for_config_entry_id(r["result"].entry_id)[0]
    a = await hass.services.async_call("pring", "location_at", {"device_id": dev.id, "time": "2026-01-02 03:04:00"}, blocking=True, return_response=True)
    assert a["place"] == "Home" and a["duration_min"] == 20

    await sock.send_json(server["state"] | {"people": [person(2, "Dana")]})  # Sam removed, Dana added
    await settle(hass, lambda: hass.states.get("sensor.dana_place") and not hass.states.get("sensor.sam_place"))
    entry = r["result"]
    f = await hass.config_entries.flow.async_init("pring", context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": entry.entry_id})
    f = await hass.config_entries.flow.async_configure(f["flow_id"], {"url": "nonsense"})
    assert f["errors"] == {"url": "invalid_url"}
    f = await hass.config_entries.flow.async_configure(f["flow_id"], {"url": server["url"] + "manage"})
    assert f["reason"] == "reconfigure_successful" and entry.data["url"] == server["url"].rstrip("/")
    await settle(hass, lambda: len(server["sockets"]) > 2)
    sock = server["sockets"][-1]
    await sock.close(code=4401)
    await settle(hass, lambda: hass.config_entries.flow.async_progress_by_handler("pring"))
    assert await hass.config_entries.async_unload(r["result"].entry_id)
