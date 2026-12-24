import asyncio
import base64
import binascii
import hashlib
import json
import logging
import re
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx
import segno
from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import VERSION, settings
from .db import AVATARS, COLORS, DB, check_password, digest, guess_icon, hash_password, now_ms
from .hub import Client, Hub
from .settings import Config
from .tracking import Fix, Place, StayTracker, distance_m, locate, timeline

log = logging.getLogger("pring")
STATIC = Path(__file__).parent.parent / "static"
DAY = 86_400_000
SESSION_MS = 90 * DAY
PAIR_MS = 30 * 60_000
PING_TTL_MS = 10 * 60_000

db: DB
hub = Hub()


# ---------------------------------------------------------------- lifecycle

def cleanup():
    cfg, now = db.config(), now_ms()
    db.run("DELETE FROM points WHERE ts < ?", now - cfg.retention_days * DAY)
    db.run("DELETE FROM pings WHERE created < ?", now - cfg.retention_days * DAY)
    db.run("DELETE FROM pair_codes WHERE expires < ?", now)
    db.run("DELETE FROM tokens WHERE expires < ?", now)
    old = time.time() - settings.TILE_CACHE_DAYS * 2 * 86400
    for f in (settings.DATA_DIR / "tiles").glob("*/*/*"):
        with suppress(OSError):
            if f.stat().st_mtime < old:
                f.unlink()


async def janitor():
    while True:
        try:
            await asyncio.to_thread(cleanup)
        except Exception:
            log.exception("Cleanup failed; will retry in an hour")
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global db
    db = DB()
    hub.loop = asyncio.get_running_loop()
    if not db.one("SELECT 1 FROM users"):
        r = db.one("SELECT value FROM kv WHERE key='setup_code'")
        code = r["value"] if r else new_code()
        db.run("INSERT OR REPLACE INTO kv VALUES('setup_code',?)", code)
        print(f"\n{'=' * 56}\n  {settings.APP_NAME} is ready to set up.\n  Setup code: {code}\n{'=' * 56}\n", flush=True)
    app.state.http = httpx.AsyncClient(
        timeout=15, follow_redirects=True,
        headers={"User-Agent": f"Pring/{VERSION} (self-hosted; +https://github.com/gigabytegrove/pring-location)"})
    task = asyncio.create_task(janitor())
    yield
    task.cancel()
    await app.state.http.aclose()


app = FastAPI(title=settings.APP_NAME, version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    if re.fullmatch(r"/api/people/\d+/photo/\w+", request.url.path) and r.status_code == 200:
        r.headers["Cache-Control"] = "private, max-age=31536000, immutable"  # a new photo gets a new address
    elif request.url.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    elif "Cache-Control" not in r.headers:
        r.headers["Cache-Control"] = "no-cache"
    return r


# ---------------------------------------------------------------- auth

class Who(BaseModel):
    user_id: int | None
    name: str
    kind: str       # web (password login), app (the phone's built-in map), device (the phone), ha
    admin: bool
    token: str


def resolve(token: str | None) -> Who | None:
    if not token:
        return None
    h, now = digest(token), now_ms()
    t = db.one("""SELECT t.*, u.name, u.admin FROM tokens t LEFT JOIN users u ON u.id=t.user_id
                  WHERE t.hash=? AND (t.expires IS NULL OR t.expires>?)""", h, now)
    if not t:
        return None
    if now - t["last_used"] > 60_000:
        db.run("UPDATE tokens SET last_used=? WHERE hash=?", now, h)
    # Admin rights need a password login: a lost phone can't change the server.
    return Who(user_id=t["user_id"], name=t["name"] or t["label"] or "Home Assistant", kind=t["kind"],
               admin=bool(t["admin"]) and t["kind"] == "web", token=h)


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


def person(who: Who = Depends(signed_in)) -> Who:
    if who.user_id is None:
        raise HTTPException(403, "This needs a person's account")
    return who


def phone(who: Who = Depends(signed_in)) -> Who:
    if who.kind != "device":
        raise HTTPException(403, "This needs a connected phone")
    return who


attempts: dict[str, deque] = defaultdict(deque)


def throttle(*keys: str, limit=10, window=300):
    now = time.monotonic()
    if len(attempts) > 5000:
        attempts.clear()
    for k in keys:
        q = attempts[k]
        while q and q[0] < now - window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Too many attempts. Wait five minutes and try again.")
        q.append(now)


def client_ip(r: Request) -> str:
    return r.client.host if r.client else "?"


def new_code() -> str:
    a = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(a) for _ in range(12))
    return "-".join(raw[i:i + 4] for i in (0, 4, 8))


