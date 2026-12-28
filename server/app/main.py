import asyncio
import base64
import binascii
import hashlib
import json
import logging
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, urlencode, urlsplit

import httpx
import segno
import websockets
from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import VERSION, access, backup, maps, power, settings
from .db import AVATARS, CATEGORIES, COLORS, DB, MARKERS, check_password, digest, guess_category, guess_icon, hash_password, now_ms, words_of
from .events import movement
from .hub import Client, Hub
from .settings import Config
from .trips import ARRIVED_M, estimate, speeding
from .tracking import Fix, Place, StayTracker, distance_m, locate, timeline

log = logging.getLogger("pring")
STATIC = Path(__file__).parent.parent / "static"
DAY = 86_400_000
SESSION_MS = 90 * DAY
IDLE_MS = 30 * DAY  # a browser nobody used for this long is signed out
PAIR_MS = 30 * 60_000
INVITE_MS = 7 * DAY
PING_TTL_MS = 10 * 60_000

db: DB
hub = Hub()


# ---------------------------------------------------------------- lifecycle

def cleanup():
    cfg, now = db.config(), now_ms()
    db.run("DELETE FROM points WHERE ts < ?", now - cfg.retention_days * DAY)
    db.run("DELETE FROM battery_log WHERE ts < ?", now - cfg.retention_days * DAY)
    db.run("DELETE FROM pings WHERE created < ?", now - cfg.retention_days * DAY)
    db.run("DELETE FROM events WHERE ts < ?", now - cfg.retention_days * DAY)
    db.run("DELETE FROM drive_events WHERE ts < ?", now - cfg.retention_days * DAY)
    db.run("DELETE FROM messages WHERE ts < ?", now - cfg.retention_days * DAY)
    db.run("DELETE FROM trips WHERE started < ?", now - cfg.retention_days * DAY)
    db.run("DELETE FROM pair_codes WHERE expires < ?", now)
    db.run("DELETE FROM tokens WHERE expires < ? OR (kind='web' AND last_used < ?)", now, now - IDLE_MS)
    db.run("DELETE FROM browsers WHERE last_used < ?", now - 365 * DAY)
    db.run("DELETE FROM access_log WHERE ts < ? OR id <= (SELECT MAX(id) FROM access_log) - 5000", now - 90 * DAY)
    old = time.time() - settings.TILE_CACHE_DAYS * 2 * 86400
    for f in (settings.DATA_DIR / "tiles").rglob("*"):
        with suppress(OSError):
            if f.is_file() and f.stat().st_mtime < old:
                f.unlink()


async def janitor():
    while True:
        try:
            await asyncio.to_thread(cleanup)
        except Exception:
            log.exception("Cleanup failed; will retry in an hour")
        await asyncio.sleep(3600)


def minute():
    """Once a minute: people who didn't arrive, trips that went nowhere, phones that went silent, and the nightly backup."""
    cfg, now = db.config(), now_ms()
    check_routines()
    note_stops()
    for t in db.all("SELECT * FROM trips WHERE ended IS NULL"):
        if now > max(t["eta"] or 0, t["seen"]) + 2 * 3_600_000 or now - t["started"] > DAY:
            end_trip(t, "forgotten")
    for p in db.all("""SELECT p.user_id, p.last_seen FROM phones p WHERE p.quiet=0 AND p.last_seen<?
                       AND EXISTS(SELECT 1 FROM tokens t WHERE t.user_id=p.user_id AND t.kind='device')""", now - cfg.quiet_alert_min * 60_000):
        db.run("UPDATE phones SET quiet=1 WHERE user_id=?", p["user_id"])
        happened(p["user_id"], "quiet", now, value=str(p["last_seen"]))
    today = time.strftime("%Y-%m-%d")
    last = db.one("SELECT value FROM kv WHERE key='backup_day'")
    if time.localtime().tm_hour == cfg.backup_hour and (not last or last["value"] != today):
        db.run("INSERT OR REPLACE INTO kv VALUES('backup_day',?)", today)
        try:
            log.info("Backed up the database to %s", backup.make(cfg.backup_keep))
        except Exception as e:
            log.exception("The nightly backup failed")
            tell_admins(f"Last night's backup failed: {str(e)[:200] or type(e).__name__}. The older backups are still there. Look under Settings, Backups.")