def tidy_code(code: str) -> str:
    raw = re.sub(r"[^A-Z0-9]", "", code.upper())
    return "-".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def start_session(request: Request, response: Response, user_id: int, kind="web"):
    t = db.new_token(kind, user_id, "Browser", SESSION_MS)
    response.set_cookie("pring", t, max_age=SESSION_MS // 1000, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", path="/")
    return t


# ---------------------------------------------------------------- state

def places() -> list[Place]:
    return [Place(**p) for p in db.all("SELECT * FROM places ORDER BY name COLLATE NOCASE")]


def load_fixes(uid: int, start: int, end: int, max_acc: float) -> list[Fix]:
    with db.lock:
        rows = db.c.execute(
            "SELECT ts,lat,lon,COALESCE(acc,0),speed FROM points WHERE user_id=? AND ts BETWEEN ? AND ? "
            "AND COALESCE(acc,0)<=? ORDER BY ts", (uid, start, end, max_acc)).fetchall()
    return [Fix(*r) for r in rows]


def person_state(uid: int, cfg: Config | None = None) -> dict | None:
    cfg = cfg or db.config()
    u = db.one("SELECT id,name,color,avatar FROM users WHERE id=?", uid)
    if not u:
        return None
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
        name = db.one("SELECT name FROM places WHERE id=?", sp["place_id"]) if sp["place_id"] else None
        if name:
            spot = {"kind": "place", "place_id": sp["place_id"], "name": name["name"], "since": sp["start"]}
        elif sp["end"] - sp["start"] >= cfg.min_stay_s * 1000:
            spot = {"kind": "stop", "place_id": None, "name": None, "since": sp["start"]}
        else:
            spot = {"kind": "moving", "place_id": None, "name": None, "since": s.get("left_at") or sp["start"]}
    paired = db.one("SELECT 1 FROM tokens WHERE kind='device' AND user_id=?", uid) is not None
    return u | {"fix": fix, "spot": spot, "paired": paired, "battery": ph.get("battery"),
                "charging": bool(ph.get("charging")), "gps": ph.get("gps"), "last_seen": ph.get("last_seen"),
                "phone": ph.get("model"), "app_version": ph.get("app_version")}


def sos_state(row: dict) -> dict:
    u = db.one("SELECT name FROM users WHERE id=?", row["user_id"])
    rec = db.all("""SELECT r.user_id, u.name, r.delivered, r.responding FROM sos_receipts r
                    JOIN users u ON u.id=r.user_id WHERE sos_id=? ORDER BY u.name""", row["id"])
    return row | {"name": u["name"] if u else "?", "people": rec}


def active_sos() -> list[dict]:
    return [sos_state(r) for r in db.all("SELECT * FROM sos WHERE ended IS NULL ORDER BY started")]


def public_config(cfg: Config) -> dict:
    return cfg.model_dump() | {"tile_attribution": settings.TILE_ATTRIBUTION, "app_name": settings.APP_NAME,
                               "public_url": settings.PUBLIC_URL or None,
                               "place_search": settings.GEOCODER_URL.lower() != "off"}


def full_state() -> dict:
    cfg = db.config()
    return {"type": "state", "now": now_ms(), "version": VERSION, "config": public_config(cfg),
            "people": [person_state(u["id"], cfg) for u in db.all("SELECT id FROM users ORDER BY id")],
            "places": [vars(p) for p in places()], "sos": active_sos()}


def apk_info() -> dict | None:
    """What the app builder wrote next to the APK. Phones compare it with the version they run."""
    try:
        d = json.loads(settings.APK_PATH.with_suffix(".json").read_text())
        # Mid-build the two files can disagree for a moment; offer nothing until they match.
        return {k: d[k] for k in ("code", "name", "sha256", "size")} if settings.APK_PATH.stat().st_size == d["size"] else None
    except (OSError, ValueError, KeyError):
        return None


def phone_sync(uid: int) -> dict:
    """Everything a phone must know. Sent on every upload too, so a dropped socket loses nothing."""
    return {"config": public_config(db.config()), "sos": active_sos(), "app": apk_info(),
            "pings": db.all("SELECT id,from_name,created FROM pings WHERE to_user=? AND delivered IS NULL AND created>?",
                            uid, now_ms() - PING_TTL_MS)}


def push_person(uid: int):
    if p := person_state(uid):
        hub.send({"type": "person", "person": p})


def push_state():
    hub.send(full_state())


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
            save_presence(u["id"], t, left, fixes[-1].ts)


def left_at(closed, cfg: Config, prev):
    for s in closed:
        if s.place_id is not None or s.end - s.start >= cfg.min_stay_s * 1000:
            prev = s.end
    return prev


def save_presence(uid, tracker: StayTracker, left, last_ts):
    db.run("INSERT OR REPLACE INTO presence VALUES(?,?)", uid,
           json.dumps(tracker.dump() | {"left_at": left, "last_ts": last_ts}))


# ---------------------------------------------------------------- setup, login, pairing

Name = Field(min_length=1, max_length=40)
Username = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9._@-]+$")
Avatar = Field(None, pattern=r"^[a-z]{2,12}(-[0-9a-z]{1,16})?$")
Password = Field(min_length=10, max_length=200)