async def every_minute():
    while True:
        await asyncio.sleep(60)
        try:
            await asyncio.to_thread(minute)
        except Exception:
            log.exception("The once-a-minute check failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global db
    db = DB()
    hub.loop = asyncio.get_running_loop()
    access.Gate.load(proxies())
    if not db.one("SELECT 1 FROM users"):
        r = db.one("SELECT value FROM kv WHERE key='setup_code'")
        code = r["value"] if r else new_code()
        db.run("INSERT OR REPLACE INTO kv VALUES('setup_code',?)", code)
        print(f"\n{'=' * 56}\n  {settings.APP_NAME} is ready to set up.\n  Setup code: {code}\n{'=' * 56}\n", flush=True)
    app.state.http = httpx.AsyncClient(
        timeout=15, follow_redirects=True,
        headers={"User-Agent": f"Pring/{VERSION} (self-hosted; +https://github.com/gigabytegrove/pring-location)"})
    tasks = [asyncio.create_task(janitor()), asyncio.create_task(every_minute()), asyncio.create_task(keep_settling())]
    yield
    for t in tasks:
        t.cancel()
    await app.state.http.aclose()


app = FastAPI(title=settings.APP_NAME, version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.exception_handler(RequestValidationError)
async def explain(request: Request, e: RequestValidationError):
    """Say what was wrong in words, instead of a bare 422."""
    parts = [f"{x['loc'][-1]}: {x['msg']}" for x in e.errors()[:3]]
    log.warning("Refused %s %s: %s", request.method, request.url.path, "; ".join(parts))
    return JSONResponse({"detail": "That wasn't accepted. " + ". ".join(parts)}, 422)


@app.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    frames = await asyncio.to_thread(frame_origins) if request.url.path in ("/", "/manage") else []
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors " + (" ".join(frames) or "'none'"))
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    if not frames:
        r.headers["X-Frame-Options"] = "DENY"
    r.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    r.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    r.headers["Permissions-Policy"] = "camera=(), microphone=(), payment=(), usb=()"
    if request.url.scheme == "https":  # browsers then refuse to visit this name without encryption
        r.headers["Strict-Transport-Security"] = "max-age=31536000"
    if re.fullmatch(r"/api/people/\d+/photo/\w+", request.url.path) and r.status_code == 200:
        r.headers["Cache-Control"] = "private, max-age=31536000, immutable"  # a new photo gets a new address
    elif request.url.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    elif "Cache-Control" not in r.headers:
        r.headers["Cache-Control"] = "no-cache"
    return r


app.add_middleware(access.Gate)  # added last, so it runs first


# ---------------------------------------------------------------- auth

class Who(BaseModel):
    user_id: int | None
    name: str
    kind: str       # web (password login), app (the phone's built-in map), device (the phone), ha
    admin: bool
    token: str
    friend: bool = False


def resolve(token: str | None) -> Who | None:
    if not token:
        return None
    h, now = digest(token), now_ms()
    t = db.one("""SELECT t.*, u.name, u.admin, u.role FROM tokens t LEFT JOIN users u ON u.id=t.user_id
                  WHERE t.hash=? AND (t.expires IS NULL OR t.expires>?) AND (t.kind<>'web' OR t.last_used>?)""", h, now, now - IDLE_MS)
    if not t:
        return None
    if now - t["last_used"] > 60_000:
        db.run("UPDATE tokens SET last_used=? WHERE hash=?", now, h)
    # Admin rights need a password login: a lost phone can't change the server.
    return Who(user_id=t["user_id"], name=t["name"] or t["label"] or "Home Assistant", kind=t["kind"],
               admin=bool(t["admin"]) and t["kind"] == "web", token=h, friend=t["role"] == "friend")


def credentials(conn) -> tuple[str | None, bool]:
    auth = conn.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip(), False
    return conn.cookies.get("pring"), True


def signed_in(request: Request) -> Who:
    token, cookie = credentials(request)
    if cookie and request.method not in ("GET", "HEAD") and request.headers.get("x-pring") != "1":
        raise HTTPException(403, "Missing request header")
    who = resolve(token)
    if not who:
        raise HTTPException(401, "Sign in to continue")
    return who


def admin(who: Who = Depends(signed_in)) -> Who:
    if not who.admin:
        raise HTTPException(403, "Only an admin signed in with a password can do this")
    return who


def manager(who: Who = Depends(signed_in)) -> Who:
    """An admin, or the Home Assistant an admin connected."""
    if not who.admin and who.kind != "ha":
        raise HTTPException(403, "Only an admin signed in with a password can do this")
    return who


def person(who: Who = Depends(signed_in)) -> Who:
    if who.user_id is None:
        raise HTTPException(403, "This needs a person's account")
    return who


def phone(who: Who = Depends(signed_in)) -> Who:
    if who.kind != "device":
        raise HTTPException(403, "This needs a connected phone")
    return who


attempts = access.Limits()


def throttle(who: str, limit=10, window=300):
    attempts.take((who, limit, window))


def client_ip(r: Request) -> str:
    return r.client.host if r.client else "?"


def new_code() -> str:
    a = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(a) for _ in range(12))
    return "-".join(raw[i:i + 4] for i in (0, 4, 8))


def tidy_code(code: str) -> str:
    raw = re.sub(r"[^A-Z0-9]", "", code.upper())
    return "-".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def set_cookie(request: Request, response: Response, name: str, value: str, ms: int):
    response.set_cookie(name, value, max_age=ms // 1000, httponly=True, samesite="strict", secure=request.url.scheme == "https", path="/")


def start_session(request: Request, response: Response, user_id: int, kind="web"):
    t = db.new_token(kind, user_id, access.browser_name(request.headers.get("user-agent", "")) if kind == "web" else "App", SESSION_MS, client_ip(request))
    set_cookie(request, response, "pring", t, SESSION_MS)
    return t


def known_browser(request: Request, uid: int | None) -> str | None:
    """This person has signed in from this browser before. Then nobody's wrong guesses can lock them out of it."""
    t = request.cookies.get("pring_browser")
    h = t and digest(t)
    return h if h and uid and db.one("SELECT 1 FROM browsers WHERE hash=? AND user_id=?", h, uid) else None


def remember_browser(request: Request, response: Response, uid: int):
    if h := known_browser(request, uid):
        db.run("UPDATE browsers SET last_used=? WHERE hash=?", now_ms(), h)
        return
    t = secrets.token_urlsafe(32)
    db.run("INSERT INTO browsers VALUES(?,?,?)", digest(t), uid, now_ms())
    set_cookie(request, response, "pring_browser", t, 365 * DAY)


def note(request: Request, what: str, uid: int | None = None, about=""):
    """The access log an admin sees under Settings, Security. Refusals also go to the server's log, for tools such as fail2ban."""
    ip = client_ip(request)
    db.run("INSERT INTO access_log(ts,what,user_id,ip,agent,note) VALUES(?,?,?,?,?,?)", now_ms(), what, uid, ip,
           access.browser_name(request.headers.get("user-agent", "")), about)
    if what in ("wrong", "wrong_code", "blocked"):
        log.warning("Sign-in refused from %s (%s)", ip, what)


def tell_owner(uid: int, text: str):
    """A message on their own phone and screens, from the server itself."""
    with db.tx():
        mid = db.run("INSERT INTO messages(ts,from_user,from_name,to_user,text) VALUES(?,NULL,?,?,?)", now_ms(), settings.APP_NAME, uid, text).lastrowid
        db.run("INSERT INTO message_receipts(message_id,user_id) VALUES(?,?)", mid, uid)
    push_message(mid)


def tell_admins(text: str):
    for u in db.all("SELECT id FROM users WHERE admin=1"):
        tell_owner(u["id"], text)


def flag(key: str) -> bool:
    return db.one("SELECT 1 FROM kv WHERE key=?", key) is not None


def need_https(request: Request):
    if request.url.scheme != "https" and flag("https_only"):
        raise HTTPException(403, f"Passwords are only accepted over https here. Open {public_url() or 'the https address'} instead.")


def proxies() -> list[str]:
    """Proxies to believe: set in the management page, or else in .env."""
    r = db.one("SELECT value FROM kv WHERE key='trusted_proxies'")
    return json.loads(r["value"]) if r else access.split_proxies(settings.TRUSTED_PROXIES)


# ---------------------------------------------------------------- state

def places() -> list[Place]:
    return [Place(**p) for p in db.all("SELECT * FROM places ORDER BY name COLLATE NOCASE")]


def public_url() -> str:
    """The address phones use: set in the management page, or else in .env."""
    r = db.one("SELECT value FROM kv WHERE key='public_url'")
    return r["value"] if r else settings.PUBLIC_URL


# ---- who may see whom
# Family sees family. A friend sees, and is seen by, only the people an admin ticks; at first that is whoever invited them.
# Every route and live message goes through visible().

def default_sees(viewer: dict, target: dict) -> bool:
    """Family sees family. Everything to do with a friend is off until it is chosen, one person and one direction at a time."""
    return viewer["id"] == target["id"] or viewer["role"] == target["role"] == "family"


def visible(viewer: int | None) -> set[int]:
    everyone = {u["id"]: u for u in db.all("SELECT id,role FROM users")}
    if viewer is None:  # Home Assistant, connected by an admin
        return set(everyone)
    me = everyone.get(viewer)
    if not me:
        return set()
    rules = {r["target"]: r["allow"] for r in db.all("SELECT target,allow FROM sees WHERE viewer=?", viewer)}
    return {i for i, u in everyone.items() if rules.get(i, default_sees(me, u)) or i == viewer}


def need_visible(uid: int, who: Who):
    """Someone you may not see looks exactly like someone who doesn't exist."""
    if uid not in visible(who.user_id):
        raise HTTPException(404, "No such person")


def is_grown(uid: int | None) -> bool:
    """Family, and not a child. None is Home Assistant, which an admin connected."""
    r = db.one("SELECT role,child FROM users WHERE id=?", uid) if uid is not None else None
    return uid is None or bool(r and r["role"] == "family" and not r["child"])


def is_friend(uid: int | None) -> bool:
    r = db.one("SELECT role FROM users WHERE id=?", uid) if uid is not None else None
    return bool(r) and r["role"] == "friend"


def places_for(viewer: int | None) -> list[Place]:
    """Friends only learn the places marked for them, so nobody's school shows up by accident."""
    return [p for p in places() if p.friends] if is_friend(viewer) else places()


def load_fixes(uid: int, start: int, end: int, max_acc: float) -> list[Fix]:
    with db.lock:
        rows = db.c.execute(
            "SELECT ts,lat,lon,COALESCE(acc,0),speed FROM points WHERE user_id=? AND ts BETWEEN ? AND ? "
            "AND COALESCE(acc,0)<=? ORDER BY ts", (uid, start, end, max_acc)).fetchall()
    return [Fix(*r) for r in rows]


def person_state(uid: int, cfg: Config | None = None, viewer: int | None = None) -> dict | None:
    cfg = cfg or db.config()
    u = db.one("SELECT id,name,color,avatar,role,child,off_until FROM users WHERE id=?", uid)
    if not u:
        return None
    off = u.pop("off_until")
    if off >= today() and is_grown(viewer):
        u["off_until"] = off
    ph = db.one("SELECT * FROM phones WHERE user_id=?", uid) or {}
    cols = "SELECT ts,lat,lon,acc,alt,speed,bearing FROM points WHERE user_id=?"
    fix = db.one(cols + " ORDER BY ts DESC LIMIT 1", uid)
    if fix and (fix["acc"] or 0) > cfg.max_accuracy_m:
        # Prefer a recent precise fix over a vague new one, so the pin doesn't jump around.
        good = db.one(cols + " AND ts>? AND COALESCE(acc,0)<=? ORDER BY ts DESC LIMIT 1",
                      uid, fix["ts"] - 300_000, cfg.max_accuracy_m)
        fix = good or fix
    spot = None
    r = db.one("SELECT state FROM presence WHERE user_id=?", uid)
    if r and (s := json.loads(r["state"])).get("spot"):
        sp = s["spot"]
        name = db.one("SELECT name,friends FROM places WHERE id=?", sp["place_id"]) if sp["place_id"] else None
        if name and (name["friends"] or not is_friend(viewer)):
            spot = {"kind": "place", "place_id": sp["place_id"], "name": name["name"], "since": sp["start"]}
        elif sp["end"] - sp["start"] >= cfg.min_stay_s * 1000:
            spot = {"kind": "stop", "place_id": None, "name": None, "since": sp["start"]}
        else:
            spot = {"kind": "moving", "place_id": None, "name": None, "since": s.get("left_at") or sp["start"]}
    paired = db.one("SELECT 1 FROM tokens WHERE kind='device' AND user_id=?", uid) is not None
    return u | {"fix": fix, "spot": spot, "paired": paired, "battery": ph.get("battery"),
                "charging": bool(ph.get("charging")), "gps": ph.get("gps"), "last_seen": ph.get("last_seen"),
                "phone": ph.get("model"), "app_version": ph.get("app_version"), "trip": trip_state(uid, viewer), "face": face_key(u) if db.one("SELECT 1 FROM faces WHERE user_id=? AND key=?", uid, face_key(u)) else None}


def sos_state(row: dict, viewer: int | None = None) -> dict:
    u = db.one("SELECT name FROM users WHERE id=?", row["user_id"])
    rec = db.all("""SELECT r.user_id, u.name, r.delivered, r.responding FROM sos_receipts r
                    JOIN users u ON u.id=r.user_id WHERE sos_id=? ORDER BY u.name""", row["id"])
    seen = visible(viewer)
    for r in rec:
        if r["user_id"] not in seen:
            r["name"] = "Someone"
    return row | {"name": u["name"] if u else "?", "people": rec}


def active_sos(viewer: int | None = None) -> list[dict]:
    seen = visible(viewer)
    return [sos_state(r, viewer) for r in db.all("SELECT * FROM sos WHERE ended IS NULL ORDER BY started") if r["user_id"] in seen]


def map_sources() -> dict:
    return maps.sources(db.one("SELECT value FROM kv WHERE key='maps'"))


def public_config(cfg: Config) -> dict:
    src = map_sources()
    return cfg.model_dump() | {"tile_attribution": src["street_credit"], "photo_attribution": src["photo_credit"], "map_layers": list(maps.LAYERS), "app_name": settings.APP_NAME,
                               "public_url": public_url() or None,
                               "place_search": settings.GEOCODER_URL.lower() != "off", "suggest": "off" not in (settings.GEOCODER_URL.lower(), settings.SUGGEST_URL.lower())}


def full_state(viewer: int | None) -> dict:
    cfg, seen = db.config(), visible(viewer)
    return {"type": "state", "now": now_ms(), "version": VERSION, "config": public_config(cfg),
            "role": "friend" if is_friend(viewer) else "family",
            "may_admin": bool((db.one("SELECT admin FROM users WHERE id=?", viewer) or {}).get("admin")),
            "people": [person_state(i, cfg, viewer) for i in sorted(seen)],
            "places": [vars(p) for p in places_for(viewer)], "sos": active_sos(viewer), "unread": unread(viewer), "grown": is_grown(viewer)}


OLD_PACKAGE = "app.pring"  # the app's name on phones before 1.6. To Android the new name is another app, so it can't update into it.


def offer(uid: int) -> dict | None:
    """The build this person's phone can update to by itself."""
    app, ph = apk_info(), db.one("SELECT package FROM phones WHERE user_id=?", uid)
    return app if app and app["package"] == ((ph and ph["package"]) or OLD_PACKAGE) else None


def apk_info() -> dict | None:
    """What the app builder wrote next to the APK. Phones compare it with the version they run."""
    try:
        d = json.loads(settings.APK_PATH.with_suffix(".json").read_text())
        # Mid-build the two files can disagree for a moment; offer nothing until they match.
        return {k: d[k] for k in ("code", "name", "sha256", "size")} | {"package": d.get("package", OLD_PACKAGE), "native": d.get("native", "")} if settings.APK_PATH.stat().st_size == d["size"] else None
    except (OSError, ValueError, KeyError):
        return None


def app_code(version: str | None) -> int:
    """Phones report "1.5.0 (29909000)"; the number decides which is newer."""
    m = re.search(r"\((\d+)\)", version or "")
    return int(m[1]) if m else 0


def device(uid: int) -> dict | None:
    """One person's phone, for the management page."""
    ph = db.one("SELECT * FROM phones WHERE user_id=?", uid)
    if not ph or not db.one("SELECT 1 FROM tokens WHERE kind='device' AND user_id=?", uid):
        return None
    app, code = apk_info(), app_code(ph["app_version"])
    behind = bool(app and code < app["code"])
    moved = bool(app and app["package"] != (ph["package"] or OLD_PACKAGE))
    return {"model": ph["model"], "version": (ph["app_version"] or "").split(" (")[0], "code": code, "last_seen": ph["last_seen"],
            "battery": ph["battery"], "charging": bool(ph["charging"]), "latest": app and app["name"], "latest_code": app and app["code"],
            "behind": behind, "moved": moved, "asked": ph["up_ask"] if behind else None, "reports": ph["up_state"] is not None,
            "state": ph["up_state"], "note": ph["up_note"], "state_at": ph["up_at"], "power": ph["power"],
            "use": power.usage(db.all("SELECT ts,level,charging,version FROM battery_log WHERE user_id=? ORDER BY ts", uid))}


def notice_text(e: dict, viewer: int | None) -> dict:
    """An event in the shape screens and phones show it."""
    place = db.one("SELECT name,friends FROM places WHERE id=?", e["place_id"]) if e["place_id"] else None
    if place and is_friend(viewer) and not place["friends"]:
        place = None
    u = db.one("SELECT name FROM users WHERE id=?", e["user_id"])
    return {"id": e["id"], "ts": e["ts"], "user_id": e["user_id"], "name": u["name"] if u else "?", "kind": e["kind"],
            "place": place and place["name"], "value": e["value"], "note": None if is_friend(viewer) and e["kind"] in ("trip", "trip_end") else e["note"]}


PLACE_EVENTS = ("arrive", "leave")
PREF_FOR = {"low_battery": "battery", "quiet": "quiet", "location_off": "quiet", "missing": "routines", "there": "routines",
            "checkin": "checkins", "trip": "trips", "trip_end": "trips", "speed": "speed"}
PREFS = ("places", *dict.fromkeys(PREF_FOR.values()))
GROWN_UPS = ("missing", "there", "speed")  # not shown to children or friends


def hears(viewer: dict, target: int, topic: str) -> bool:
    """Trips, check-ins, batteries and so on: allowed by an admin, and not turned off by the person themselves."""
    t = told(target, viewer["id"], topic)
    return t != 0 and bool(json.loads(viewer["prefs"]).get(topic, viewer["role"] == "family" if t is None else True))


TOPICS = ("trips", "checkins", "battery", "quiet", "routines", "speed")
GROWN_TOPICS = ("routines", "speed")


@app.get("/api/people/{uid}/told")
def who_is_told(uid: int, who: Who = Depends(manager)):
    """Everything others can hear about this person, and who hears it right now."""
    need_person(uid)
    others = [u for u in db.all("SELECT id,name,role,child,prefs FROM users WHERE id<>? ORDER BY id", uid) if uid in visible(u["id"])]
    family = not is_friend(uid)
    rows = db.all("SELECT DISTINCT place_id FROM told WHERE target=? AND place_id>0", uid)
    own, out = {r["place_id"] for r in rows}, []
    off = lambda topic: [u["id"] for u in others if json.loads(u["prefs"]).get(topic) is False]
    plain = lambda u: {"id": u["id"], "role": u["role"], "prefs": "{}"}  # the choice itself; "muted" says who switched the whole kind off

    def arrivals(pid):
        a = {u["id"]: place_alerts(plain(u), uid, pid) for u in others}
        return {k: [i for i, x in a.items() if x[k]] for k in PLACE_EVENTS}
    for p in sorted(places(), key=lambda p: p.category != "home"):
        if not p.alerts:
            continue
        see = [u["id"] for u in others if u["role"] == "family" or p.friends]
        a = arrivals(p.id)
        out.append({"topic": "place", "place_id": p.id, "name": p.name, "icon": p.icon, "category": p.category, "always": p.category == "home" and family,
                    "own": p.id in own, "can": see, "muted": [] if p.category == "home" and family else off("places")} | {k: [i for i in v if i in see] for k, v in a.items()})
    usual = {u["id"]: u["role"] == "family" and family for u in others}
    everywhere = {k: [u["id"] for u in others if (usual[u["id"]] if (t := told(uid, u["id"], k)) is None else t)] for k in PLACE_EVENTS}
    out.insert(1 if out and out[0]["always"] else 0, {"topic": "place", "place_id": 0, "name": None, "always": False, "own": True, "can": [u["id"] for u in others], "muted": off("places")} | everywhere)
    for t in TOPICS:
        if t in GROWN_TOPICS and not family:
            continue
        can = [u for u in others if t not in GROWN_TOPICS or (u["role"] == "family" and not u["child"])]
        out.append({"topic": t, "place_id": 0, "always": False, "own": True, "can": [u["id"] for u in can], "muted": off(t), "who": [u["id"] for u in can if hears(plain(u), uid, t)]})
    return {"id": uid, "people": [{"id": u["id"], "name": u["name"]} for u in others], "topics": out,
            "markers": [p.name for p in places() if not p.alerts]}


class Told(BaseModel):
    topic: str = Field(pattern="^(place|" + "|".join(TOPICS) + ")$")
    place_id: int = Field(0, ge=0)
    arrive: list[int] | None = Field(None, max_length=500)
    leave: list[int] | None = Field(None, max_length=500)
    who: list[int] | None = Field(None, max_length=500)
    same: bool = False  # this place follows "every other place" again


@app.put("/api/people/{uid}/told")
def set_told(uid: int, b: Told, who: Who = Depends(manager)):
    """Exactly these people hear about it from now on."""
    now = {(t["topic"], t["place_id"]): t for t in who_is_told(uid, who)["topics"]}.get((b.topic, b.place_id))
    if not now:
        raise HTTPException(404, "There are no alerts for that")
    if now["always"]:
        raise HTTPException(409, "Coming home and leaving home is always told within the family")
    with db.tx():
        if b.same:
            db.run("DELETE FROM told WHERE target=? AND place_id=? AND place_id>0", uid, b.place_id)
            db.run("DELETE FROM watches WHERE target=? AND place_id=?", uid, b.place_id)
            return {"ok": True}
        for topic, chosen in ((("arrive", b.arrive), ("leave", b.leave)) if b.topic == "place" else ((b.topic, b.who),)):
            if chosen is None:
                continue
            for v in now["can"]:
                on = int(v in chosen)
                db.run("INSERT OR REPLACE INTO told VALUES(?,?,?,?,?)", uid, v, topic, b.place_id, on)
                if on and b.place_id and v not in now[topic]:  # they had said no to this one themselves: what an admin turns on here is on
                    db.run(f"UPDATE watches SET {topic}=1 WHERE viewer=? AND target=? AND place_id=?", v, uid, b.place_id)
    return {"ok": True}


def is_home(place_id: int | None) -> bool:
    return db.one("SELECT 1 FROM places WHERE id=? AND category='home'", place_id) is not None


def place_alerts(viewer: dict, target: int, place_id: int) -> dict:
    """Whether this person hears when that one comes and goes here. Within the family, yes, until they turn it off."""
    if is_home(place_id) and viewer["role"] == "family" and not is_friend(target):
        return {"arrive": 1, "leave": 1}  # coming home and leaving home is always told within the family
    if not db.one("SELECT 1 FROM places WHERE id=? AND alerts=1", place_id):
        return {"arrive": 0, "leave": 0}  # just a marker
    if not json.loads(viewer["prefs"]).get("places", True):
        return {"arrive": 0, "leave": 0}
    usual = int(viewer["role"] == "family" and not is_friend(target))
    own = db.one("SELECT arrive,leave FROM watches WHERE viewer=? AND target=? AND place_id=?", viewer["id"], target, place_id)
    out = {}
    for k in PLACE_EVENTS:
        t = told(target, viewer["id"], k, place_id)
        out[k] = 0 if t == 0 else own[k] if own else usual if t is None else 1
    return out


def told(target: int, viewer: int, topic: str, place_id: int = 0) -> int | None:
    """An admin's choice: this place's own, or else the one for everywhere. None: they never made one."""
    r = db.one("SELECT allow FROM told WHERE target=? AND viewer=? AND topic=? AND place_id IN (0,?) ORDER BY place_id DESC LIMIT 1", target, viewer, topic, place_id)
    return r and r["allow"]


def happened(uid: int, kind: str, ts: int, place_id: int | None = None, value: str | None = None, note: str | None = None):
    """Records something, shows it on open screens, and tells the phones of whoever asked to know."""
    eid = db.run("INSERT INTO events(ts,user_id,kind,place_id,value,note) VALUES(?,?,?,?,?,?)", ts, uid, kind, place_id, value, note).lastrowid
    e = db.one("SELECT * FROM events WHERE id=?", eid)
    for v in hub.viewers():
        if uid in visible(v) and (shown := may_know(e, v)):
            hub.show(v, {"type": "event", "event": shown})
    if now_ms() - ts > 2 * 3_600_000:
        return  # caught up after hours offline: it belongs in the list, not on a lock screen
    for u in db.all("SELECT id,role,prefs FROM users WHERE id<>?", uid):
        if kind in PLACE_EVENTS:
            wants = bool(place_alerts(u, uid, place_id)[kind])
        else:
            wants = kind in PREF_FOR and hears(u, uid, PREF_FOR[kind])
            if wants and kind in ("trip_end", "there") and place_id and place_alerts(u, uid, place_id)["arrive"]:
                wants = False  # the arrival alert already says so
        if wants and uid in visible(u["id"]) and (shown := may_know(e, u["id"])):
            if kind in RIDE_EVENTS and told_already(e, u["id"]):
                continue
            hold = HOLD_MS.get(kind)
            db.run("INSERT INTO notices(event_id,to_user,due) VALUES(?,?,?)", eid, u["id"], now_ms() + hold if hold else None)
            if not hold:
                hub.send({"type": "notice", "notice": shown}, user_id=u["id"], kind="device")
    if kind in HOLD_MS:
        settle()


# ---------------------------------------------------------------- travelling together: one alert for the whole car

HOLD_MS = {"arrive": 120_000, "leave": 90_000}  # at most this long, and only while someone who seems to be along isn't in yet
RIDE_EVENTS = ("speed", "trip", "trip_end")
ALONG_M = 250
SAME_MOMENT_MS = 180_000
settling = threading.Lock()


def last_fix(uid: int) -> dict | None:
    return db.one("SELECT ts,lat,lon,COALESCE(speed,0) AS speed FROM points WHERE user_id=? ORDER BY ts DESC LIMIT 1", uid)


def side_by_side(a: int, b: int) -> bool:
    """Their phones are in the same spot, allowing for the road covered between one phone reporting and the other."""
    x, y = last_fix(a), last_fix(b)
    if not x or not y or now_ms() - min(x["ts"], y["ts"]) > SAME_MOMENT_MS:
        return False
    return distance_m(x["lat"], x["lon"], y["lat"], y["lon"]) <= ALONG_M + max(x["speed"], y["speed"]) * min(120, abs(x["ts"] - y["ts"]) / 1000)


def riding_with(a: int, b: int) -> bool:
    return side_by_side(a, b) and min(last_fix(a)["speed"], last_fix(b)["speed"]) > 2


def told_already(e: dict, viewer: int) -> bool:
    """The viewer sits in the same car, or just heard the same about someone else in it."""
    if riding_with(e["user_id"], viewer):
        return True
    return any(side_by_side(e["user_id"], x["user_id"]) for x in db.all(
        """SELECT DISTINCT e.user_id FROM events e JOIN notices n ON n.event_id=e.id WHERE n.to_user=? AND e.kind=? AND e.user_id<>? AND e.ts>?
           AND e.place_id IS ? AND (e.kind='speed' OR e.note IS ?)""", viewer, e["kind"], e["user_id"], e["ts"] - 600_000, e["place_id"], e["note"]))


def may_follow(e: dict, uid: int, place: dict, since: int) -> bool:
    """Could this person be about to do the same, having come along? since: when the first one was noticed."""
    r, f = db.one("SELECT state FROM presence WHERE user_id=?", uid), last_fix(uid)
    ph = db.one("SELECT last_seen FROM phones WHERE user_id=?", uid)
    if not r or not f or not ph or now_ms() - ph["last_seen"] > 900_000:
        return False
    st, away = json.loads(r["state"]), distance_m(f["lat"], f["lon"], place["lat"], place["lon"]) - place["radius"]
    if e["kind"] == "leave":  # still counted as there: wait for one newer report, and see whether it is outside
        return st.get("at") == e["place_id"] and (f["ts"] < since or away > 0)
    spot = st.get("spot")
    return st.get("at") != e["place_id"] and away <= ALONG_M and (not spot or bool(st.get("outside")) or spot["start"] >= e["ts"] - SAME_MOMENT_MS)


def settle():
    """Sends the arrivals and departures that were held back, as one alert per place instead of one per person."""
    with settling:
        groups: dict[tuple, list[dict]] = {}
        for n in db.all("SELECT e.*, n.to_user, n.due FROM notices n JOIN events e ON e.id=n.event_id WHERE n.due IS NOT NULL AND n.delivered IS NULL ORDER BY e.ts, e.id"):
            groups.setdefault((n["to_user"], n["kind"], n["place_id"]), []).append(n)
        for (viewer, kind, pid), g in groups.items():
            now, place = now_ms(), db.one("SELECT * FROM places WHERE id=?", pid)
            me = db.one("SELECT id,role,prefs FROM users WHERE id=?", viewer)
            first, inside = min(n["due"] for n in g), {n["user_id"] for n in g}
            if place and now < first:
                others = {u for u in visible(viewer) - inside if u == viewer or place_alerts(me, u, pid)[kind]}
                if any(may_follow(g[0], u, place, first - HOLD_MS[kind]) for u in others):
                    continue
            mine = [x["ts"] for x in db.all("SELECT ts FROM events WHERE user_id=? AND kind=? AND place_id IS ? AND ts>?", viewer, kind, pid, now - 2 * 3_600_000)]
            news = {n["user_id"]: n for n in g if not ((any(abs(n["ts"] - t) <= SAME_MOMENT_MS for t in mine) if kind == "arrive"
                                                       else mine and side_by_side(viewer, n["user_id"])))}  # the viewer was along
            if news and (first := earlier_alert(viewer, kind, pid, list(news.values()))):
                add_to_alert(first, list(news), [n["id"] for n in g], viewer)
                continue
            lead = next((n["id"] for n in news.values()), None)
            with db.tx():
                for n in g:
                    if n["id"] == lead:
                        db.run("UPDATE notices SET due=NULL, others=? WHERE event_id=? AND to_user=?", json.dumps(list(news)[1:]), lead, viewer)
                    else:
                        db.run("DELETE FROM notices WHERE event_id=? AND to_user=?", n["id"], viewer)
            if lead and (shown := waiting_notice(news[next(iter(news))] | {"others": json.dumps(list(news)[1:])}, viewer)):
                hub.send({"type": "notice", "notice": shown}, user_id=viewer, kind="device")


def earlier_alert(viewer: int, kind: str, pid: int, late: list[dict]) -> dict | None:
    """The alert about the rest of the car, when this phone had no signal on the way and only now says that it was there too."""
    v = re.match(r"(\d+)\.(\d+)\.(\d+)", (db.one("SELECT app_version FROM phones WHERE user_id=?", viewer) or {}).get("app_version") or "")
    if not v or tuple(map(int, v.groups())) < (1, 9, 1):
        return None  # older apps can't change an alert that is already on the screen
    return next((e for e in db.all("""SELECT e.*, n.others FROM notices n JOIN events e ON e.id=n.event_id WHERE n.to_user=? AND n.due IS NULL AND e.kind=? AND e.place_id=?
                                      AND e.ts>? ORDER BY e.ts DESC""", viewer, kind, pid, now_ms() - 2 * 3_600_000)
                 if any(abs(e["ts"] - n["ts"]) <= SAME_MOMENT_MS for n in late)), None)


def add_to_alert(e: dict, uids: list[int], events: list[int], viewer: int):
    """Changes "Alex and Casey arrived" into "Alex, Casey and Riley arrived", without another sound."""
    others = json.dumps(list(dict.fromkeys(json.loads(e["others"]) + [u for u in uids if u != e["user_id"]])))
    with db.tx():
        for i in events:
            db.run("DELETE FROM notices WHERE event_id=? AND to_user=?", i, viewer)
        db.run("UPDATE notices SET others=?, quiet=1, delivered=NULL WHERE event_id=? AND to_user=?", others, e["id"], viewer)
    if shown := waiting_notice(e | {"others": others, "quiet": 1}, viewer):
        hub.send({"type": "notice", "notice": shown}, user_id=viewer, kind="device")


def was_along(uid: int, news: list):
    """This phone caught up after a while without signal: whatever is still waiting for it about people it was with isn't news."""
    for kind, pid, ts in news:
        for n in db.all("""SELECT e.id, e.user_id, e.ts FROM notices n JOIN events e ON e.id=n.event_id
                           WHERE n.to_user=? AND n.delivered IS NULL AND e.kind=? AND e.place_id=?""", uid, kind, pid):
            if abs(n["ts"] - ts) <= SAME_MOMENT_MS and (kind == "arrive" or side_by_side(uid, n["user_id"])):
                db.run("DELETE FROM notices WHERE event_id=? AND to_user=?", n["id"], uid)


def names(uids: list[int]) -> str:
    n = [u["name"] for i in uids if (u := db.one("SELECT name FROM users WHERE id=?", i))]
    return " and ".join(filter(None, (", ".join(n[:-1]), n[-1]))) if n else "?"


def waiting_notice(e: dict, viewer: int) -> dict | None:
    """As may_know(), with everyone who came along in the name: "Alex, Casey and Riley"."""
    shown = may_know(e, viewer)
    if shown and (also := json.loads(e["others"])):
        shown["name"] = names([e["user_id"], *also])
    if shown and e.get("quiet"):
        shown["quiet"] = True
    return shown


async def keep_settling():
    while True:
        await asyncio.sleep(5)
        try:
            await asyncio.to_thread(settle)
        except Exception:
            log.exception("Held alerts could not be sent; trying again")


def may_know(e: dict, viewer: int | None) -> dict | None:
    shown = notice_text(e, viewer)
    if e["kind"] in GROWN_UPS and not (is_grown(viewer) or (e["kind"] == "speed" and e["user_id"] == viewer)):
        return None
    return None if e["kind"] in PLACE_EVENTS and not shown["place"] else shown


def help_contacts(uid: int) -> list[dict]:
    """Numbers this person's phone texts if a call for help can't get through any other way."""
    return [{"name": u["name"], "number": u["number"]} for u in db.all("SELECT id,name,number FROM users WHERE number<>'' AND id<>? ORDER BY id", uid)
            if uid in visible(u["id"])]


def phone_sync(uid: int) -> dict:
    """Everything a phone must know. Sent on every upload too, so a dropped socket loses nothing."""
    waiting = db.all("""SELECT e.*, n.others, n.quiet FROM notices n JOIN events e ON e.id=n.event_id WHERE n.to_user=? AND n.delivered IS NULL AND n.due IS NULL
                        AND e.ts>? ORDER BY e.ts LIMIT 20""", uid, now_ms() - 2 * 3_600_000)
    cfg, app = public_config(db.config()), offer(uid)
    ph = db.one("SELECT up_ask,app_version FROM phones WHERE user_id=?", uid)
    if app and ph and ph["up_ask"] and app_code(ph["app_version"]) < app["code"]:
        app["force"], cfg["auto_update"] = ph["up_ask"], True
    if is_friend(uid):
        cfg["driving_reports"] = False  # their phone doesn't even collect them
    return {"config": cfg, "sos": active_sos(uid), "app": app,
            "notices": [n for e in waiting if (n := waiting_notice(e, uid))], "contacts": help_contacts(uid), "suggestions": open_suggestions(uid, undelivered=True),
            "messages": db.all("""SELECT m.id,m.ts,m.from_user,m.from_name,m.to_user,m.text FROM message_receipts r JOIN messages m ON m.id=r.message_id
                                  WHERE r.user_id=? AND r.delivered IS NULL AND m.ts>? ORDER BY m.id LIMIT 20""", uid, now_ms() - DAY),
            "pings": db.all("SELECT id,from_name,created,loud,message FROM pings WHERE to_user=? AND delivered IS NULL AND created>?",
                            uid, now_ms() - PING_TTL_MS)}


def phone_messages(uid: int) -> list[dict]:
    """What a phone's command socket gets. Apps before 1.5.1 don't know "force", but they try an update again at once when
    the offer goes away and comes back. Done once per request, or every reconnect would start another download."""
    msg = phone_sync(uid) | {"type": "sync", "live": 1}  # live: reports may come over this connection
    ph = db.one("SELECT up_ask,up_told,up_state FROM phones WHERE user_id=?", uid)
    if msg["app"] and msg["app"].get("force") and ph["up_state"] is None and ph["up_told"] != ph["up_ask"]:
        db.run("UPDATE phones SET up_told=up_ask WHERE user_id=?", uid)
        return [msg | {"app": None}, msg]
    return [msg]


def push_person(uid: int):
    cfg = db.config()
    for v in hub.viewers():
        if uid in visible(v) and (p := person_state(uid, cfg, v)):
            hub.show(v, {"type": "person", "person": p})


def push_state():
    for v in hub.viewers():
        hub.show(v, full_state(v))


def rebuild_presence():
    """Places or stay settings changed: work out again where everyone is."""
    cfg, pl, now = db.config(), places(), now_ms()
    for u in db.all("SELECT id FROM users"):
        fixes = load_fixes(u["id"], now - 7 * DAY, now + DAY, cfg.max_accuracy_m)
        if not fixes:
            continue
        with db.tx():
            r = db.one("SELECT state FROM presence WHERE user_id=?", u["id"])
            old = json.loads(r["state"])["spot"] if r else None
            t, left = StayTracker(pl, cfg.stay_radius_m), None
            for f in fixes:
                left = left_at(t.feed(f), cfg, left)
            s = t.spot
            if old and s.place_id and s.place_id == old["place_id"] and s.start == fixes[0].ts:
                s.start = min(s.start, old["start"])  # arrived before the window we looked at
            known = {}
            here = t.spot.place_id if t.spot and t.spot.end - t.spot.start >= 60_000 else None
            known["at"], known["at_end"] = here, t.spot.end  # a place drawn around someone is not an arrival
            save_presence(u["id"], t, left, fixes[-1].ts, known)


def left_at(closed, cfg: Config, prev):
    for s in closed:
        if s.place_id is not None or s.end - s.start >= cfg.min_stay_s * 1000:
            prev = s.end
    return prev


def save_presence(uid, tracker: StayTracker, left, last_ts, known: dict):
    db.run("INSERT OR REPLACE INTO presence VALUES(?,?)", uid,
           json.dumps(tracker.dump() | {"left_at": left, "last_ts": last_ts} | {k: known[k] for k in ("at", "at_end", "fast") if k in known}))


# ---------------------------------------------------------------- setup, login, pairing

Name = Field(min_length=1, max_length=40)
Username = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9._@-]+$")
Avatar = Field(None, pattern=r"^[a-z]{2,12}(-[0-9a-z-]{1,40})?$")
Password = Field(min_length=10, max_length=200)


class Setup(BaseModel):
    code: str = Field(max_length=40)
    name: str = Name
    username: str = Username
    password: str = Password


class Login(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)
    code: str = Field("", max_length=40)  # two-step: from the authenticator app, or a recovery code


@app.get("/healthz")
def healthz():
    db.one("SELECT 1")
    return {"ok": True}


def server_id() -> str:
    """Lets us tell this server from another one answering at the same name."""
    db.run("INSERT OR IGNORE INTO kv VALUES('server_id',?)", secrets.token_hex(8))
    return db.one("SELECT value FROM kv WHERE key='server_id'")["value"]


@app.get("/api/info")
def info():
    return {"app": "pring", "name": settings.APP_NAME,  # strangers can read this, so no version
            "needs_setup": not db.one("SELECT 1 FROM users"), "server_id": server_id(), "apk": settings.APK_PATH.is_file()}


@app.post("/api/setup")
def setup(b: Setup, request: Request, response: Response):
    throttle("setup:" + access.neighborhood(client_ip(request)))
    access.judge_password(b.password, b.username)
    pw = hash_password(b.password)
    with db.tx():
        r = db.one("SELECT value FROM kv WHERE key='setup_code'")
        if not r or db.one("SELECT 1 FROM users"):
            raise HTTPException(409, "Setup is already done")
        if not secrets.compare_digest(r["value"], tidy_code(b.code)):
            raise HTTPException(403, "That setup code is wrong. Find it in the server's log.")
        uid = db.run("INSERT INTO users(name,username,pw_hash,admin,color,avatar,created) VALUES(?,?,?,1,?,?,?)",
                     b.name.strip(), b.username, pw, COLORS[0], AVATARS[0], now_ms()).lastrowid
        db.run("DELETE FROM kv WHERE key='setup_code'")
    remember_browser(request, response, uid)
    start_session(request, response, uid)
    return {"ok": True}


@app.post("/api/login")
def login(b: Login, request: Request, response: Response):
    need_https(request)
    u = db.one("SELECT * FROM users WHERE username=?", b.username)
    uid, ip = u and u["id"], access.neighborhood(client_ip(request))
    known = known_browser(request, uid)
    rules = [(f"known:{known}", 10, 300)] if known else [
        (f"ip:{ip}", 10, 300), (f"ip:{ip}", 40, 86_400), (f"user:{b.username.lower()}", 10, 300), (f"user:{b.username.lower()}", 50, 86_400)]
    try:
        attempts.take(*rules)
    except HTTPException:
        with suppress(HTTPException):  # one line an hour is enough, and one message a day
            throttle(f"log:{ip}:{uid}", 1, 3600)
            note(request, "blocked", uid)
            if uid:
                throttle(f"warned:{uid}", 1, 86_400)
                tell_owner(uid, f"Someone keeps entering wrong passwords for your account, most recently from {client_ip(request)}. "
                                "They are being kept out. Browsers you've used before still work.")
        raise
    if not check_password(b.password, u["pw_hash"] if u else None):
        note(request, "wrong", uid)
        raise HTTPException(401, "Wrong username or password")
    if u["totp"]:
        if not b.code.strip():
            attempts.give_back(*rules)
            return {"ok": False, "need_code": True}
        if not use_code(u, b.code):
            note(request, "wrong_code", uid)
            raise HTTPException(401, "That code isn't right, or was used already. Wait for the next one.")
    attempts.give_back(*rules)
    note(request, "signed_in", uid)
    remember_browser(request, response, uid)
    start_session(request, response, uid)
    if not known:
        tell_owner(uid, f"Your account was just used in a new browser: {access.browser_name(request.headers.get('user-agent', ''))}, from {client_ip(request)}. "
                        "If that wasn't you, change your password under Settings, My sign-in. That signs it out.")
    return {"ok": True}


def use_code(u: dict, code: str) -> bool:
    """Accepts a code from the authenticator app, or uses up a recovery code."""
    with db.tx():
        u = db.one("SELECT id,totp,totp_step,recovery FROM users WHERE id=?", u["id"])
        if step := access.matching_step(u["totp"], code, u["totp_step"]):
            db.run("UPDATE users SET totp_step=? WHERE id=?", step, u["id"])
            return True
        left, h = json.loads(u["recovery"]), digest(access.tidy_recovery(code))
        if h in left:
            left.remove(h)
            db.run("UPDATE users SET recovery=? WHERE id=?", json.dumps(left), u["id"])
            return True
    return False


@app.post("/api/logout")
def logout(response: Response, who: Who = Depends(signed_in)):
    revoke(who.token)
    response.delete_cookie("pring", path="/")
    return {"ok": True}


def revoke(token_hash: str):
    db.run("DELETE FROM tokens WHERE hash=?", token_hash)
    hub.send(None, token=token_hash)


@app.get("/api/me")
def me(request: Request, response: Response, who: Who = Depends(signed_in)):
    u = db.one("SELECT username FROM users WHERE id=?", who.user_id) if who.user_id else None
    token, cookie = credentials(request)
    if cookie and who.kind == "web":
        remember_browser(request, response, who.user_id)
        if request.url.scheme == "https":  # signed in before the proxy was trusted: from now on only sent encrypted
            left = db.one("SELECT expires FROM tokens WHERE hash=?", who.token)["expires"] - now_ms()
            set_cookie(request, response, "pring", token, left)
    return {"id": who.user_id, "name": who.name, "kind": who.kind, "admin": who.admin,
            "username": u and u["username"]}


class PasswordChange(BaseModel):
    current: str = Field(max_length=200)
    new: str = Password


@app.post("/api/me/password")
def change_password(b: PasswordChange, request: Request, who: Who = Depends(person)):
    throttle(f"pw:{who.user_id}")
    if who.kind != "web":
        raise HTTPException(403, "Sign in with your password first")
    u = db.one("SELECT pw_hash FROM users WHERE id=?", who.user_id)
    if not check_password(b.current, u["pw_hash"]):
        raise HTTPException(403, "Your current password is wrong")
    access.judge_password(b.new, need_person(who.user_id)["username"])
    db.run("UPDATE users SET pw_hash=? WHERE id=?", hash_password(b.new), who.user_id)
    end_sessions(who.user_id, who.token)
    note(request, "password", who.user_id)
    return {"ok": True}


def end_sessions(uid: int, but: str = ""):
    """Signs this person out of every browser except one. Those browsers also stop being familiar."""
    for t in db.all("SELECT hash FROM tokens WHERE user_id=? AND kind='web' AND hash<>?", uid, but):
        revoke(t["hash"])
    db.run("DELETE FROM browsers WHERE user_id=?", uid)


def sessions(uid: int | None, mine: str) -> list[dict]:
    """Browsers that are signed in: one person's, or everyone's."""
    return [t | {"current": t["id"] == mine} for t in db.all(
        """SELECT t.hash AS id, t.user_id, u.name, t.label, t.ip, t.created, t.last_used FROM tokens t JOIN users u ON u.id=t.user_id
           WHERE t.kind='web' AND (? IS NULL OR t.user_id=?) AND t.expires>? AND t.last_used>? ORDER BY t.last_used DESC""",
        uid, uid, now_ms(), now_ms() - IDLE_MS)]


@app.get("/api/me/access")
def my_access(who: Who = Depends(person)):
    if who.kind != "web":
        raise HTTPException(403, "Sign in with your password first")
    u = db.one("SELECT totp IS NOT NULL AS two_step, recovery FROM users WHERE id=?", who.user_id)
    return {"two_step": bool(u["two_step"]), "recovery_left": len(json.loads(u["recovery"])), "sessions": sessions(who.user_id, who.token)}


@app.delete("/api/sessions/{sid}")
def end_session(sid: str, who: Who = Depends(person)):
    """Signs one browser out: your own, or anyone's if you're an admin."""
    t = db.one("SELECT user_id FROM tokens WHERE hash=? AND kind='web'", sid)
    if who.kind != "web" or not t or not (who.admin or t["user_id"] == who.user_id):
        raise HTTPException(404, "That browser is already signed out")
    revoke(sid)
    return {"ok": True}


class Password1(BaseModel):
    password: str = Field(max_length=200)


class Code(BaseModel):
    code: str = Field(max_length=40)


def confirm_password(who: Who, password: str) -> dict:
    throttle(f"pw:{who.user_id}")
    if who.kind != "web":
        raise HTTPException(403, "Sign in with your password first")
    u = db.one("SELECT * FROM users WHERE id=?", who.user_id)
    if not check_password(password, u["pw_hash"]):
        raise HTTPException(403, "That password is wrong")
    return u


@app.post("/api/me/two-step")
def two_step_start(b: Password1, who: Who = Depends(person)):
    u = confirm_password(who, b.password)
    if u["totp"]:
        raise HTTPException(409, "Two-step sign-in is already on")
    secret = access.new_secret()
    db.run("UPDATE users SET totp_new=? WHERE id=?", secret, who.user_id)
    link = f"otpauth://totp/{quote(settings.APP_NAME)}:{quote(u['username'])}?" + urlencode({"secret": secret, "issuer": settings.APP_NAME}, quote_via=quote)
    return {"secret": " ".join(secret[i:i + 4] for i in range(0, len(secret), 4)), "link": link,
            "qr": segno.make(link, error="m").svg_data_uri(scale=5, border=2, dark="#24305E")}


@app.post("/api/me/two-step/confirm")
def two_step_confirm(b: Code, request: Request, who: Who = Depends(person)):
    """Turns it on once a first code proves the authenticator app is set up. The recovery codes are shown this one time."""
    throttle(f"pw:{who.user_id}")
    u = db.one("SELECT totp,totp_new FROM users WHERE id=?", who.user_id)
    if who.kind != "web" or u["totp"] or not u["totp_new"]:
        raise HTTPException(409, "Start again from Settings, My sign-in")
    if not (step := access.matching_step(u["totp_new"], b.code)):
        raise HTTPException(400, "That code isn't right. Check that the phone's clock is set automatically, and enter the newest one.")
    codes = access.recovery_codes()
    db.run("UPDATE users SET totp=totp_new, totp_new=NULL, totp_step=?, recovery=? WHERE id=?", step, json.dumps([digest(c) for c in codes]), who.user_id)
    end_sessions(who.user_id, who.token)
    note(request, "two_step_on", who.user_id)
    return {"codes": codes}


@app.post("/api/me/two-step/off")
def two_step_off(b: Password1, request: Request, who: Who = Depends(person)):
    confirm_password(who, b.password)
    db.run("UPDATE users SET totp=NULL, totp_new=NULL, recovery='[]' WHERE id=?", who.user_id)
    note(request, "two_step_off", who.user_id)
    return {"ok": True}


@app.delete("/api/people/{uid}/two-step")
def two_step_reset(uid: int, request: Request, who: Who = Depends(admin)):
    """For someone who lost their authenticator and their recovery codes."""
    if uid == who.user_id:
        raise HTTPException(400, "Turn your own off under Settings, My sign-in")
    name = need_person(uid)["name"]
    db.run("UPDATE users SET totp=NULL, totp_new=NULL, recovery='[]' WHERE id=?", uid)
    note(request, "two_step_off", who.user_id, name)
    return {"ok": True}


class Look(BaseModel):
    avatar: str = Field(pattern=r"^[a-z]{2,12}(-[0-9a-z-]{1,40})?$")
    color: str = Field(pattern="^#[0-9A-Fa-f]{6}$")


@app.put("/api/me/look")
def change_look(b: Look, who: Who = Depends(person)):
    """Everyone may pick their own icon and color, from the phone or a browser."""
    check_avatar(who.user_id, b.avatar)
    db.run("UPDATE users SET avatar=?, color=? WHERE id=?", b.avatar, b.color, who.user_id)
    push_person(who.user_id)
    return {"ok": True}


def check_avatar(uid: int, avatar: str | None):
    """"photo-..." must name the photo this person really has."""
    if avatar and avatar.startswith("photo") and not db.one(
            "SELECT 1 FROM photos WHERE user_id=? AND 'photo-'||version=?", uid, avatar):
        raise HTTPException(400, "Upload the photo first")


class Photo(BaseModel):
    jpeg: str = Field(max_length=700_000)  # base64


@app.put("/api/people/{uid}/photo")
def set_photo(uid: int, b: Photo, who: Who = Depends(person)):
    """The browser or phone crops and shrinks the picture first, which also drops hidden data such as where it was taken."""
    if not (who.admin or who.user_id == uid):
        raise HTTPException(403, "You can only change your own photo")
    need_person(uid)
    try:
        raw = base64.b64decode(b.jpeg, validate=True)
    except binascii.Error:
        raise HTTPException(400, "That photo could not be read")
    if not (raw.startswith(b"\xff\xd8\xff") and raw.rstrip(b"\0").endswith(b"\xff\xd9")):
        raise HTTPException(400, "The photo must be a JPEG")
    version = hashlib.sha256(raw).hexdigest()[:12]
    with db.tx():
        db.run("INSERT OR REPLACE INTO photos VALUES(?,?,?)", uid, version, raw)
        db.run("UPDATE users SET avatar=? WHERE id=?", "photo-" + version, uid)
    push_person(uid)
    return {"avatar": "photo-" + version}


@app.get("/api/people/{uid}/photo/{version}")
def get_photo(uid: int, version: str, who: Who = Depends(signed_in)):
    need_visible(uid, who)
    p = db.one("SELECT jpeg FROM photos WHERE user_id=? AND version=?", uid, version)
    if not p:
        raise HTTPException(404, "No such photo")
    return Response(p["jpeg"], media_type="image/jpeg")


class CodeRequest(BaseModel):
    invite: bool = False  # sent to someone elsewhere, so it lasts a week instead of half an hour
    origin: str = Field(pattern=r"^https?://[^\s/]+$", max_length=255)


def make_code(kind: str, uid: int | None, ttl=PAIR_MS) -> str:
    code = new_code()
    db.run("INSERT INTO pair_codes VALUES(?,?,?,?)", digest(code), kind, uid, now_ms() + ttl)
    return code


@app.post("/api/people/{uid}/pair-code")
def pair_code(uid: int, b: CodeRequest, who: Who = Depends(signed_in)):
    if not (who.admin or (who.kind == "web" and who.user_id == uid)):
        raise HTTPException(403, "You can only connect your own phone")
    need_person(uid)
    ttl = INVITE_MS if b.invite and who.admin else PAIR_MS
    code, server = make_code("device", uid, ttl), public_url() or b.origin
    link = f"{server}/pair#{code}"
    return {"code": code, "server": server, "link": link, "minutes": ttl // 60_000,
            "app_link": "pring://pair?" + urlencode({"server": server, "code": code}),
            "qr": segno.make(link, error="m").svg_data_uri(scale=6, border=2, dark="#24305E")}


@app.post("/api/ha/pair-code")
def ha_code(b: CodeRequest, who: Who = Depends(admin)):
    return {"code": make_code("ha", None), "server": public_url() or b.origin, "minutes": PAIR_MS // 60_000}


class Pair(BaseModel):
    code: str = Field(max_length=40)
    kind: str = Field(pattern="^(device|ha)$")
    label: str = Field("", max_length=80)
    app_version: str = Field("", max_length=20)
    package: str = Field("", max_length=100)


@app.post("/api/pair")
def pair(b: Pair, request: Request):
    throttle("pair:" + access.neighborhood(client_ip(request)), limit=20)
    with db.tx():
        h = digest(tidy_code(b.code))
        c = db.one("SELECT * FROM pair_codes WHERE hash=? AND kind=? AND expires>?", h, b.kind, now_ms())
        if not c:
            raise HTTPException(403, "That code is wrong or has expired. Make a new one and try again.")
        db.run("DELETE FROM pair_codes WHERE hash=?", h)
        note(request, "ha" if b.kind == "ha" else "phone", c["user_id"], b.label)
        if b.kind == "ha":
            token = db.new_token("ha", None, b.label or "Home Assistant")
        else:
            # One phone per person: a new phone takes over from the old one.
            before = db.all("SELECT hash FROM tokens WHERE user_id=? AND kind IN ('device','app')", c["user_id"])
            for t in before:
                revoke(t["hash"])
            token = db.new_token("device", c["user_id"], b.label)
            db.run("INSERT INTO phones(user_id,model,app_version,package) VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET "
                   "model=excluded.model, app_version=excluded.app_version, package=excluded.package, gps=NULL, up_ask=NULL, up_state=NULL, up_note=NULL", c["user_id"], b.label, b.app_version, b.package)
            u = db.one("SELECT name FROM users WHERE id=?", c["user_id"])
    if b.kind == "ha":  # it sees everyone, so whoever runs this server should know
        tell_admins(f"A Home Assistant was just connected from {client_ip(request)}. It can see everyone. If that wasn't you, disconnect it under Settings, Home Assistant.")
        return {"token": token, "name": settings.APP_NAME}
    if before:  # a first phone is no surprise, a second one might be
        tell_owner(c["user_id"], f"Your place in {settings.APP_NAME} moved to another phone: {b.label or 'unknown'}, from {client_ip(request)}. "
                                 "The old one is disconnected. If that wasn't you, tell an admin.")
    push_person(c["user_id"])
    return {"token": token, "user_id": c["user_id"], "person": u["name"], "name": settings.APP_NAME} | phone_sync(c["user_id"])


@app.post("/api/app-session")
def app_session(request: Request, response: Response, who: Who = Depends(phone)):
    """Signs the phone's built-in map in, without a password."""
    for t in db.all("SELECT hash FROM tokens WHERE user_id=? AND kind='app'", who.user_id):
        revoke(t["hash"])
    return {"cookie": start_session(request, response, who.user_id, "app")}


@app.post("/api/unpair")
def unpair(who: Who = Depends(phone)):
    drop_phone(who.user_id)
    return {"ok": True}


def drop_phone(uid: int):
    for t in db.all("SELECT hash FROM tokens WHERE user_id=? AND kind IN ('device','app')", uid):
        revoke(t["hash"])
    push_person(uid)


# ---------------------------------------------------------------- phone uploads

class Point(BaseModel):
    ts: int
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    acc: float | None = Field(None, ge=0, le=1e6)
    alt: float | None = Field(None, ge=-2000, le=100000)
    speed: float | None = Field(None, ge=0, le=1500)
    bearing: float | None = Field(None, ge=0, le=360)
    battery: int | None = Field(None, ge=0, le=100)


class DriveEvent(BaseModel):
    ts: int
    kind: str = Field(pattern="^(brake|accel|phone)$")
    value: float = Field(ge=0, le=100_000)


class UpdateReport(BaseModel):
    state: str = Field(pattern="^[a-z]{2,20}$")
    note: str = Field("", max_length=300)


class Navigation(BaseModel):
    app: str = Field("", max_length=40)
    since: int                                  # when this phone saw the navigation start
    eta: int | None = None
    left_m: int | None = Field(None, ge=0, le=50_000_000)
    to: str = Field("", max_length=80)


class Upload(BaseModel):
    package: str = Field("", max_length=100)
    nav: Navigation | None = None  # what Google Maps or another app is showing right now
    update: UpdateReport | None = None  # what the app is doing about a newer build; missing before 1.5.1
    drive: list[DriveEvent] = Field([], max_length=200)
    points: list[dict] = Field(max_length=500)  # checked one by one: a bad reading must not cost the good ones
    battery: int | None = Field(None, ge=0, le=100)
    charging: bool = False
    gps: str = Field("ok", pattern="^(ok|searching|off|no_permission)$")
    power: str = Field("", pattern="^(moving|seated|still|asleep|)$")  # how the phone is saving power; missing before 1.11
    app_version: str = Field("", max_length=20)


UPLOADS = 240, 60  # a minute, from one phone. Far more than any setting causes; a broken or stolen phone can't keep the server busy


@app.post("/api/points")
def upload(b: Upload, who: Who = Depends(phone)):
    throttle(f"points:{who.token}", *UPLOADS)
    uid, now, cfg = who.user_id, now_ms(), db.config()
    good = []
    for raw in b.points:
        with suppress(ValidationError):
            good.append(Point(**raw))
    if len(good) < len(b.points):
        log.warning("Skipped %d unusable positions from %s", len(b.points) - len(good), who.name)
    pts = sorted((p for p in good if now - cfg.retention_days * DAY < p.ts < now + 120_000), key=lambda p: p.ts)
    news, fast, friend = [], [], is_friend(uid)
    limit = None if friend else db.one("SELECT speed_limit FROM users WHERE id=?", uid)["speed_limit"]
    before = db.one("SELECT low,quiet,gps FROM phones WHERE user_id=?", uid) or {"low": 0, "quiet": 0, "gps": None}
    with db.tx():
        for p in pts:
            db.run("INSERT OR IGNORE INTO points VALUES(?,?,?,?,?,?,?,?,?)", uid, p.ts, p.lat, p.lon, p.acc,
                   p.alt, p.speed, p.bearing, p.battery)
        r = db.one("SELECT state FROM presence WHERE user_id=?", uid)
        st = json.loads(r["state"]) if r else {}
        fresh = [p for p in pts if p.ts > st.get("last_ts", 0) and (p.acc or 0) <= cfg.max_accuracy_m]
        if fresh:
            pl = places()
            t, left, by_id = StayTracker.load(pl, cfg.stay_radius_m, st), st.get("left_at"), {p.id: p for p in pl}
            for p in fresh:
                f = Fix(p.ts, p.lat, p.lon, p.acc or 0, p.speed)
                left = left_at(t.feed(f), cfg, left)
                news += movement(st, t, f, by_id)
                if (v := speeding(st, f, limit)) is not None:
                    fast.append((v, f.ts))
            save_presence(uid, t, left, fresh[-1].ts, st)
        if cfg.driving_reports and not friend:
            for d in b.drive:
                if now - cfg.retention_days * DAY < d.ts < now + 120_000:
                    db.run("INSERT OR IGNORE INTO drive_events VALUES(?,?,?,?)", uid, d.ts, d.kind, d.value)
        db.run("""INSERT INTO phones(user_id,battery,charging,gps,last_seen,app_version,package) VALUES(?,?,?,?,?,?,?)
                  ON CONFLICT(user_id) DO UPDATE SET battery=excluded.battery, charging=excluded.charging,
                  gps=excluded.gps, last_seen=excluded.last_seen, app_version=excluded.app_version, package=excluded.package""",
               uid, b.battery, b.charging, b.gps, now, b.app_version, b.package)
        low = before["low"]
        if b.battery is not None:
            if b.charging or b.battery >= cfg.low_battery_pct + 10:
                low = 0
            elif b.battery <= cfg.low_battery_pct and not low:
                low = 1
        db.run("UPDATE phones SET low=?, quiet=0, power=?, up_state=?, up_note=?, up_at=? WHERE user_id=?", low, b.power,
               b.update and b.update.state, b.update and b.update.note, now, uid)
        if b.battery is not None:
            v, was = b.app_version.split(" (")[0], db.one("SELECT level,charging,version FROM battery_log WHERE user_id=? ORDER BY ts DESC LIMIT 1", uid)
            if was != {"level": b.battery, "charging": int(b.charging), "version": v}:
                db.run("INSERT OR IGNORE INTO battery_log VALUES(?,?,?,?,?)", uid, now, b.battery, b.charging, v)
        app = apk_info()
        if app and app_code(b.app_version) >= app["code"]:
            db.run("UPDATE phones SET up_ask=NULL WHERE user_id=? AND up_ask IS NOT NULL", uid)
    for kind, place, ts in news:
        happened(uid, kind, ts, place)
        if kind == "arrive":
            turned_up(uid, place, ts)
    for v, ts in fast:
        happened(uid, "speed", ts, value=f"{v:.1f}")
    update_trip(uid, b.nav, news)
    if low and not before["low"]:
        happened(uid, "low_battery", now, value=str(b.battery))
    if before["quiet"]:
        happened(uid, "back", now)
    if b.gps in ("off", "no_permission") and before["gps"] not in ("off", "no_permission", None):
        happened(uid, "location_off", now)
    was_along(uid, news)
    settle()
    push_person(uid)
    return phone_sync(uid)


# ---------------------------------------------------------------- people, history

def need_person(uid: int) -> dict:
    u = db.one("SELECT id,name,username,admin,color FROM users WHERE id=?", uid)
    if not u:
        raise HTTPException(404, "No such person")
    return u


@app.get("/api/state")
def state(who: Who = Depends(signed_in)):
    return full_state(who.user_id)


def tell(segs: list[dict], who: Who, uid: int) -> list[dict]:
    """Takes the names off places this viewer isn't told about. Top speeds stay within the family."""
    if who.friend or is_friend(uid):
        for s in segs:
            s.pop("max_speed", None)
    if who.friend:
        known = {p.id for p in places_for(who.user_id)}
        for s in segs:
            if s.get("place_id") and s["place_id"] not in known:
                s["place_id"] = s["name"] = None
    return segs


@app.get("/api/people/{uid}/history")
def history(uid: int, start: int, end: int, who: Who = Depends(signed_in)):
    need_visible(uid, who)
    if not 0 < end - start <= 7 * DAY:
        raise HTTPException(400, "Choose a range of up to 7 days")
    cfg = db.config()
    # Look back a day so a stay that began before the range keeps its real start and duration.
    fixes = load_fixes(uid, start - DAY, end, cfg.max_accuracy_m)
    segs = [s for s in timeline(fixes, places(), cfg.stay_radius_m, cfg.min_stay_s * 1000) if s["end"] >= start]
    segs = tell(segs, who, uid)
    for s in segs:
        if s["kind"] == "stay" and not s["name"] and (a := db.one("SELECT address FROM addresses WHERE cell=?", cell(s["lat"], s["lon"]))):
            s["address"] = a["address"]
    p = person_state(uid, cfg, who.user_id)
    if segs and segs[-1]["kind"] == "stay" and p["fix"] and p["fix"]["ts"] - segs[-1]["end"] < 120_000:
        segs[-1]["ongoing"] = True
        if p["spot"] and p["spot"]["kind"] != "moving" and p["spot"]["place_id"] == segs[-1]["place_id"]:
            segs[-1]["start"] = min(segs[-1]["start"], p["spot"]["since"])
    return {"points": [[f.ts, round(f.lat, 6), round(f.lon, 6), round(f.acc), f.speed] for f in fixes if f.ts >= start],
            "segments": segs}


@app.get("/api/people/{uid}/at")
def at(uid: int, ts: int, who: Who = Depends(signed_in)):
    """Where someone was at one moment, and which stay or trip that moment belongs to."""
    need_visible(uid, who)
    cfg = db.config()
    fixes = load_fixes(uid, ts - DAY, ts + DAY, cfg.max_accuracy_m)
    hit = locate(fixes, ts)
    if not hit:
        raise HTTPException(404, "There is no location from the day before that time")
    segs = tell(timeline(fixes, places(), cfg.stay_radius_m, cfg.min_stay_s * 1000), who, uid)
    return hit | {"segment": next((s for s in reversed(segs) if s["start"] <= ts <= s["end"]), None)}


PhoneNumber = Field(None, max_length=24, pattern=r"^\+?[0-9 ().-]*$")


class PersonIn(BaseModel):
    name: str = Name
    color: str = Field(COLORS[0], pattern="^#[0-9A-Fa-f]{6}$")
    username: str | None = Field(None, min_length=2, max_length=40, pattern=r"^[A-Za-z0-9._@-]+$")
    password: str | None = Field(None, min_length=10, max_length=200)
    admin: bool = False
    avatar: str | None = Avatar
    role: str | None = Field(None, pattern="^(family|friend)$")  # left out = no change
    child: bool | None = None
    number: str | None = PhoneNumber
    speed_limit: float | None = Field(None, ge=0, le=100)  # m/s; 0 turns it off, left out = no change
    sees: list[int] | None = Field(None, max_length=500)     # exactly who this person may see; left out = no change
    seen_by: list[int] | None = Field(None, max_length=500)  # exactly who may see this person
    suggest: bool | None = None  # suggest new places to them? left out = no change


@app.get("/api/people")
def people(who: Who = Depends(admin)):
    rows = db.all("SELECT id,name,username,admin,color,avatar,role,child,number,speed_limit,pw_hash IS NOT NULL AS can_sign_in, totp IS NOT NULL AS two_step, suggest FROM users ORDER BY id")
    sees = {r["id"]: visible(r["id"]) - {r["id"]} for r in rows}
    return [r | {"suggest": gets_suggestions(r), "sees": sorted(sees[r["id"]]), "seen_by": [v for v in sees if r["id"] in sees[v]], "device": device(r["id"])} for r in rows]


def link(viewer: dict, target: dict, allow: bool):
    db.run("DELETE FROM sees WHERE viewer=? AND target=?", viewer["id"], target["id"])
    if allow != default_sees(viewer, target):
        db.run("INSERT INTO sees VALUES(?,?,?)", viewer["id"], target["id"], allow)


def set_circle(uid: int, b: PersonIn, was: dict, inviter: int | None = None):
    """Family or friend, child or not, and what that means for who sees whom."""
    role, child = b.role or was["role"], int(was["child"] if b.child is None else b.child)
    if role == "friend":
        child = 0
    db.run("UPDATE users SET role=?, child=? WHERE id=?", role, child, uid)
    if b.number is not None:
        db.run("UPDATE users SET number=? WHERE id=?", b.number.strip(), uid)
    if b.suggest is not None:
        db.run("UPDATE users SET suggest=? WHERE id=?", b.suggest, uid)
    if b.speed_limit is not None:
        db.run("UPDATE users SET speed_limit=? WHERE id=?", b.speed_limit or None, uid)
    if role == "friend":  # speed and driving are family business
        db.run("UPDATE users SET speed_limit=NULL WHERE id=?", uid)
        db.run("DELETE FROM drive_events WHERE user_id=?", uid)
    if role != was["role"]:  # start over: a new friend is connected to nobody but whoever invited them
        db.run("DELETE FROM sees WHERE viewer=? OR target=?", uid, uid)
    if child and not was["child"]:  # out of every friend's sight from this moment, whatever was allowed before
        db.run("""DELETE FROM sees WHERE (target=? AND viewer IN (SELECT id FROM users WHERE role='friend'))
                  OR (viewer=? AND target IN (SELECT id FROM users WHERE role='friend'))""", uid, uid)
    me, others = db.one("SELECT id,role FROM users WHERE id=?", uid), db.all("SELECT id,role FROM users WHERE id<>?", uid)
    if role == "friend" and was["role"] != "friend":
        for t in others:
            if t["id"] == inviter:
                link(me, t, True)
                link(t, me, True)
    for t in others:
        if b.sees is not None:
            link(me, t, t["id"] in b.sees)
        if b.seen_by is not None:
            link(t, me, t["id"] in b.seen_by)


@app.post("/api/people")
def add_person(b: PersonIn, request: Request, who: Who = Depends(admin)):
    if bool(b.username) != bool(b.password):
        raise HTTPException(400, "To allow browser sign-in, enter both a username and a password")
    if b.admin and not b.username:
        raise HTTPException(400, "An admin needs a username and password")
    if b.username and db.one("SELECT 1 FROM users WHERE username=?", b.username):
        raise HTTPException(409, "That username is taken")
    if b.admin and b.role == "friend":
        raise HTTPException(400, "A friend can't be an admin")
    if b.password:
        access.judge_password(b.password, b.username)
    n = db.one("SELECT COUNT(*) n FROM users")["n"]
    color = b.color if "color" in b.model_fields_set else COLORS[n % len(COLORS)]
    uid = db.run("INSERT INTO users(name,username,pw_hash,admin,color,avatar,created) VALUES(?,?,?,?,?,?,?)", b.name.strip(),
                 b.username, hash_password(b.password) if b.password else None, b.admin, color,
                 b.avatar or AVATARS[n % len(AVATARS)], now_ms()).lastrowid
    set_circle(uid, b, {"role": "family", "child": 0}, who.user_id)
    if b.admin:
        note(request, "admin", who.user_id, b.name.strip())
    push_state()
    return {"id": uid}


@app.put("/api/people/{uid}")
def edit_person(uid: int, b: PersonIn, request: Request, who: Who = Depends(admin)):
    need_person(uid)
    old = db.one("SELECT * FROM users WHERE id=?", uid)
    if uid == who.user_id and not b.admin:
        raise HTTPException(400, "You can't remove your own admin rights")
    if b.username and db.one("SELECT 1 FROM users WHERE username=? AND id<>?", b.username, uid):
        raise HTTPException(409, "That username is taken")
    if b.admin and (b.role or old["role"]) == "friend":
        raise HTTPException(400, "A friend can't be an admin")
    check_avatar(uid, b.avatar)
    if b.password:
        access.judge_password(b.password, b.username)
    pw = hash_password(b.password) if b.password else (old["pw_hash"] if b.username else None)
    if (b.username and not pw) or (b.admin and not b.username):
        raise HTTPException(400, "Browser sign-in needs both a username and a password")
    db.run("UPDATE users SET name=?,color=?,username=?,pw_hash=?,admin=?,avatar=? WHERE id=?",
           b.name.strip(), b.color, b.username, pw, b.admin, b.avatar or old["avatar"], uid)
    set_circle(uid, b, old, who.user_id)
    if b.password or (old["username"] and not b.username):
        end_sessions(uid, who.token)
        note(request, "password", who.user_id, b.name.strip())
    if not b.username:  # no browser sign-in, so no second step either
        db.run("UPDATE users SET totp=NULL, totp_new=NULL, recovery='[]' WHERE id=?", uid)
    if b.admin and not old["admin"]:
        note(request, "admin", who.user_id, b.name.strip())
    push_state()
    return {"ok": True}


@app.delete("/api/people/{uid}")
def delete_person(uid: int, who: Who = Depends(admin)):
    if uid == who.user_id:
        raise HTTPException(400, "You can't delete yourself")
    need_person(uid)
    for t in db.all("SELECT hash FROM tokens WHERE user_id=?", uid):
        revoke(t["hash"])
    db.run("DELETE FROM users WHERE id=?", uid)
    push_state()
    return {"ok": True}


@app.get("/api/people/{uid}/phone")
def phone_details(uid: int, who: Who = Depends(admin)):
    need_person(uid)
    if not (d := device(uid)):
        raise HTTPException(404, "No phone is connected")
    return d


@app.post("/api/people/{uid}/phone/update")
def force_update(uid: int, who: Who = Depends(admin)):
    """Asks one phone to install the newest build now. Kept until the phone runs it, so it also reaches a phone that is offline."""
    d = phone_details(uid, who)
    if not d["latest"]:
        raise HTTPException(409, "The app hasn't been built on this server yet. Run ./update.sh there first.")
    if d["moved"]:
        raise HTTPException(409, "This phone still has the old Pring app, which can't update into the new one. Install the new one once, with Connect phone.")
    if not d["behind"]:
        raise HTTPException(409, f"This phone already has the newest version, {d['latest']}.")
    db.run("UPDATE phones SET up_ask=? WHERE user_id=?", now_ms(), uid)
    hub.send({"type": "update"}, user_id=uid, kind="device")
    push_person(uid)
    return device(uid)


@app.delete("/api/people/{uid}/phone")
def disconnect_phone(uid: int, who: Who = Depends(admin)):
    need_person(uid)
    drop_phone(uid)
    return {"ok": True}


def proxy_hint(r: Request) -> str | None:
    """A proxy that isn't trusted yet hides https and everyone's real address from us."""
    peer = r.scope.get("pring_peer", "")
    return peer if (r.headers.get("x-forwarded-proto") or r.headers.get("x-forwarded-for")) and not access.Gate.trusts(peer) else None


class Proxies(BaseModel):
    proxies: list[Annotated[str, Field(max_length=60)]] = Field(max_length=20)


@app.put("/api/server/proxies")
def set_proxies(b: Proxies, request: Request, who: Who = Depends(admin)):
    """Counts from the next request on; no restart."""
    try:
        nets = list(dict.fromkeys(str(n.network_address) if n.num_addresses == 1 else str(n) for n in map(access.read_proxy, filter(str.strip, b.proxies))))
    except ValueError as e:
        raise HTTPException(400, f"{e}.")
    db.run("INSERT OR REPLACE INTO kv VALUES('trusted_proxies',?)", json.dumps(nets))
    access.Gate.load(nets)
    note(request, "proxies", who.user_id, ", ".join(nets) or "none")
    return {"proxies": nets}


class Switch(BaseModel):
    on: bool


@app.put("/api/server/https-only")
def set_https_only(b: Switch, request: Request, who: Who = Depends(admin)):
    if b.on and request.url.scheme != "https":  # proves that https works before anything depends on it
        raise HTTPException(409, "Open this page over https first, and turn it on there. Otherwise you could lock yourself out.")
    db.run("INSERT OR REPLACE INTO kv VALUES('https_only','1')") if b.on else db.run("DELETE FROM kv WHERE key='https_only'")
    note(request, "https_on" if b.on else "https_off", who.user_id)
    return {"ok": True}


@app.get("/api/security")
def security(request: Request, who: Who = Depends(admin)):
    return {"https": request.url.scheme == "https", "https_only": flag("https_only"), "untrusted_proxy": proxy_hint(request),
            "public_url": public_url() or None, "you": client_ip(request), "sessions": sessions(None, who.token),
            "no_two_step": [u["name"] for u in db.all("SELECT name FROM users WHERE admin=1 AND totp IS NULL ORDER BY id")],
            "log": db.all("""SELECT l.ts,l.what,l.ip,l.agent,l.note,u.name FROM access_log l LEFT JOIN users u ON u.id=l.user_id ORDER BY l.id DESC LIMIT 60""")}


class PublicUrl(BaseModel):
    url: str = Field(max_length=255)


@app.put("/api/server/public-url")
async def set_public_url(b: PublicUrl, request: Request, who: Who = Depends(admin)):
    """Saves the address phones use, then tries it. Phones move to it by themselves."""
    url = b.url.strip().rstrip("/")
    if url and "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    if url and (parts.scheme not in ("http", "https") or not parts.hostname or parts.path or parts.query or parts.username):
        raise HTTPException(400, "Enter just the address, such as https://pring.example.com")
    db.run("INSERT OR REPLACE INTO kv VALUES('public_url',?)", url) if url else db.run("DELETE FROM kv WHERE key='public_url'")
    await asyncio.to_thread(push_state)
    if not public_url():
        return {"url": None, "ok": True, "message": "Saved. Phones use whatever address you open this page with."}
    ok, message = await try_public(public_url(), request)
    return {"url": public_url(), "ok": ok, "message": message}


async def try_public(url: str, request: Request) -> tuple[bool, str]:
    try:
        r = await request.app.state.http.get(url + "/api/info", follow_redirects=False)
        if r.status_code in (301, 302, 307, 308):
            return False, f"That address redirects to {r.headers.get('location', 'another one')}. Enter the final address."
        if r.status_code != 200 or r.json().get("server_id") != await asyncio.to_thread(server_id):
            return False, "Something answered there, but not this server. Check the host and port in your proxy."
    except (httpx.HTTPError, ValueError, AttributeError):
        return False, "This server couldn't open that address itself. That can be normal on a home network; check it from a phone on mobile data."
    try:
        async with websockets.connect(url.replace("http", "ws", 1) + "/api/ws", open_timeout=8, proxy=None) as ws:
            await ws.recv()
    except websockets.ConnectionClosed as e:
        if e.rcvd and e.rcvd.code == 4401:  # our own "sign in first": the connection got all the way through
            open_too = False
            if url.startswith("https://") and urlsplit(url).port is None:
                with suppress(httpx.HTTPError):
                    r = await request.app.state.http.get("http://" + url[8:] + "/api/info", follow_redirects=False)
                    open_too = r.status_code == 200
            return True, "It works, including live updates. Phones switch to it within a minute of being online." + (
                " One thing to fix: the same address also answers without encryption. Turn on Force SSL for it in your proxy." if open_too else "")
    except (OSError, asyncio.TimeoutError, websockets.WebSocketException):
        pass
    return False, "The address works, but live updates don't get through. Turn on Websockets Support for this host in your proxy."


@app.get("/api/server")
def server_status(request: Request, who: Who = Depends(admin)):
    def size(folder: Path, pattern: str) -> int:
        return sum(f.stat().st_size for f in folder.glob(pattern) if f.is_file())
    apk = settings.APK_PATH
    r = db.one("SELECT COUNT(*) n, MIN(ts) oldest FROM points")
    return {"version": VERSION, "positions": r["n"], "oldest": r["oldest"], "database_bytes": size(settings.DATA_DIR, "pring.db*"),
            "map_bytes": size(settings.DATA_DIR / "tiles", "**/*.*"), "apk_built": int(apk.stat().st_mtime * 1000) if apk.is_file() else None,
            "public_url": public_url() or None, "app": apk_info(), "untrusted_proxy": proxy_hint(request), "proxies": proxies()}


def frame_origins() -> list[str]:
    """The addresses of connected Home Assistants. Only those may show Pring inside their own page."""
    return sorted({o for r in db.all("SELECT k.value FROM kv k JOIN tokens t ON k.key='frame:' || t.hash WHERE t.kind='ha'") for o in json.loads(r["value"])})


class Frame(BaseModel):
    origins: list[Annotated[str, Field(pattern=r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$", max_length=200)]] = Field(max_length=5)


@app.put("/api/ha/frame")
def set_frame(b: Frame, who: Who = Depends(signed_in)):
    if who.kind != "ha":
        raise HTTPException(403, "Only Home Assistant can do this")
    db.run("INSERT OR REPLACE INTO kv VALUES(?,?)", f"frame:{who.token}", json.dumps(b.origins))
    return {"url": public_url() or None}


@app.get("/api/ha/connections")
def ha_connections(who: Who = Depends(admin)):
    return db.all("SELECT hash AS id,label,created,last_used FROM tokens WHERE kind='ha' ORDER BY created")


@app.delete("/api/ha/connections/{tid}")
def ha_disconnect(tid: str, who: Who = Depends(admin)):
    if db.one("SELECT 1 FROM tokens WHERE hash=? AND kind='ha'", tid):
        revoke(tid)
    return {"ok": True}


# ---------------------------------------------------------------- places, config

class PlaceIn(BaseModel):
    name: str = Name
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius: float = Field(100, ge=30, le=5000)
    icon: str | None = Field(None, pattern="^[a-z0-9-]{2,40}$")
    friends: bool = False  # may friends see its name?
    category: str | None = None  # None: work it out, or leave it as it is
    alerts: bool | None = None  # tell the family about coming and going, or just a marker? None: whatever suits the category


PLACE_KINDS = {  # OpenStreetMap types -> our icons
    "school": "school", "university": "school", "college": "school", "kindergarten": "school", "library": "school",
    "house": "home", "residential": "home", "apartments": "home", "office": "work", "industrial": "work",
    "supermarket": "shop", "mall": "shop", "shop": "shop", "retail": "shop", "restaurant": "food", "cafe": "food",
    "fast_food": "food", "pub": "food", "bar": "food", "fitness_centre": "gym", "sports_centre": "gym", "stadium": "gym",
    "pitch": "gym", "park": "park", "playground": "park", "nature_reserve": "park", "beach": "park", "hospital": "doctor",
    "clinic": "doctor", "doctors": "doctor", "dentist": "doctor", "pharmacy": "doctor", "place_of_worship": "church"}
OSM_CATEGORY = {"bank": "services", "post_office": "services", "hairdresser": "services", "fuel": "services", "car_repair": "services", "veterinary": "services",
                "townhall": "services", "aerodrome": "travel", "station": "travel", "hotel": "travel", "motel": "travel", "cinema": "fun", "theatre": "fun",
                "museum": "fun", "zoo": "fun", "theme_park": "fun", "house": "family", "residential": "family", "apartments": "family"}
searches: dict[str, tuple[float, list]] = {}
search_gate = asyncio.Lock()
search_last = 0.0


NEARBY_M = 80_000


@app.get("/api/search")
async def search(q: str, request: Request, lat: float | None = None, lon: float | None = None, typing: bool = False, who: Who = Depends(person)):
    """Finds an address or place by name, closest first. With typing=1 it answers while someone types, from the service made for that.
    lat and lon are only for looking somewhere else; normally it is about where this person is."""
    throttle(f"search:{who.user_id}", limit=120, window=60)
    q = " ".join(q.split())[:200]
    if len(q) < 3:
        raise HTTPException(400, "Type at least three letters")
    if settings.GEOCODER_URL.lower() == "off":
        raise HTTPException(404, "Address search is turned off on this server")
    at = (lat, lon) if lat is not None and lon is not None and abs(lat) <= 85 and abs(lon) <= 180 else await asyncio.to_thread(whereabouts, who.user_id)
    lang = request.headers.get("accept-language", "en")
    found, failed = [], None
    try:
        found = await asyncio.wait_for(suggestions(q, at, lang), 8)
    except (HTTPException, asyncio.TimeoutError) as e:
        failed = e if isinstance(e, HTTPException) else HTTPException(502, "Address search isn't answering. Try again, or tap the map instead.")
    if not typing:  # asked for on purpose: the second service knows some addresses the first doesn't
        try:
            more = await lookup(q, at, lang)
            found = found + [m for m in more if not any(m["name"].lower() == f["name"].lower() and distance_m(m["lat"], m["lon"], f["lat"], f["lon"]) < 150 for f in found)]
        except HTTPException as e:
            failed = failed and e
    if failed and not found:
        raise failed
    return ranked(q, found, at)[:8]


def whereabouts(uid: int) -> tuple[float, float] | None:
    """Where this person is, or else their Home."""
    f = last_fix(uid) or next((vars(p) for p in places_for(uid) if p.category == "home"), None)
    return (f["lat"], f["lon"]) if f else None


def ranked(q: str, found: list[dict], at: tuple[float, float] | None) -> list[dict]:
    """What matches every word comes first, then what is nearby, by distance. A street named after a shop comes after the shop."""
    asked = [w for w in re.findall(r"\w+", q.lower()) if len(w) > 1]

    def order(x):
        i, f = x
        have = re.findall(r"\w+", f"{f['name']} {f['detail']}".lower())
        near = f["away_m"] is not None and f["away_m"] <= NEARBY_M
        return (sum(not any(h.startswith(w) for h in have) for w in asked), not near, f["street"] and not re.search(r"\d", q), f["away_m"] if near else i)
    out = [f | {"away_m": round(distance_m(at[0], at[1], f["lat"], f["lon"])) if at else None} for f in found]
    return [{k: v for k, v in f.items() if k != "street"} for _, f in sorted(enumerate(out), key=order)]


def remembered(key: str) -> list | None:
    hit = searches.get(key)
    return hit[1] if hit and time.monotonic() - hit[0] < 86400 else None


def remember(key: str, found: list) -> list:
    if len(searches) > 1000:
        searches.clear()
    searches[key] = (time.monotonic(), found)
    return found


async def suggestions(q: str, at, lang: str) -> list[dict]:
    """Photon: made for searching while typing, and it puts places nearby first. It only learns the rough area, about 10 km."""
    if settings.SUGGEST_URL.lower() == "off":
        return []
    params = {"q": q, "limit": 15}
    if (short := lang[:2].lower()) in ("en", "de", "fr", "it"):
        params["lang"] = short
    if at:
        params |= {"lat": round(at[0], 1), "lon": round(at[1], 1), "zoom": 10, "location_bias_scale": 0.1}
    key = json.dumps(["photon", params]).lower()
    if (hit := remembered(key)) is not None:
        return hit
    for last in (False, False, True):  # it drops a connection now and then
        try:
            r = await app.state.http.get(settings.SUGGEST_URL + "/api/", params=params, timeout=6)
            r.raise_for_status()
            return remember(key, [f for x in r.json()["features"] if (f := suggestion(x))])
        except httpx.TransportError as e:
            await asyncio.sleep(.2)
            if last:
                log.warning("Place suggestions failed: %s", type(e).__name__)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            log.warning("Place suggestions failed: %s", type(e).__name__)
            break
    raise HTTPException(502, "Address search isn't answering. Try again, or tap the map instead.")


def suggestion(x: dict) -> dict | None:
    p, (lon, lat) = x["properties"], x["geometry"]["coordinates"]
    street = " ".join(filter(None, (p.get("housenumber"), p.get("street"))))
    name = p.get("name") or street
    if not name:
        return None
    town = p.get("city") or p.get("district") or p.get("county")
    detail = ", ".join(dict.fromkeys(v for v in (street, town, p.get("state"), p.get("postcode")) if v and v != name))
    west, north, east, south = p.get("extent") or (lon, lat, lon, lat)
    kind, value = p.get("osm_key"), p.get("osm_value", "")
    icon = PLACE_KINDS.get(value) or ("shop" if kind == "shop" else "work" if kind == "office" else "home" if kind == "building" and not p.get("name") else None)
    return place_found(name, detail or p.get("country", ""), lat, lon, south, north, west, east, icon, value, kind == "highway")


def place_found(name, detail, lat, lon, south, north, west, east, icon, value, street) -> dict:
    reach = max(distance_m(south, lon, north, lon), distance_m(lat, west, lat, east)) / 2
    return {"name": name[:40], "detail": detail, "lat": lat, "lon": lon, "radius": round(min(500, max(80, reach * 1.1)) / 10) * 10, "icon": icon,
            "category": OSM_CATEGORY.get(value) or guess_category(name, icon), "street": street}


async def lookup(q: str, at, lang: str) -> list[dict]:
    """Nominatim: exact addresses. Its rules allow one search per second and none while typing."""
    global search_last
    params = {"q": q, "format": "jsonv2", "limit": 6, "addressdetails": 1}
    if at:
        lat, lon = round(at[0], 1), round(at[1], 1)
        params["viewbox"] = f"{lon - .7:.1f},{lat + .5:.1f},{lon + .7:.1f},{lat - .5:.1f}"
    key = json.dumps([params, lang]).lower()
    async with search_gate:
        if (hit := remembered(key)) is not None:
            return hit
        await asyncio.sleep(max(0, search_last + 1.1 - time.monotonic()))
        try:
            r = await app.state.http.get(settings.GEOCODER_URL + "/search", params=params, headers={"Accept-Language": lang})
            r.raise_for_status()
            return remember(key, [search_result(x) for x in r.json()])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            log.warning("Address search failed: %s", type(e).__name__)
            raise HTTPException(502, "Address search isn't answering. Try again, or tap the map instead.")
        finally:
            search_last = time.monotonic()


def cell(lat: float, lon: float) -> str:
    return f"{lat:.4f},{lon:.4f}"  # about 10 m


class Spot(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


@app.post("/api/address")
async def address(b: Spot, request: Request, who: Who = Depends(person)):
    """The street address of one stop, looked up once and then remembered for good."""
    global search_last
    key = cell(b.lat, b.lon)
    if settings.GEOCODER_URL.lower() == "off":
        raise HTTPException(404, "Address search is turned off on this server")
    async with search_gate:
        if hit := await asyncio.to_thread(db.one, "SELECT address FROM addresses WHERE cell=?", key):
            return hit
        await asyncio.sleep(max(0, search_last + 1.1 - time.monotonic()))
        try:
            r = await request.app.state.http.get(settings.GEOCODER_URL + "/reverse", params={
                "lat": f"{b.lat:.5f}", "lon": f"{b.lon:.5f}", "format": "jsonv2", "zoom": 18, "addressdetails": 1})
            r.raise_for_status()
            x = r.json()
            if "display_name" not in x:
                raise HTTPException(404, "No address is known for that spot")
            found = search_result(x)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            log.warning("Address lookup failed: %s", type(e).__name__)
            raise HTTPException(502, "Address search isn't answering. Try again in a moment.")
        finally:
            search_last = time.monotonic()
    parts = found["detail"].split(", ")
    text = ", ".join(dict.fromkeys([found["name"], *parts[:2]]))
    await asyncio.to_thread(db.run, "INSERT OR REPLACE INTO addresses VALUES(?,?)", key, text)
    return {"address": text}


def search_result(x: dict) -> dict:
    a = x.get("address") or {}
    street = " ".join(filter(None, (a.get("house_number"), a.get("road"))))
    name = x.get("name") or street or x["display_name"].split(",")[0]
    town = a.get("city") or a.get("town") or a.get("village") or a.get("hamlet") or a.get("county")
    detail = ", ".join(dict.fromkeys(p for p in (street, town, a.get("state"), a.get("postcode")) if p and p != name))
    south, north, west, east = map(float, x["boundingbox"])
    lat, lon = float(x["lat"]), float(x["lon"])
    icon = PLACE_KINDS.get(x.get("type", "")) or ("shop" if x.get("category") == "shop" else "work" if x.get("category") == "office" else None)
    return place_found(name, detail or x["display_name"], lat, lon, south, north, west, east, icon, x.get("type", ""), x.get("category") == "highway")


def need_place(pid: int, who: Who):
    """Admins and Home Assistant may change any place, everyone else only the ones they added."""
    p = db.one("SELECT owner FROM places WHERE id=?", pid)
    if not p:
        raise HTTPException(404, "No such place")
    if who.kind == "ha":
        return
    if who.friend or (not who.admin and (p["owner"] != who.user_id or (is_home(pid) and not need_person(who.user_id)["admin"]))):
        raise HTTPException(403, "Only an admin or the person who added this place can change it")


def pick_category(b: PlaceIn, who: Who, pid: int | None = None) -> str:
    """Checks the choice, and moves the family's one Home if this place becomes it."""
    if b.category is None:
        return db.one("SELECT category FROM places WHERE id=?", pid)["category"] if pid else guess_category(b.name, b.icon)
    if b.category not in CATEGORIES:
        raise HTTPException(400, "No such category")
    if pid and is_home(pid) and b.category != "home":
        raise HTTPException(409, "The family needs a Home. Make another place Home first, then this one can change.")
    if b.category == "home" and not (pid and is_home(pid)):
        if not who.admin and who.kind != "ha":
            raise HTTPException(403, "Only an admin can choose the family's Home")
        db.run("UPDATE places SET category='family' WHERE category='home' AND id IS NOT ?", pid)
    return b.category


def places_changed():
    for g in db.all("SELECT id,lat,lon FROM suggestions WHERE answer IS NULL"):  # somebody named that spot meanwhile
        if any(distance_m(g["lat"], g["lon"], p.lat, p.lon) <= p.radius + SAME_SPOT_M / 2 for p in places()):
            db.run("UPDATE suggestions SET answer='made' WHERE id=?", g["id"])
    rebuild_presence()
    push_state()


# ---------------------------------------------------------------- "You've been here a few times"

SAME_SPOT_M = 120
LONG_STOP_MS = 600_000


def gets_suggestions(u: dict) -> bool:
    return bool(u["role"] == "family" and (u["suggest"] if u["suggest"] is not None else not u["child"]))


def note_stops():
    """Once a minute: remembers longer stops at spots without a name, and suggests a place once someone keeps coming back."""
    first = not flag("stops_filled")
    pl, cfg, now = places(), db.config(), now_ms()
    for u in db.all("SELECT id,role,child,suggest FROM users"):
        if not gets_suggestions(u):
            continue
        if first:  # what they did before this version counts too
            for s in timeline(load_fixes(u["id"], now - cfg.retention_days * DAY, now, cfg.max_accuracy_m), pl, cfg.stay_radius_m, LONG_STOP_MS):
                if s["kind"] == "stay" and not s["place_id"]:
                    db.run("INSERT OR IGNORE INTO stops VALUES(?,?,?,?)", u["id"], s["start"], s["lat"], s["lon"])
        r = db.one("SELECT state FROM presence WHERE user_id=?", u["id"])
        s = json.loads(r["state"]).get("spot") if r else None
        if not s or s["place_id"] or s["end"] - s["start"] < LONG_STOP_MS or now - s["end"] > 1_800_000:
            continue
        if db.run("INSERT OR IGNORE INTO stops VALUES(?,?,?,?)", u["id"], s["start"], s["lat"], s["lon"]).rowcount or first:
            suggest(u["id"], s, cfg.suggest_visits)
    if first:
        db.run("INSERT OR REPLACE INTO kv VALUES('stops_filled','1')")


def suggest(uid: int, spot: dict, visits: int):
    near = lambda x: distance_m(x["lat"], x["lon"], spot["lat"], spot["lon"]) <= SAME_SPOT_M
    been = [x["start"] for x in db.all("SELECT * FROM stops WHERE user_id=?", uid) if near(x)]
    if len(been) < visits or len({time.strftime("%Y-%m-%d", time.localtime(t / 1000)) for t in been}) < 2:
        return
    if any(near(x) for x in db.all("SELECT lat,lon FROM suggestions WHERE user_id=?", uid)):
        return  # asked once, whatever they answered
    if any(distance_m(p.lat, p.lon, spot["lat"], spot["lon"]) <= p.radius + SAME_SPOT_M / 2 for p in places()):
        return
    db.run("INSERT INTO suggestions(user_id,ts,lat,lon,visits) VALUES(?,?,?,?,?)", uid, now_ms(), spot["lat"], spot["lon"], len(been))
    g = open_suggestions(uid)[-1]
    hub.show(uid, {"type": "suggest", "suggestion": g})
    hub.show(None, {"type": "suggest", "suggestion": g})


def open_suggestions(uid: int | None, undelivered=False) -> list[dict]:
    """None: everyone's, for Home Assistant."""
    out = db.all(f"""SELECT s.id,s.user_id,u.name,s.ts,s.lat,s.lon,s.visits FROM suggestions s JOIN users u ON u.id=s.user_id
                     WHERE s.answer IS NULL {'AND s.delivered IS NULL' if undelivered else ''} AND (? IS NULL OR s.user_id=?) ORDER BY s.id""", uid, uid)
    for g in out:
        a = db.one("SELECT address FROM addresses WHERE cell=?", cell(g["lat"], g["lon"]))
        g["address"] = a["address"] if a else None
    return out


@app.get("/api/suggestions")
def suggestions_list(who: Who = Depends(signed_in)):
    return open_suggestions(who.user_id)


class Answer(BaseModel):
    answer: str = Field(pattern="^(no|seen)$")


@app.post("/api/suggestions/{gid}")
def answer_suggestion(gid: int, b: Answer, who: Who = Depends(signed_in)):
    """no: don't suggest this spot again. seen: the phone has shown it."""
    r = db.one("SELECT user_id FROM suggestions WHERE id=?", gid)
    if not r or not (who.kind == "ha" or r["user_id"] == who.user_id):
        raise HTTPException(404, "No such suggestion")
    if b.answer == "no":
        db.run("UPDATE suggestions SET answer='no' WHERE id=? AND answer IS NULL", gid)
        hub.show(r["user_id"], {"type": "suggest", "suggestion": None})
    else:
        db.run("UPDATE suggestions SET delivered=? WHERE id=? AND delivered IS NULL", now_ms(), gid)
    return {"ok": True}


@app.post("/api/places")
def add_place(b: PlaceIn, who: Who = Depends(signed_in)):
    if who.friend:
        raise HTTPException(403, "Only family can add places")
    category = pick_category(b, who)
    if who.admin and b.category is None and "home" in words_of(b.name) and not db.one("SELECT 1 FROM places WHERE category='home'"):
        category = "home"
    pid = db.run("INSERT INTO places(name,lat,lon,radius,icon,owner,friends,category,alerts) VALUES(?,?,?,?,?,?,?,?,?)", b.name.strip(), b.lat, b.lon, b.radius,
                 b.icon or guess_icon(b.name), who.user_id, b.friends, category,
                 category == "home" or (category not in MARKERS if b.alerts is None else b.alerts)).lastrowid
    places_changed()
    return {"id": pid}


@app.put("/api/places/{pid}")
def edit_place(pid: int, b: PlaceIn, who: Who = Depends(signed_in)):
    need_place(pid, who)
    if not db.run("UPDATE places SET name=?,lat=?,lon=?,radius=?,icon=COALESCE(?,icon), friends=?, category=?, alerts=COALESCE(?,alerts) WHERE id=?",
                  b.name.strip(), b.lat, b.lon, b.radius, b.icon, b.friends, pick_category(b, who, pid), 1 if b.category == "home" else b.alerts, pid).rowcount:
        raise HTTPException(404, "No such place")
    places_changed()
    return {"ok": True}


@app.delete("/api/places/{pid}")
def delete_place(pid: int, who: Who = Depends(signed_in)):
    need_place(pid, who)
    if is_home(pid):
        raise HTTPException(409, "Home can't be deleted. Make another place Home first.")
    db.run("DELETE FROM places WHERE id=?", pid)
    places_changed()
    return {"ok": True}


@app.put("/api/config")
def set_config(b: dict, who: Who = Depends(admin)):
    """Only what is sent changes, so an older page can't reset settings it doesn't know."""
    try:
        db.save_config(Config(**(db.config().model_dump() | b)))
    except ValidationError as e:
        raise RequestValidationError(e.errors())
    places_changed()
    return {"ok": True}


# ---------------------------------------------------------------- ping

def push_ping(pid: str):
    p = db.one("SELECT * FROM pings WHERE id=?", pid)
    for v in {p["from_user"], p["to_user"], None}:
        hub.show(v, {"type": "ping_update", "ping": p})


class PingIn(BaseModel):
    loud: bool = False                       # rings at full alarm volume, even on silent
    message: str = Field("", max_length=140)


def understands(uid: int, *version: int) -> bool:
    """Is this person's app at least this version?"""
    have = re.match(r"(\d+)\.(\d+)", (db.one("SELECT app_version FROM phones WHERE user_id=?", uid) or {}).get("app_version") or "")
    return bool(have) and tuple(map(int, have.groups())) >= version


@app.post("/api/people/{uid}/ping")
def ping(uid: int, b: PingIn | None = None, who: Who = Depends(signed_in)):
    b = b or PingIn()
    need_visible(uid, who)
    if uid == who.user_id and not (b.loud and who.kind == "web"):  # finding your own phone, from a browser
        raise HTTPException(400, "That's you")
    if b.loud and who.friend:
        raise HTTPException(403, "Only family can ring a phone that is on silent")
    if not db.one("SELECT 1 FROM tokens WHERE user_id=? AND kind='device'", uid):
        raise HTTPException(409, "They have no phone connected")
    if b.loud and not understands(uid, 1, 6):
        raise HTTPException(409, "Their app is too old to ring on silent. Update it first, under Settings, Family and friends.")
    throttle(f"ping:{who.token}:{uid}", limit=10, window=60)
    pid, now = secrets.token_hex(8), now_ms()
    text = b.message.strip()
    db.run("INSERT INTO pings(id,to_user,from_user,from_name,created,loud,message) VALUES(?,?,?,?,?,?,?)", pid, uid, who.user_id, who.name, now, b.loud, text)
    hub.send({"type": "ping", "ping": {"id": pid, "from_name": who.name, "created": now, "loud": int(b.loud), "message": text}}, user_id=uid, kind="device")
    push_ping(pid)
    return {"id": pid}


@app.post("/api/pings/{pid}/stop")
def stop_ping(pid: str, who: Who = Depends(signed_in)):
    """Stops a phone that is ringing, for example once it has been found."""
    p = db.one("SELECT * FROM pings WHERE id=?", pid)
    if not p or who.user_id not in (p["from_user"], p["to_user"]):
        raise HTTPException(404, "No such ping")
    db.run("UPDATE pings SET stopped=?, delivered=COALESCE(delivered,?) WHERE id=?", now_ms(), now_ms(), pid)
    hub.send({"type": "ping_stop", "id": pid}, user_id=p["to_user"], kind="device")
    push_ping(pid)
    return {"ok": True}


class PingReply(BaseModel):
    state: str = Field(pattern="^(delivered|answered)$")


@app.post("/api/pings/{pid}")
def ping_reply(pid: str, b: PingReply, who: Who = Depends(phone)):
    now = now_ms()
    sql = "UPDATE pings SET delivered=COALESCE(delivered,?)" + (", answered=COALESCE(answered,?)" if b.state == "answered" else "")
    args = [now, now] if b.state == "answered" else [now]
    if db.run(sql + " WHERE id=? AND to_user=?", *args, pid, who.user_id).rowcount:
        push_ping(pid)
    return {"ok": True}


# ---------------------------------------------------------------- SOS

class SosIn(BaseModel):
    id: str = Field(pattern="^[0-9a-f-]{16,40}$")  # made by the caller, so retries can't raise two alarms
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    acc: float | None = None
    reason: str = Field("help", pattern="^(help|crash)$")


def push_sos(sid: str, who: Who) -> dict:
    row = db.one("SELECT * FROM sos WHERE id=?", sid)
    for v in hub.viewers():
        if row["user_id"] in visible(v):
            hub.show(v, {"type": "sos", "sos": sos_state(row, v)})
    return sos_state(row, who.user_id)


@app.post("/api/sos")
def raise_sos(b: SosIn, who: Who = Depends(person)):
    if b.lat is None or b.lon is None:  # called from a browser: use where their phone last was
        if last := db.one("SELECT lat,lon,acc FROM points WHERE user_id=? ORDER BY ts DESC LIMIT 1", who.user_id):
            b = SosIn(id=b.id, reason=b.reason, **last)
    with db.tx():
        s = db.one("SELECT id FROM sos WHERE id=? AND user_id=?", b.id, who.user_id) or \
            db.one("SELECT id FROM sos WHERE user_id=? AND ended IS NULL", who.user_id)
        if not s:
            db.run("INSERT INTO sos(id,user_id,started,lat,lon,acc,reason) VALUES(?,?,?,?,?,?,?)", b.id, who.user_id, now_ms(), b.lat, b.lon, b.acc, b.reason)
            for t in db.all("SELECT DISTINCT user_id FROM tokens WHERE kind='device' AND user_id<>?", who.user_id):
                if who.user_id in visible(t["user_id"]):
                    db.run("INSERT INTO sos_receipts(sos_id,user_id) VALUES(?,?)", b.id, t["user_id"])
            log.warning("SOS raised by %s", who.name)
    if not s:
        happened(who.user_id, "sos", now_ms(), value=b.reason)
    return push_sos(s["id"] if s else b.id, who)


class SosReply(BaseModel):
    state: str = Field(pattern="^(delivered|responding)$")


def need_sos(sid: str, who: Who) -> dict:
    s = db.one("SELECT * FROM sos WHERE id=?", sid)
    if not s or s["user_id"] not in visible(who.user_id):
        raise HTTPException(404, "No such alert")
    return s


@app.post("/api/sos/{sid}/reply")
def sos_reply(sid: str, b: SosReply, who: Who = Depends(person)):
    s = need_sos(sid, who)
    if s["user_id"] != who.user_id:
        now = now_ms()
        resp = now if b.state == "responding" else None
        db.run("""INSERT INTO sos_receipts VALUES(?,?,?,?) ON CONFLICT(sos_id,user_id) DO UPDATE SET
                  delivered=COALESCE(delivered,excluded.delivered), responding=COALESCE(responding,excluded.responding)""",
               sid, who.user_id, now, resp)
    return push_sos(sid, who)


@app.post("/api/sos/{sid}/end")
def end_sos(sid: str, who: Who = Depends(person)):
    s = need_sos(sid, who)
    if s["user_id"] != who.user_id and not who.admin:
        raise HTTPException(403, "Only the person who called for help, or an admin, can end this")
    if db.run("UPDATE sos SET ended=?, ended_by=? WHERE id=? AND ended IS NULL", now_ms(), who.name, sid).rowcount:
        happened(s["user_id"], "sos_over", now_ms(), value=who.name)
    return push_sos(sid, who)


# ---------------------------------------------------------------- live socket

RECHECK_S = 120
ALIVE_S = 25
MAX_SOCKETS = 12  # for one sign-in. The oldest makes room, so a page that keeps reconnecting can't pile them up


def live_upload(token: str, text: str) -> dict:
    """The same report as POST /api/points, with the same checks, over the phone's open connection."""
    n = 0
    try:
        m = json.loads(text)
        n = int(m["n"])
        who = resolve(token)  # every time: a phone may have been disconnected since
        if not who or who.kind != "device":
            raise HTTPException(401, "Sign in to continue")
        return {"type": "points", "n": n, "code": 200, "reply": upload(Upload(**m["body"]), who)}
    except HTTPException as e:
        code, detail = e.status_code, e.detail
    except (ValueError, KeyError, TypeError, RecursionError):
        code, detail = 422, "That wasn't accepted"
    except Exception:
        log.exception("A report over a live connection failed")
        code, detail = 500, "The server had a problem with that report"
    return {"type": "points", "n": n, "code": code, "detail": detail}


@app.websocket("/api/ws")
async def ws(sock: WebSocket):
    token, cookie = credentials(sock)
    if token and cookie and urlsplit(sock.headers.get("origin", "")).netloc != sock.headers.get("host"):
        return await sock.close(4403)
    who = await asyncio.to_thread(resolve, token)
    if not who:
        await sock.accept()
        return await sock.close(4401)
    await sock.accept()
    view = who.kind != "device" or sock.query_params.get("view") == "1"
    c = Client(who.user_id, who.kind, who.token, view)
    if not view:  # a phone has one of these; an older one is a connection it lost without us hearing about it
        for old in [o for o in hub.clients if o.token == who.token and not o.view]:
            old.end()
    for old in sorted((o for o in hub.clients if o.token == who.token and o.view), key=lambda o: o.since)[:-MAX_SOCKETS + 1 or None] if view else []:
        old.end()
    hub.clients.add(c)

    async def pump():
        check_at = time.monotonic() + RECHECK_S
        for first in [await asyncio.to_thread(full_state, who.user_id)] if view else await asyncio.to_thread(phone_messages, who.user_id):
            await sock.send_json(first)
        while True:
            try:
                left = max(0.0, check_at - time.monotonic())
                msg = await asyncio.wait_for(c.queue.get(), min(left, ALIVE_S) if view else left)
            except asyncio.TimeoutError:  # an open connection doesn't outlive its sign-in
                if time.monotonic() < check_at:  # proxies close connections that are silent for a minute
                    await sock.send_json({"type": "alive"})
                    continue
                if not await asyncio.to_thread(resolve, token):
                    break
                check_at = time.monotonic() + RECHECK_S
                continue
            if msg is None:
                break
            # Phones only need commands; positions would just wake their radio.
            if view and msg["type"] in ("ping", "ping_stop", "notice", "update"):
                continue  # the phone's command socket handles ringing
            if not view and msg["type"] not in ("points", "ping", "ping_stop", "sos", "state", "notice", "update", "message", "alive", "suggest"):
                continue
            if not view and msg["type"] in ("state", "update", "suggest"):
                for m in await asyncio.to_thread(phone_messages, who.user_id):
                    await sock.send_json(m)
                continue
            await sock.send_json(msg)
        still_valid = await asyncio.to_thread(resolve, token)
        await sock.close(1012 if still_valid else 4401)

    async def drain():
        while (m := await sock.receive())["type"] != "websocket.disconnect":
            text = m.get("text") or ""
            if view or c.queue.full():
                continue
            if text.startswith('{"type":"points"'):  # a report, answered here instead of over a connection of its own
                c.queue.put_nowait(await asyncio.to_thread(live_upload, token, text))
            elif "alive" in text and c.queue.empty():
                c.queue.put_nowait({"type": "alive"})  # a phone asks if we're still there

    tasks = [asyncio.create_task(pump()), asyncio.create_task(drain())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        hub.clients.discard(c)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


# ---------------------------------------------------------------- expected arrivals

def today() -> str:
    return time.strftime("%Y-%m-%d")


def day_start() -> int:
    t = time.localtime()
    return int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1)) * 1000)


def been_there(uid: int, place_id: int) -> bool:
    """At this place now, or at some point today."""
    r = db.one("SELECT state FROM presence WHERE user_id=?", uid)
    st = json.loads(r["state"]) if r else {}
    return place_id in (st.get("at"), (st.get("spot") or {}).get("place_id")) or bool(
        db.one("SELECT 1 FROM events WHERE user_id=? AND place_id=? AND kind IN ('arrive','leave') AND ts>=?", uid, place_id, day_start()))


def check_routines():
    t, day = time.localtime(), today()
    minute_now = t.tm_hour * 60 + t.tm_min
    for r in db.all("""SELECT r.*, u.off_until FROM routines r JOIN users u ON u.id=r.user_id
                       WHERE r.checked<>? AND r.by_min<=? AND r.by_min>?""", day, minute_now, minute_now - 120):
        if str(t.tm_wday) not in r["days"]:
            continue
        db.run("UPDATE routines SET checked=? WHERE id=?", day, r["id"])
        if r["off_until"] >= day or been_there(r["user_id"], r["place_id"]):
            continue
        db.run("UPDATE routines SET missing=? WHERE id=?", day, r["id"])
        happened(r["user_id"], "missing", now_ms(), r["place_id"], value=str(day_start() + r["by_min"] * 60_000))


def turned_up(uid: int, place_id: int, ts: int):
    """They were missing, and now they are there."""
    if db.run("UPDATE routines SET missing='' WHERE user_id=? AND place_id=? AND missing=?", uid, place_id, today()).rowcount:
        happened(uid, "there", ts, place_id)


def grown(who: Who = Depends(signed_in)) -> Who:
    if not is_grown(who.user_id):
        raise HTTPException(403, "Only adults in the family can do this")
    return who


class RoutineIn(BaseModel):
    user_id: int
    place_id: int
    days: list[int] = Field(min_length=1, max_length=7)  # 0 is Monday
    by_min: int = Field(ge=0, le=1439)                   # minutes after midnight, in the server's time zone


@app.get("/api/routines")
def routines(who: Who = Depends(grown)):
    day, seen = today(), visible(who.user_id)
    return [{"id": r["id"], "user_id": r["user_id"], "place_id": r["place_id"], "days": [int(d) for d in r["days"]], "by_min": r["by_min"],
             "mine": who.admin or r["owner"] == who.user_id, "missing": r["missing"] == day}
            for r in db.all("SELECT * FROM routines ORDER BY user_id, by_min") if r["user_id"] in seen]


def routine_row(b: RoutineIn, who: Who):
    need_visible(b.user_id, who)
    if not db.one("SELECT 1 FROM places WHERE id=?", b.place_id):
        raise HTTPException(404, "No such place")
    if any(d not in range(7) for d in b.days):
        raise HTTPException(400, "Choose the days of the week")
    # Set after today's time: it starts tomorrow, not with an alarm.
    t = time.localtime()
    return b.user_id, b.place_id, "".join(map(str, sorted(set(b.days)))), b.by_min, today() if t.tm_hour * 60 + t.tm_min >= b.by_min else ""


@app.post("/api/routines")
def add_routine(b: RoutineIn, who: Who = Depends(grown)):
    return {"id": db.run("INSERT INTO routines(user_id,place_id,days,by_min,checked,owner) VALUES(?,?,?,?,?,?)", *routine_row(b, who), who.user_id).lastrowid}


def need_routine(rid: int, who: Who):
    r = db.one("SELECT owner FROM routines WHERE id=?", rid)
    if not r:
        raise HTTPException(404, "It was already deleted")
    if not who.admin and r["owner"] != who.user_id:
        raise HTTPException(403, "Only an admin or the person who made this can change it")


@app.put("/api/routines/{rid}")
def edit_routine(rid: int, b: RoutineIn, who: Who = Depends(grown)):
    need_routine(rid, who)
    db.run("UPDATE routines SET user_id=?,place_id=?,days=?,by_min=?,checked=?,missing='' WHERE id=?", *routine_row(b, who), rid)
    return {"ok": True}


@app.delete("/api/routines/{rid}")
def delete_routine(rid: int, who: Who = Depends(grown)):
    need_routine(rid, who)
    db.run("DELETE FROM routines WHERE id=?", rid)
    return {"ok": True}


def face_key(u: dict) -> str:
    return digest(f"{u['avatar']}|{u['color']}|{u['name']}")[:12]


class Face(BaseModel):
    png: str = Field(max_length=300_000)


@app.put("/api/people/{uid}/face")
def save_face(uid: int, b: Face, who: Who = Depends(person)):
    """The icon as a picture, drawn by a page or phone, for places that can't draw it themselves, such as Home Assistant."""
    if uid != who.user_id and not who.admin:
        raise HTTPException(403, "You can only change your own icon")
    need_person(uid)
    try:
        png = base64.b64decode(b.png, validate=True)
    except ValueError:
        png = b""
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(400, "That isn't a PNG picture")
    db.run("INSERT OR REPLACE INTO faces VALUES(?,?,?)", uid, face_key(db.one("SELECT avatar,color,name FROM users WHERE id=?", uid)), png)
    push_person(uid)
    return {"ok": True}


@app.get("/api/people/{uid}/face/{key}")
def get_face(uid: int, key: str, who: Who = Depends(signed_in)):
    need_visible(uid, who)
    f = db.one("SELECT png FROM faces WHERE user_id=? AND key=?", uid, key)
    if not f:
        raise HTTPException(404, "No such picture")
    return Response(f["png"], media_type="image/png")


class DayOff(BaseModel):
    until: str = Field(pattern=r"^(\d{4}-\d\d-\d\d|today|)$")  # the last day off; empty ends it


@app.put("/api/people/{uid}/off")
def day_off(uid: int, b: DayOff, who: Who = Depends(grown)):
    """Home sick or on vacation: nobody is told they didn't arrive."""
    need_visible(uid, who)
    until = today() if b.until == "today" else b.until
    db.run("UPDATE users SET off_until=? WHERE id=?", until, uid)
    if until:
        db.run("UPDATE routines SET missing='' WHERE user_id=?", uid)
    push_person(uid)
    return {"until": until}


# ---------------------------------------------------------------- on my way

def open_trip(uid: int) -> dict | None:
    return db.one("SELECT * FROM trips WHERE user_id=? AND ended IS NULL ORDER BY id DESC LIMIT 1", uid)


def trip_state(uid: int, viewer: int | None) -> dict | None:
    t = open_trip(uid)
    if not t:
        return None
    out = {k: t[k] for k in ("id", "started", "eta", "eta_from", "left_m", "name", "place_id", "lat", "lon", "app")}
    if is_friend(viewer) and viewer != uid:  # when, but not where to
        out |= {"name": "", "place_id": None, "lat": None, "lon": None}
    return out


def start_trip(uid: int, name="", place_id=None, lat=None, lon=None, eta=None, left=None, app="", nav_since=None):
    now = now_ms()
    for t in db.all("SELECT * FROM trips WHERE user_id=? AND ended IS NULL", uid):
        end_trip(t, "replaced", quiet=True)
    db.run("""INSERT INTO trips(user_id,started,name,place_id,lat,lon,eta,eta_from,left_m,app,nav_since,seen) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
           uid, now, name, place_id, lat, lon, eta, "navigation" if nav_since else "estimate", left, app, nav_since, now)
    happened(uid, "trip", now, place_id, value=str(eta) if eta else None, note=name or None)


def end_trip(t: dict, how: str, quiet=False, place_id: int | None = None, ts: int | None = None):
    if not db.run("UPDATE trips SET ended=?, how=? WHERE id=? AND ended IS NULL", now_ms(), how, t["id"]).rowcount or quiet:
        return
    if how == "arrived":
        happened(t["user_id"], "trip_end", ts or now_ms(), place_id or t["place_id"], note=t["name"] or None)
    push_person(t["user_id"])


def estimated(uid: int, lat: float, lon: float) -> tuple[int | None, int | None]:
    now = now_ms()
    recent = load_fixes(uid, now - 900_000, now + DAY, db.config().max_accuracy_m)
    if not recent:
        last = db.one("SELECT ts,lat,lon FROM points WHERE user_id=? ORDER BY ts DESC LIMIT 1", uid)
        recent = [Fix(last["ts"], last["lat"], last["lon"])] if last else []
    return estimate(recent[-1].lat, recent[-1].lon, lat, lon, recent, now) if recent else (None, None)


def update_trip(uid: int, nav: Navigation | None, news: list):
    """After each upload: start trip mode when navigation starts, keep the arrival time current, and notice the arrival."""
    t, now = open_trip(uid), now_ms()
    if nav and nav.eta and not now - 3_600_000 < nav.eta < now + 3 * DAY:
        nav.eta = None  # misread
    if nav and not t:
        if not db.one("SELECT 1 FROM trips WHERE user_id=? AND nav_since=?", uid, nav.since) and nav.eta:  # else ended by hand, or no time known yet
            start_trip(uid, nav.to.strip(), eta=nav.eta, left=nav.left_m, app=nav.app, nav_since=nav.since)
        return
    if not t:
        return
    here = db.one("SELECT ts,lat,lon FROM points WHERE user_id=? ORDER BY ts DESC LIMIT 1", uid)
    arrived = next((x for x in news if x[0] == "arrive" and (x[1] == t["place_id"] or (t["lat"] is None and (t["left_m"] or 0) < 1000))), None)
    if arrived:
        return end_trip(t, "arrived", place_id=arrived[1], ts=arrived[2])
    if t["lat"] is not None and here and here["ts"] > t["started"]:
        p = db.one("SELECT radius FROM places WHERE id=?", t["place_id"]) if t["place_id"] else None
        if distance_m(here["lat"], here["lon"], t["lat"], t["lon"]) <= max(ARRIVED_M, p["radius"] if p else 0):
            return end_trip(t, "arrived")
    if nav and nav.eta:
        db.run("UPDATE trips SET eta=?, eta_from='navigation', left_m=?, app=?, nav_since=?, seen=? WHERE id=?", nav.eta, nav.left_m, nav.app, nav.since, now, t["id"])
    elif t["lat"] is not None:
        eta, left = estimated(uid, t["lat"], t["lon"])
        db.run("UPDATE trips SET eta=?, eta_from='estimate', left_m=?, seen=? WHERE id=?", eta, left, now, t["id"])
    elif not nav:  # navigation was closed, and only it knew where they were going
        near = (t["left_m"] is not None and t["left_m"] < 800) or (t["left_m"] is None and t["eta"] and t["eta"] - now < 180_000)
        end_trip(t, "arrived" if near else "stopped")


class TripIn(BaseModel):
    place_id: int | None = None
    name: str = Field("", max_length=80)
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)


@app.post("/api/trip")
def on_my_way(b: TripIn, who: Who = Depends(person)):
    if b.place_id is not None:
        p = next((p for p in places_for(who.user_id) if p.id == b.place_id), None)
        if not p:
            raise HTTPException(404, "No such place")
        name, lat, lon = p.name, p.lat, p.lon
    elif b.lat is not None and b.lon is not None:
        name, lat, lon = b.name.strip(), b.lat, b.lon
    else:
        raise HTTPException(400, "Choose where you're going")
    eta, left = estimated(who.user_id, lat, lon)
    start_trip(who.user_id, name, b.place_id, lat, lon, eta, left)
    push_person(who.user_id)
    return trip_state(who.user_id, who.user_id)


@app.post("/api/trip/end")
def stop_trip(who: Who = Depends(person)):
    if t := open_trip(who.user_id):
        end_trip(t, "ended")
    return {"ok": True}


# ---------------------------------------------------------------- check in, messages

class CheckIn(BaseModel):
    message: str = Field("", max_length=140)


@app.post("/api/checkin")
def check_in(b: CheckIn, who: Who = Depends(person)):
    """"I'm here and I'm OK", to everyone who can see this person."""
    throttle(f"checkin:{who.user_id}", limit=10, window=60)
    spot = (person_state(who.user_id, viewer=who.user_id) or {}).get("spot") or {}
    happened(who.user_id, "checkin", now_ms(), spot.get("place_id"), note=b.message.strip() or None)
    return {"ok": True}


class MessageIn(BaseModel):
    to: int | None = None  # nobody = the whole family
    text: str = Field(min_length=1, max_length=500)


def message_state(m: dict) -> dict:
    return m | {"read": [r["user_id"] for r in db.all("SELECT user_id FROM message_receipts WHERE message_id=? AND read IS NOT NULL", m["id"])]}


def unread(uid: int | None) -> int:
    return db.one("SELECT COUNT(*) n FROM message_receipts WHERE user_id=? AND read IS NULL", uid)["n"] if uid is not None else 0


def push_message(mid: int):
    m = message_state(db.one("SELECT * FROM messages WHERE id=?", mid))
    for v in {m["from_user"], *(r["user_id"] for r in db.all("SELECT user_id FROM message_receipts WHERE message_id=?", mid))} - {None}:
        hub.show(v, {"type": "message", "message": m, "unread": unread(v)})


@app.post("/api/messages")
def send_message(b: MessageIn, who: Who = Depends(signed_in)):
    text = b.text.strip()
    if not text:
        raise HTTPException(400, "Write something first")
    throttle(f"message:{who.token}", limit=30, window=60)
    if b.to is not None:
        need_visible(b.to, who)
        if b.to == who.user_id:
            raise HTTPException(400, "That's you")
        to = [b.to]
    elif who.friend:
        raise HTTPException(400, "Choose who to send it to")
    else:
        to = [u["id"] for u in db.all("SELECT id FROM users WHERE role='family'") if u["id"] != who.user_id]
    if not to:
        raise HTTPException(409, "There is nobody else in the family yet")
    with db.tx():
        mid = db.run("INSERT INTO messages(ts,from_user,from_name,to_user,text) VALUES(?,?,?,?,?)", now_ms(), who.user_id, who.name, b.to, text).lastrowid
        for u in to:
            db.run("INSERT INTO message_receipts(message_id,user_id) VALUES(?,?)", mid, u)
    push_message(mid)
    return message_state(db.one("SELECT * FROM messages WHERE id=?", mid))


@app.get("/api/messages")
def read_messages(before: int | None = None, who: Who = Depends(person)):
    rows = db.all("""SELECT * FROM messages m WHERE m.id<? AND (m.from_user=? OR EXISTS(SELECT 1 FROM message_receipts r WHERE r.message_id=m.id AND r.user_id=?))
                     ORDER BY m.id DESC LIMIT 60""", before or 2**62, who.user_id, who.user_id)
    return [message_state(m) for m in reversed(rows)]


class GotMessages(BaseModel):
    ids: list[int] = Field(max_length=200)
    read: bool = False


@app.post("/api/messages/seen")
def messages_seen(b: GotMessages, who: Who = Depends(person)):
    now = now_ms()
    for i in b.ids:
        if db.run("UPDATE message_receipts SET delivered=COALESCE(delivered,?)" + (", read=?" if b.read else "") + " WHERE message_id=? AND user_id=? AND read IS NULL",
                  now, *([now] if b.read else []), i, who.user_id).rowcount and b.read:
            push_message(i)
    return {"unread": unread(who.user_id)}


# ---------------------------------------------------------------- alerts and activity

@app.get("/api/activity")
def activity(before: int | None = None, who: Who = Depends(signed_in)):
    seen, out = visible(who.user_id), []
    for e in db.all("SELECT * FROM events WHERE ts<? ORDER BY ts DESC, id DESC LIMIT 400", before or now_ms() + DAY):
        if e["user_id"] in seen and (shown := may_know(e, who.user_id)):
            out.append(shown)
            if len(out) == 60:
                break
    return out


class Seen(BaseModel):
    ids: list[int] = Field(max_length=100)


@app.post("/api/notices/seen")
def notices_seen(b: Seen, who: Who = Depends(phone)):
    for i in b.ids:
        db.run("UPDATE notices SET delivered=? WHERE event_id=? AND to_user=? AND delivered IS NULL", now_ms(), i, who.user_id)
    return {"ok": True}


@app.get("/api/alerts")
def my_alerts(who: Who = Depends(person)):
    u = db.one("SELECT prefs,role,number FROM users WHERE id=?", who.user_id)
    usual = u["role"] == "family"
    me = {"id": who.user_id, "role": u["role"], "prefs": "{}"}  # the choices, even while all of them are switched off
    return {"watches": [w for t in sorted(visible(who.user_id) - {who.user_id}) for p in places_for(who.user_id)
                        if (w := {"target": t, "place_id": p.id} | place_alerts(me, t, p.id))["arrive"] or w["leave"]],
            # What an admin turned off for this person can't be turned on here.
            "closed": [{"target": t, "place_id": p.id} | c for t in sorted(visible(who.user_id) - {who.user_id}) for p in places_for(who.user_id) if p.alerts and not is_home(p.id)
                       if any((c := {k: told(t, who.user_id, k, p.id) == 0 for k in PLACE_EVENTS}).values())],
            "prefs": dict.fromkeys(PREFS, usual) | json.loads(u["prefs"]), "number": u["number"]}


class Prefs(BaseModel):
    places: bool | None = None
    battery: bool | None = None
    quiet: bool | None = None
    routines: bool | None = None
    checkins: bool | None = None
    trips: bool | None = None
    speed: bool | None = None
    number: str | None = PhoneNumber


@app.put("/api/alerts")
def set_alerts(b: Prefs, who: Who = Depends(person)):
    old = json.loads(db.one("SELECT prefs FROM users WHERE id=?", who.user_id)["prefs"])
    db.run("UPDATE users SET prefs=? WHERE id=?", json.dumps(old | b.model_dump(include=set(PREFS), exclude_none=True)), who.user_id)
    if b.number is not None:
        db.run("UPDATE users SET number=? WHERE id=?", b.number.strip(), who.user_id)
    return {"ok": True}


class Watch(BaseModel):
    target: int
    arrive: bool = False
    leave: bool = False


@app.put("/api/places/{pid}/alerts")
def watch_place(pid: int, b: list[Watch], who: Who = Depends(person)):
    """Tell me when these people come or go here. Everyone sets their own."""
    if pid not in {p.id for p in places_for(who.user_id)}:
        raise HTTPException(404, "No such place")
    seen = visible(who.user_id) - {who.user_id}
    with db.tx():
        db.run("DELETE FROM watches WHERE viewer=? AND place_id=?", who.user_id, pid)
        for w in b[:200]:
            if w.target in seen:  # a "no" is kept too, or the usual yes would come back
                db.run("INSERT OR REPLACE INTO watches VALUES(?,?,?,?,?)", who.user_id, w.target, pid, w.arrive, w.leave)
    return {"ok": True}


# ---------------------------------------------------------------- driving

DRIVE_MPS = 6.7  # 15 mph: faster than running or cycling through town


@app.get("/api/people/{uid}/driving")
def driving(uid: int, days: int = 7, who: Who = Depends(signed_in)):
    need_visible(uid, who)
    cfg, now = db.config(), now_ms()
    if who.friend or is_friend(uid):
        raise HTTPException(404, "Driving reports are only for family")
    if not cfg.driving_reports:
        raise HTTPException(404, "Driving reports are turned off on this server")
    start = now - max(1, min(days, 30)) * DAY
    fixes = load_fixes(uid, start, now, cfg.max_accuracy_m)
    extra = db.all("SELECT ts,kind,value FROM drive_events WHERE user_id=? AND ts>=? ORDER BY ts", uid, start)
    pl = {p.id: p.name for p in places_for(who.user_id)}
    segs, trips = timeline(fixes, places(), cfg.stay_radius_m, cfg.min_stay_s * 1000), []
    for i, s in enumerate(segs):
        if s["kind"] != "trip" or (s["max_speed"] or 0) < DRIVE_MPS * 1.5 or s["distance_m"] < 800:
            continue
        mine = [e for e in extra if s["start"] - 30_000 <= e["ts"] <= s["end"] + 30_000]
        around = [segs[j]["place_id"] if 0 <= j < len(segs) and segs[j]["kind"] == "stay" else None for j in (i - 1, i + 1)]
        trips.append({"start": s["start"], "end": s["end"], "distance_m": s["distance_m"], "max_speed": s["max_speed"],
                      "from": pl.get(around[0]), "to": pl.get(around[1]), "brakes": sum(e["kind"] == "brake" for e in mine),
                      "accels": sum(e["kind"] == "accel" for e in mine), "phone_s": round(sum(e["value"] for e in mine if e["kind"] == "phone"))})
    total = lambda k: sum(t[k] for t in trips)
    return {"trips": trips[::-1], "distance_m": total("distance_m"), "minutes": round(sum(t["end"] - t["start"] for t in trips) / 60_000),
            "max_speed": max((t["max_speed"] for t in trips), default=0), "brakes": total("brakes"), "accels": total("accels"), "phone_s": total("phone_s")}


# ---------------------------------------------------------------- backups

@app.get("/api/backups")
def backups(who: Who = Depends(admin)):
    return backup.listing()


@app.post("/api/backups")
def backup_now(who: Who = Depends(admin)):
    throttle("backup", limit=6, window=600)
    return {"name": backup.make(db.config().backup_keep, by_hand=True)}


@app.get("/api/backups/{name}")
def backup_download(name: str, request: Request, who: Who = Depends(admin)):
    if name not in {b["name"] for b in backup.listing()}:
        raise HTTPException(404, "No such backup")
    note(request, "backup", who.user_id, name)
    return FileResponse(settings.BACKUP_DIR / name, media_type="application/gzip", filename=name)


# ---------------------------------------------------------------- admin settings inside the phone app

class Unlock(BaseModel):
    password: str = Field(max_length=200)


@app.post("/api/unlock")
def unlock(b: Unlock, request: Request, who: Who = Depends(phone)):
    """An admin's phone gets admin rights for half an hour, and only with the password. The phone itself is the second step."""
    need_https(request)
    throttle(f"unlock:{who.user_id}")
    u = db.one("SELECT admin,pw_hash FROM users WHERE id=?", who.user_id)
    if not u["admin"]:
        raise HTTPException(403, "Only an admin can change the server's settings")
    if not check_password(b.password, u["pw_hash"]):
        note(request, "wrong", who.user_id, "in the app")
        raise HTTPException(403, "That password is wrong")
    note(request, "unlocked", who.user_id)
    return {"token": db.new_token("web", who.user_id, "Settings in the app", 30 * 60_000, client_ip(request)), "minutes": 30}


# ---------------------------------------------------------------- map tiles



@app.get("/tiles/{z}/{x}/{y}.png")
async def tile(z: int, x: int, y: int, request: Request, who: Who = Depends(signed_in)):
    return await layer_tile("street", z, x, y, request, who)


@app.get("/tiles/{layer}/{z}/{x}/{y}.png")
async def layer_tile(layer: str, z: int, x: int, y: int, request: Request, who: Who = Depends(signed_in)):
    """street, photo or hybrid. The map providers see your server, never your family's phones."""
    if layer not in maps.LAYERS or not (0 <= z <= 19 and 0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(404)
    try:
        body, kind, good = await maps.square(request.app.state.http, await asyncio.to_thread(map_sources), layer, z, x, y)
    except (maps.NoPicture, OSError):
        raise HTTPException(502, "The map provider did not answer")
    return Response(body, media_type=kind, headers={"Cache-Control": f"private, max-age={604800 if good else 60}", "X-Tile": "final" if good else "draft"})


class MapsIn(BaseModel):
    street: str = Field("", max_length=400)         # empty = the usual one
    street_credit: str = Field("", max_length=200)
    photo: str = Field("", max_length=400)
    photo_credit: str = Field("", max_length=200)


@app.get("/api/maps")
def get_maps(who: Who = Depends(admin)):
    own = db.one("SELECT value FROM kv WHERE key='maps'")
    return {"own": json.loads(own["value"]) if own else {}, "now": map_sources()}


@app.put("/api/maps")
async def set_maps(b: MapsIn, request: Request, who: Who = Depends(admin)):
    """Tried first with one square, so a typing mistake can't leave everyone with an empty map."""
    own = {k: v.strip() for k, v in b.model_dump().items() if v.strip()}
    try:
        for k in ("street", "photo"):
            if own.get(k) and own[k] != maps.USGS:
                own[k] = maps.check_url(own[k])
                await maps.fetch(request.app.state.http, own[k].replace("{z}", "12").replace("{x}", "1088").replace("{y}", "1639"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except maps.NoPicture as e:
        raise HTTPException(400, f"That address didn't return a map picture ({e}). Nothing was changed.")

    def save():
        db.run("INSERT OR REPLACE INTO kv VALUES('maps',?)", json.dumps(own)) if own else db.run("DELETE FROM kv WHERE key='maps'")
        push_state()
    await asyncio.to_thread(save)
    return {"ok": True}


# ---------------------------------------------------------------- pages

@app.get("/download/pring.apk")
def apk():
    if not settings.APK_PATH.is_file():
        raise HTTPException(404, "The app hasn't been built yet. Run: docker compose run --rm apk")
    return FileResponse(settings.APK_PATH, media_type="application/vnd.android.package-archive", filename="pring.apk")


@app.get("/")
@app.get("/manage")
@app.get("/pair")
def page():
    return HTMLResponse((STATIC / "index.html").read_text("utf-8").replace("{{name}}", settings.APP_NAME))


app.mount("/static", StaticFiles(directory=STATIC), name="static")