class Setup(BaseModel):
    code: str = Field(max_length=40)
    name: str = Name
    username: str = Username
    password: str = Password


class Login(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)


@app.get("/healthz")
def healthz():
    db.one("SELECT 1")
    return {"ok": True}


@app.get("/api/info")
def info():
    return {"app": "pring", "name": settings.APP_NAME, "version": VERSION,
            "needs_setup": not db.one("SELECT 1 FROM users"), "apk": settings.APK_PATH.is_file()}


@app.post("/api/setup")
def setup(b: Setup, request: Request, response: Response):
    throttle("setup")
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
    start_session(request, response, uid)
    return {"ok": True}


@app.post("/api/login")
def login(b: Login, request: Request, response: Response):
    throttle("ip:" + client_ip(request), "user:" + b.username.lower())
    u = db.one("SELECT * FROM users WHERE username=?", b.username)
    if not check_password(b.password, u["pw_hash"] if u else None):
        raise HTTPException(401, "Wrong username or password")
    attempts.pop("user:" + b.username.lower(), None)
    start_session(request, response, u["id"])
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response, who: Who = Depends(signed_in)):
    revoke(who.token)
    response.delete_cookie("pring", path="/")
    return {"ok": True}


def revoke(token_hash: str):
    db.run("DELETE FROM tokens WHERE hash=?", token_hash)
    hub.send(None, token=token_hash)


@app.get("/api/me")
def me(who: Who = Depends(signed_in)):
    u = db.one("SELECT username FROM users WHERE id=?", who.user_id) if who.user_id else None
    return {"id": who.user_id, "name": who.name, "kind": who.kind, "admin": who.admin,
            "username": u and u["username"]}


class PasswordChange(BaseModel):
    current: str = Field(max_length=200)
    new: str = Password


@app.post("/api/me/password")
def change_password(b: PasswordChange, who: Who = Depends(person)):
    throttle(f"pw:{who.user_id}")
    if who.kind != "web":
        raise HTTPException(403, "Sign in with your password first")
    u = db.one("SELECT pw_hash FROM users WHERE id=?", who.user_id)
    if not check_password(b.current, u["pw_hash"]):
        raise HTTPException(403, "Your current password is wrong")
    db.run("UPDATE users SET pw_hash=? WHERE id=?", hash_password(b.new), who.user_id)
    for t in db.all("SELECT hash FROM tokens WHERE user_id=? AND kind='web' AND hash<>?", who.user_id, who.token):
        revoke(t["hash"])
    return {"ok": True}


class Look(BaseModel):
    avatar: str = Field(pattern=r"^[a-z]{2,12}(-[0-9a-z]{1,16})?$")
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
    p = db.one("SELECT jpeg FROM photos WHERE user_id=? AND version=?", uid, version)
    if not p:
        raise HTTPException(404, "No such photo")
    return Response(p["jpeg"], media_type="image/jpeg")


class CodeRequest(BaseModel):
    origin: str = Field(pattern=r"^https?://[^\s/]+$", max_length=255)


def make_code(kind: str, uid: int | None) -> str:
    code = new_code()
    db.run("INSERT INTO pair_codes VALUES(?,?,?,?)", digest(code), kind, uid, now_ms() + PAIR_MS)
    return code


@app.post("/api/people/{uid}/pair-code")
def pair_code(uid: int, b: CodeRequest, who: Who = Depends(signed_in)):
    if not (who.admin or (who.kind == "web" and who.user_id == uid)):
        raise HTTPException(403, "You can only connect your own phone")
    need_person(uid)
    code, server = make_code("device", uid), settings.PUBLIC_URL or b.origin
    link = f"{server}/pair#{code}"
    return {"code": code, "server": server, "link": link, "minutes": PAIR_MS // 60_000,
            "app_link": "pring://pair?" + urlencode({"server": server, "code": code}),
            "qr": segno.make(link, error="m").svg_data_uri(scale=6, border=2, dark="#24305E")}


@app.post("/api/ha/pair-code")
def ha_code(b: CodeRequest, who: Who = Depends(admin)):
    return {"code": make_code("ha", None), "server": settings.PUBLIC_URL or b.origin, "minutes": PAIR_MS // 60_000}


class Pair(BaseModel):
    code: str = Field(max_length=40)
    kind: str = Field(pattern="^(device|ha)$")
    label: str = Field("", max_length=80)
    app_version: str = Field("", max_length=20)


@app.post("/api/pair")
def pair(b: Pair, request: Request):
    throttle("pair:" + client_ip(request), limit=20)
    with db.tx():
        h = digest(tidy_code(b.code))
        c = db.one("SELECT * FROM pair_codes WHERE hash=? AND kind=? AND expires>?", h, b.kind, now_ms())
        if not c:
            raise HTTPException(403, "That code is wrong or has expired. Make a new one and try again.")
        db.run("DELETE FROM pair_codes WHERE hash=?", h)
        if b.kind == "ha":
            return {"token": db.new_token("ha", None, b.label or "Home Assistant"), "name": settings.APP_NAME}
        # One phone per person: a new phone takes over from the old one.
        for t in db.all("SELECT hash FROM tokens WHERE user_id=? AND kind IN ('device','app')", c["user_id"]):
            revoke(t["hash"])
        token = db.new_token("device", c["user_id"], b.label)
        db.run("INSERT INTO phones(user_id,model,app_version) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET "
               "model=excluded.model, app_version=excluded.app_version, gps=NULL", c["user_id"], b.label, b.app_version)
        u = db.one("SELECT name FROM users WHERE id=?", c["user_id"])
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


class Upload(BaseModel):
    points: list[Point] = Field(max_length=500)
    battery: int | None = Field(None, ge=0, le=100)
    charging: bool = False
    gps: str = Field("ok", pattern="^(ok|searching|off|no_permission)$")
    app_version: str = Field("", max_length=20)


@app.post("/api/points")
def upload(b: Upload, who: Who = Depends(phone)):
    uid, now, cfg = who.user_id, now_ms(), db.config()
    pts = sorted((p for p in b.points if now - cfg.retention_days * DAY < p.ts < now + 120_000), key=lambda p: p.ts)
    with db.tx():
        for p in pts:
            db.run("INSERT OR IGNORE INTO points VALUES(?,?,?,?,?,?,?,?,?)", uid, p.ts, p.lat, p.lon, p.acc,
                   p.alt, p.speed, p.bearing, p.battery)
        r = db.one("SELECT state FROM presence WHERE user_id=?", uid)
        st = json.loads(r["state"]) if r else {}
        fresh = [p for p in pts if p.ts > st.get("last_ts", 0) and (p.acc or 0) <= cfg.max_accuracy_m]
        if fresh:
            t, left = StayTracker.load(places(), cfg.stay_radius_m, st), st.get("left_at")
            for p in fresh:
                left = left_at(t.feed(Fix(p.ts, p.lat, p.lon, p.acc or 0, p.speed)), cfg, left)
            save_presence(uid, t, left, fresh[-1].ts)
        db.run("""INSERT INTO phones(user_id,battery,charging,gps,last_seen,app_version) VALUES(?,?,?,?,?,?)
                  ON CONFLICT(user_id) DO UPDATE SET battery=excluded.battery, charging=excluded.charging,
                  gps=excluded.gps, last_seen=excluded.last_seen, app_version=excluded.app_version""",
               uid, b.battery, b.charging, b.gps, now, b.app_version)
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
    return full_state()


@app.get("/api/people/{uid}/history")
def history(uid: int, start: int, end: int, who: Who = Depends(signed_in)):
    need_person(uid)
    if not 0 < end - start <= 7 * DAY:
        raise HTTPException(400, "Choose a range of up to 7 days")
    cfg = db.config()
    # Look back a day so a stay that began before the range keeps its real start and duration.
    fixes = load_fixes(uid, start - DAY, end, cfg.max_accuracy_m)
    segs = [s for s in timeline(fixes, places(), cfg.stay_radius_m, cfg.min_stay_s * 1000) if s["end"] >= start]
    p = person_state(uid, cfg)
    if segs and segs[-1]["kind"] == "stay" and p["fix"] and p["fix"]["ts"] - segs[-1]["end"] < 120_000:
        segs[-1]["ongoing"] = True
        if p["spot"] and p["spot"]["kind"] != "moving" and p["spot"]["place_id"] == segs[-1]["place_id"]:
            segs[-1]["start"] = min(segs[-1]["start"], p["spot"]["since"])
    return {"points": [[f.ts, round(f.lat, 6), round(f.lon, 6), round(f.acc), f.speed] for f in fixes if f.ts >= start],
            "segments": segs}


@app.get("/api/people/{uid}/at")
def at(uid: int, ts: int, who: Who = Depends(signed_in)):
    """Where someone was at one moment, and which stay or trip that moment belongs to."""
    need_person(uid)
    cfg = db.config()
    fixes = load_fixes(uid, ts - DAY, ts + DAY, cfg.max_accuracy_m)
    hit = locate(fixes, ts)
    if not hit:
        raise HTTPException(404, "There is no location from the day before that time")
    segs = timeline(fixes, places(), cfg.stay_radius_m, cfg.min_stay_s * 1000)
    return hit | {"segment": next((s for s in reversed(segs) if s["start"] <= ts <= s["end"]), None)}


class PersonIn(BaseModel):
    name: str = Name
    color: str = Field(COLORS[0], pattern="^#[0-9A-Fa-f]{6}$")
    username: str | None = Field(None, min_length=2, max_length=40, pattern=r"^[A-Za-z0-9._@-]+$")
    password: str | None = Field(None, min_length=10, max_length=200)
    admin: bool = False
    avatar: str | None = Avatar


@app.get("/api/people")
def people(who: Who = Depends(admin)):
    return db.all("SELECT id,name,username,admin,color,avatar,pw_hash IS NOT NULL AS can_sign_in FROM users ORDER BY id")


@app.post("/api/people")
def add_person(b: PersonIn, who: Who = Depends(admin)):
    if bool(b.username) != bool(b.password):
        raise HTTPException(400, "To allow browser sign-in, enter both a username and a password")
    if b.admin and not b.username:
        raise HTTPException(400, "An admin needs a username and password")
    if b.username and db.one("SELECT 1 FROM users WHERE username=?", b.username):
        raise HTTPException(409, "That username is taken")
    n = db.one("SELECT COUNT(*) n FROM users")["n"]
    color = b.color if "color" in b.model_fields_set else COLORS[n % len(COLORS)]
    uid = db.run("INSERT INTO users(name,username,pw_hash,admin,color,avatar,created) VALUES(?,?,?,?,?,?,?)", b.name.strip(),
                 b.username, hash_password(b.password) if b.password else None, b.admin, color,
                 b.avatar or AVATARS[n % len(AVATARS)], now_ms()).lastrowid
    push_state()
    return {"id": uid}


@app.put("/api/people/{uid}")
def edit_person(uid: int, b: PersonIn, who: Who = Depends(admin)):
    need_person(uid)
    old = db.one("SELECT * FROM users WHERE id=?", uid)
    if uid == who.user_id and not b.admin:
        raise HTTPException(400, "You can't remove your own admin rights")
    if b.username and db.one("SELECT 1 FROM users WHERE username=? AND id<>?", b.username, uid):
        raise HTTPException(409, "That username is taken")
    check_avatar(uid, b.avatar)
    pw = hash_password(b.password) if b.password else (old["pw_hash"] if b.username else None)
    if (b.username and not pw) or (b.admin and not b.username):
        raise HTTPException(400, "Browser sign-in needs both a username and a password")
    db.run("UPDATE users SET name=?,color=?,username=?,pw_hash=?,admin=?,avatar=? WHERE id=?",
           b.name.strip(), b.color, b.username, pw, b.admin, b.avatar or old["avatar"], uid)
    if (b.password or not b.username) and uid != who.user_id:
        for t in db.all("SELECT hash FROM tokens WHERE user_id=? AND kind='web'", uid):
            revoke(t["hash"])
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


@app.delete("/api/people/{uid}/phone")
def disconnect_phone(uid: int, who: Who = Depends(admin)):
    need_person(uid)
    drop_phone(uid)
    return {"ok": True}


@app.get("/api/server")
def server_status(who: Who = Depends(admin)):
    def size(folder: Path, pattern: str) -> int:
        return sum(f.stat().st_size for f in folder.glob(pattern) if f.is_file())
    apk = settings.APK_PATH
    r = db.one("SELECT COUNT(*) n, MIN(ts) oldest FROM points")
    return {"version": VERSION, "positions": r["n"], "oldest": r["oldest"], "database_bytes": size(settings.DATA_DIR, "pring.db*"),
            "map_bytes": size(settings.DATA_DIR / "tiles", "*/*/*"), "apk_built": int(apk.stat().st_mtime * 1000) if apk.is_file() else None,
            "public_url": settings.PUBLIC_URL or None, "app": apk_info()}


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
    icon: str | None = Field(None, pattern="^[a-z]{2,12}$")


PLACE_KINDS = {  # OpenStreetMap types -> our icons
    "school": "school", "university": "school", "college": "school", "kindergarten": "school", "library": "school",
    "house": "home", "residential": "home", "apartments": "home", "office": "work", "industrial": "work",
    "supermarket": "shop", "mall": "shop", "shop": "shop", "retail": "shop", "restaurant": "food", "cafe": "food",
    "fast_food": "food", "pub": "food", "bar": "food", "fitness_centre": "gym", "sports_centre": "gym", "stadium": "gym",
    "pitch": "gym", "park": "park", "playground": "park", "nature_reserve": "park", "beach": "park", "hospital": "doctor",
    "clinic": "doctor", "doctors": "doctor", "dentist": "doctor", "pharmacy": "doctor", "place_of_worship": "church"}
searches: dict[str, tuple[float, list]] = {}
search_gate = asyncio.Lock()
search_last = 0.0


@app.get("/api/search")
async def search(q: str, request: Request, lat: float | None = None, lon: float | None = None, who: Who = Depends(person)):
    """Finds an address or place by name, once per press of Search. Nearby matches come first."""
    global search_last
    q = " ".join(q.split())[:200]
    if len(q) < 3:
        raise HTTPException(400, "Type at least three letters")
    if settings.GEOCODER_URL.lower() == "off":
        raise HTTPException(404, "Address search is turned off on this server")
    params = {"q": q, "format": "jsonv2", "limit": 6, "addressdetails": 1}
    if lat is not None and lon is not None and abs(lat) <= 85 and abs(lon) <= 180:
        lat, lon = round(lat, 1), round(lon, 1)
        params["viewbox"] = f"{lon - .7:.1f},{lat + .5:.1f},{lon + .7:.1f},{lat - .5:.1f}"
    key = json.dumps([params, request.headers.get("accept-language", "")]).lower()
    async with search_gate:  # the public service allows one search per second for the whole server
        if (hit := searches.get(key)) and time.monotonic() - hit[0] < 86400:
            return hit[1]
        await asyncio.sleep(max(0, search_last + 1.1 - time.monotonic()))
        try:
            r = await request.app.state.http.get(settings.GEOCODER_URL + "/search", params=params, headers={
                "Accept-Language": request.headers.get("accept-language", "en")})
            r.raise_for_status()
            found = [search_result(x) for x in r.json()]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            log.warning("Address search failed: %s", type(e).__name__)
            raise HTTPException(502, "Address search isn't answering. Try again, or tap the map instead.")
        finally:
            search_last = time.monotonic()
        if len(searches) > 500:
            searches.clear()
        searches[key] = (time.monotonic(), found)
    return found


def search_result(x: dict) -> dict:
    a = x.get("address") or {}
    street = " ".join(filter(None, (a.get("house_number"), a.get("road"))))
    name = x.get("name") or street or x["display_name"].split(",")[0]
    town = a.get("city") or a.get("town") or a.get("village") or a.get("hamlet") or a.get("county")
    detail = ", ".join(dict.fromkeys(p for p in (street, town, a.get("state"), a.get("postcode")) if p and p != name))
    south, north, west, east = map(float, x["boundingbox"])
    lat, lon = float(x["lat"]), float(x["lon"])
    reach = max(distance_m(south, lon, north, lon), distance_m(lat, west, lat, east)) / 2
    icon = PLACE_KINDS.get(x.get("type", "")) or ("shop" if x.get("category") == "shop" else "work" if x.get("category") == "office" else None)
    return {"name": name[:40], "detail": detail or x["display_name"], "lat": lat, "lon": lon,
            "radius": round(min(500, max(80, reach * 1.1)) / 10) * 10, "icon": icon}


def need_place(pid: int, who: Who):
    """Admins may change any place, everyone else only the ones they added."""
    p = db.one("SELECT owner FROM places WHERE id=?", pid)
    if not p:
        raise HTTPException(404, "No such place")
    if not who.admin and p["owner"] != who.user_id:
        raise HTTPException(403, "Only an admin or the person who added this place can change it")


def places_changed():
    rebuild_presence()
    push_state()


@app.post("/api/places")
def add_place(b: PlaceIn, who: Who = Depends(person)):
    pid = db.run("INSERT INTO places(name,lat,lon,radius,icon,owner) VALUES(?,?,?,?,?,?)", b.name.strip(), b.lat, b.lon, b.radius,
                 b.icon or guess_icon(b.name), who.user_id).lastrowid
    places_changed()
    return {"id": pid}


@app.put("/api/places/{pid}")
def edit_place(pid: int, b: PlaceIn, who: Who = Depends(person)):
    need_place(pid, who)
    if not db.run("UPDATE places SET name=?,lat=?,lon=?,radius=?,icon=COALESCE(?,icon) WHERE id=?",
                  b.name.strip(), b.lat, b.lon, b.radius, b.icon, pid).rowcount:
        raise HTTPException(404, "No such place")
    places_changed()
    return {"ok": True}


@app.delete("/api/places/{pid}")
def delete_place(pid: int, who: Who = Depends(person)):
    need_place(pid, who)
    db.run("DELETE FROM places WHERE id=?", pid)
    places_changed()
    return {"ok": True}


@app.put("/api/config")
def set_config(b: Config, who: Who = Depends(admin)):
    db.save_config(b)
    places_changed()
    return {"ok": True}


# ---------------------------------------------------------------- ping

def push_ping(pid: str):
    hub.send({"type": "ping_update", "ping": db.one("SELECT * FROM pings WHERE id=?", pid)})


@app.post("/api/people/{uid}/ping")
def ping(uid: int, who: Who = Depends(signed_in)):
    need_person(uid)
    if uid == who.user_id:
        raise HTTPException(400, "That's you")
    if not db.one("SELECT 1 FROM tokens WHERE user_id=? AND kind='device'", uid):
        raise HTTPException(409, "They have no phone connected")
    throttle(f"ping:{who.token}:{uid}", limit=10, window=60)
    pid, now = secrets.token_hex(8), now_ms()
    db.run("INSERT INTO pings VALUES(?,?,?,?,?,NULL,NULL)", pid, uid, who.user_id, who.name, now)
    hub.send({"type": "ping", "ping": {"id": pid, "from_name": who.name, "created": now}}, user_id=uid, kind="device")
    push_ping(pid)
    return {"id": pid}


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


def push_sos(sid: str) -> dict:
    s = sos_state(db.one("SELECT * FROM sos WHERE id=?", sid))
    hub.send({"type": "sos", "sos": s})
    return s


@app.post("/api/sos")
def raise_sos(b: SosIn, who: Who = Depends(person)):
    if b.lat is None or b.lon is None:  # called from a browser: use where their phone last was
        if last := db.one("SELECT lat,lon,acc FROM points WHERE user_id=? ORDER BY ts DESC LIMIT 1", who.user_id):
            b = SosIn(id=b.id, **last)
    with db.tx():
        s = db.one("SELECT id FROM sos WHERE id=? AND user_id=?", b.id, who.user_id) or \
            db.one("SELECT id FROM sos WHERE user_id=? AND ended IS NULL", who.user_id)
        if not s:
            db.run("INSERT INTO sos VALUES(?,?,?,NULL,NULL,?,?,?)", b.id, who.user_id, now_ms(), b.lat, b.lon, b.acc)
            db.run("""INSERT INTO sos_receipts(sos_id,user_id) SELECT ?, user_id FROM tokens
                      WHERE kind='device' AND user_id<>?""", b.id, who.user_id)
            log.warning("SOS raised by %s", who.name)
    return push_sos(s["id"] if s else b.id)


class SosReply(BaseModel):
    state: str = Field(pattern="^(delivered|responding)$")


def need_sos(sid: str) -> dict:
    s = db.one("SELECT * FROM sos WHERE id=?", sid)
    if not s:
        raise HTTPException(404, "No such alert")
    return s


@app.post("/api/sos/{sid}/reply")
def sos_reply(sid: str, b: SosReply, who: Who = Depends(person)):
    s = need_sos(sid)
    if s["user_id"] != who.user_id:
        now = now_ms()
        resp = now if b.state == "responding" else None
        db.run("""INSERT INTO sos_receipts VALUES(?,?,?,?) ON CONFLICT(sos_id,user_id) DO UPDATE SET
                  delivered=COALESCE(delivered,excluded.delivered), responding=COALESCE(responding,excluded.responding)""",
               sid, who.user_id, now, resp)
    return push_sos(sid)


@app.post("/api/sos/{sid}/end")
def end_sos(sid: str, who: Who = Depends(person)):
    s = need_sos(sid)
    if s["user_id"] != who.user_id and not who.admin:
        raise HTTPException(403, "Only the person who called for help, or an admin, can end this")
    db.run("UPDATE sos SET ended=?, ended_by=? WHERE id=? AND ended IS NULL", now_ms(), who.name, sid)
    return push_sos(sid)


# ---------------------------------------------------------------- live socket

@app.websocket("/api/ws")
async def ws(sock: WebSocket):
    token, cookie = credentials(sock)
    if cookie and urlsplit(sock.headers.get("origin", "")).netloc != sock.headers.get("host"):
        return await sock.close(4403)
    who = await asyncio.to_thread(resolve, token)
    if not who:
        await sock.accept()
        return await sock.close(4401)
    await sock.accept()
    view = who.kind != "device" or sock.query_params.get("view") == "1"
    c = Client(who.user_id, who.kind, who.token, view)
    hub.clients.add(c)

    async def pump():
        first = await asyncio.to_thread(phone_sync, who.user_id) | {"type": "sync"} if not view \
            else await asyncio.to_thread(full_state)
        await sock.send_json(first)
        while (msg := await c.queue.get()) is not None:
            # Phones only need commands; positions would just wake their radio.
            if view and msg["type"] == "ping":
                continue  # the phone's command socket handles ringing
            if not view and msg["type"] not in ("ping", "sos", "state"):
                continue
            if not view and msg["type"] == "state":
                msg = await asyncio.to_thread(phone_sync, who.user_id) | {"type": "sync"}
            await sock.send_json(msg)
        still_valid = await asyncio.to_thread(resolve, token)
        await sock.close(1012 if still_valid else 4401)

    async def drain():
        while (await sock.receive())["type"] != "websocket.disconnect":
            pass

    tasks = [asyncio.create_task(pump()), asyncio.create_task(drain())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        hub.clients.discard(c)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


# ---------------------------------------------------------------- map tiles

tile_gate = asyncio.Semaphore(4)


@app.get("/tiles/{z}/{x}/{y}.png")
async def tile(z: int, x: int, y: int, request: Request, who: Who = Depends(signed_in)):
    """Fetched and cached here, so the map provider sees your server, never your family's phones."""
    if not (0 <= z <= 19 and 0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(404)
    f = settings.DATA_DIR / "tiles" / str(z) / str(x) / f"{y}.png"
    hdr = {"Cache-Control": "private, max-age=604800"}
    fresh = f.is_file() and time.time() - f.stat().st_mtime < settings.TILE_CACHE_DAYS * 86400
    if not fresh:
        url = settings.TILE_URL.replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))
        try:
            async with tile_gate:
                r = await request.app.state.http.get(url)
            r.raise_for_status()
            if not r.headers.get("content-type", "").startswith("image/"):
                raise httpx.HTTPError("The tile server did not return an image")
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix("." + secrets.token_hex(4))
            tmp.write_bytes(r.content)
            tmp.replace(f)
        except (httpx.HTTPError, OSError) as e:
            log.warning("Map tile %s/%s/%s failed: %s", z, x, y, e)
            if not f.is_file():
                raise HTTPException(502, "The map provider did not answer")
    return FileResponse(f, media_type="image/png", headers=hdr)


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
