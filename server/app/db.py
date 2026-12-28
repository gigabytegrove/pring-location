import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager

from .settings import DATA_DIR, Config

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, username TEXT UNIQUE COLLATE NOCASE,
  pw_hash TEXT, admin INTEGER NOT NULL DEFAULT 0, color TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tokens(
  hash TEXT PRIMARY KEY, kind TEXT NOT NULL, user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
  label TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL, last_used INTEGER NOT NULL, expires INTEGER);
CREATE TABLE IF NOT EXISTS told(  -- an admin's choice of who hears what about whom. No row: the usual
  target INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, viewer INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  topic TEXT NOT NULL, place_id INTEGER NOT NULL DEFAULT 0, allow INTEGER NOT NULL, PRIMARY KEY(target, viewer, topic, place_id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS stops(  -- longer stops at spots without a name
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, start INTEGER NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, PRIMARY KEY(user_id, start)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS suggestions(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, ts INTEGER NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL,
  visits INTEGER NOT NULL, delivered INTEGER, answer TEXT);
CREATE TABLE IF NOT EXISTS browsers(
  hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, last_used INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS access_log(
  id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, what TEXT NOT NULL, user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  ip TEXT NOT NULL, agent TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS pair_codes(
  hash TEXT PRIMARY KEY, kind TEXT NOT NULL, user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
  expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS phones(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, model TEXT, app_version TEXT,
  battery INTEGER, charging INTEGER, gps TEXT, last_seen INTEGER);
CREATE TABLE IF NOT EXISTS points(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, ts INTEGER NOT NULL,
  lat REAL NOT NULL, lon REAL NOT NULL, acc REAL, alt REAL, speed REAL, bearing REAL, battery INTEGER,
  PRIMARY KEY(user_id, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS battery_log(  -- one row per change, to see what the app costs. version '': from before this was kept
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, ts INTEGER NOT NULL, level INTEGER NOT NULL,
  charging INTEGER NOT NULL, version TEXT NOT NULL, PRIMARY KEY(user_id, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS presence(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS photos(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, version TEXT NOT NULL, jpeg BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS faces(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, key TEXT NOT NULL, png BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS sees(
  viewer INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  target INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  allow INTEGER NOT NULL, PRIMARY KEY(viewer, target));
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, place_id INTEGER REFERENCES places(id) ON DELETE SET NULL, value TEXT);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS notices(
  event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  to_user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, delivered INTEGER, PRIMARY KEY(event_id, to_user));
CREATE TABLE IF NOT EXISTS watches(
  viewer INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  target INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  place_id INTEGER NOT NULL REFERENCES places(id) ON DELETE CASCADE,
  arrive INTEGER NOT NULL, leave INTEGER NOT NULL, PRIMARY KEY(viewer, target, place_id));
CREATE TABLE IF NOT EXISTS drive_events(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, ts INTEGER NOT NULL, kind TEXT NOT NULL,
  value REAL, PRIMARY KEY(user_id, ts, kind)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS routines(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  place_id INTEGER NOT NULL REFERENCES places(id) ON DELETE CASCADE, days TEXT NOT NULL, by_min INTEGER NOT NULL,
  owner INTEGER REFERENCES users(id) ON DELETE SET NULL, checked TEXT NOT NULL DEFAULT '', missing TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS trips(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, started INTEGER NOT NULL,
  name TEXT NOT NULL DEFAULT '', place_id INTEGER REFERENCES places(id) ON DELETE SET NULL, lat REAL, lon REAL,
  eta INTEGER, eta_from TEXT, left_m INTEGER, app TEXT, nav_since INTEGER, seen INTEGER NOT NULL, ended INTEGER, how TEXT);
CREATE INDEX IF NOT EXISTS trips_open ON trips(user_id, ended);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, from_user INTEGER REFERENCES users(id) ON DELETE CASCADE,
  from_name TEXT NOT NULL, to_user INTEGER REFERENCES users(id) ON DELETE CASCADE, text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS messages_ts ON messages(ts);
CREATE TABLE IF NOT EXISTS message_receipts(
  message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, delivered INTEGER, read INTEGER, PRIMARY KEY(message_id, user_id));
CREATE INDEX IF NOT EXISTS receipts_user ON message_receipts(user_id, read);
CREATE TABLE IF NOT EXISTS addresses(cell TEXT PRIMARY KEY, address TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS places(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, radius REAL NOT NULL);
CREATE TABLE IF NOT EXISTS pings(
  id TEXT PRIMARY KEY, to_user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  from_user INTEGER, from_name TEXT NOT NULL, created INTEGER NOT NULL, delivered INTEGER, answered INTEGER);
CREATE INDEX IF NOT EXISTS pings_open ON pings(to_user, delivered);
CREATE TABLE IF NOT EXISTS sos(
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  started INTEGER NOT NULL, ended INTEGER, ended_by TEXT, lat REAL, lon REAL, acc REAL);
CREATE TABLE IF NOT EXISTS sos_receipts(
  sos_id TEXT NOT NULL REFERENCES sos(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  delivered INTEGER, responding INTEGER, PRIMARY KEY(sos_id, user_id));
"""


COLORS = ["#1769C7", "#D6452F", "#1B7F4C", "#C2347A", "#A35200", "#6A4BC4", "#0E7C86", "#8A5A2B"]
OLD_COLORS = ["#0B7A75", "#C2571A", "#5B4FC7", "#B8327A", "#2F6FB5", "#5C7F1E", "#8A5A2B", "#7A3E9D"]
AVATARS = ["bear", "bunny", "fox", "cat", "panda", "dog"]
ICON_WORDS = {
    "home": "home house casa", "school": "school college university daycare class kindergarten",
    "work": "work office job shop floor", "friends": "grandma grandpa nana papa friend mom dad aunt uncle",
    "shop": "store market mall grocery shop walmart target costco", "gym": "gym fitness ymca pool soccer practice field",
    "park": "park playground trail lake beach", "doctor": "doctor hospital clinic dentist pharmacy",
    "food": "restaurant cafe coffee diner pizza", "church": "church temple mosque synagogue chapel",
}


# What a place is for. "home" is special: the family has exactly one, see place_alerts() in main.py.
CATEGORIES = {  # category -> the icons that say so, and words in a name that do
    "home": ("home", ""),
    "family": ("friends house house-line building-apartment buildings farm barn users-three", "grandma grandpa nana papa friend friends mom dad aunt uncle"),
    "health": ("doctor hospital first-aid tooth stethoscope pill", "doctor doctors dr hospital clinic dentist dental orthodontist pharmacy pediatrics pediatrician therapy urgent medical cvs walgreens"),
    "school": ("school graduation-cap student chalkboard-teacher books backpack baby baby-carriage", "school college university daycare class kindergarten academy library preschool"),
    "work": ("work warehouse factory building-office briefcase desktop", "work office job floor warehouse"),
    "store": ("shop storefront shopping-cart shopping-bag basket t-shirt", "store market mall grocery shop walmart target costco supermarket aldi kroger"),
    "food": ("food fork-knife coffee pizza hamburger ice-cream beer-stein wine bread", "restaurant cafe coffee diner pizza starbucks mcdonalds bar grill"),
    "fitness": ("gym barbell soccer-ball basketball football baseball tennis-ball golf swimming-pool person-simple-swim bowling-ball boxing-glove", "gym fitness ymca pool soccer practice field"),
    "outdoors": ("park tree tree-evergreen tree-palm mountains campfire tent waves island binoculars boat anchor fish horse", "park playground trail lake beach camp"),
    "worship": ("church mosque synagogue cross star-of-david star-and-crescent", "church temple mosque synagogue chapel"),
    "services": ("bank police-car gavel mailbox scissors wrench hammer washing-machine paw-print garage gas-pump charging-station", "bank salon barber garage mechanic vet laundry post"),
    "travel": ("airplane airplane-tilt train bus taxi car car-profile bicycle motorcycle road-horizon bed", "airport station hotel motel"),
    "fun": ("ticket film-slate music-notes guitar mask-happy game-controller", "cinema theater theatre movies museum zoo arcade"),
    "other": ("star heart flag map-pin gift cake key", ""),
}

MARKERS = ("store", "food", "outdoors", "services", "travel", "fun")  # usually just a name on the map: nobody is told about coming and going


def words_of(name: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", name.lower().replace("'s", "").replace("’s", "")))


def guess_category(name: str, icon: str | None = None) -> str:
    """From the icon somebody chose, or else from the name. Never "home": that is somebody's decision."""
    by_icon = next((c for c, (icons, _) in CATEGORIES.items() if icon in icons.split()), "other")
    if by_icon not in ("other", "home"):
        return by_icon
    known = next((c for c, (_, w) in CATEGORIES.items() if words_of(name) & set(w.split())), None)
    return known or ("family" if by_icon == "home" else "other")


def guess_icon(name: str) -> str:
    words = set(name.lower().replace("'s", "").split())
    return next((icon for icon, known in ICON_WORDS.items() if words & set(known.split())), "star")


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


slow = threading.BoundedSemaphore(2)  # each check takes 32 MB on purpose; a flood of them mustn't take all the memory


def stretch(pw: str, salt: bytes) -> str:
    with slow:
        return hashlib.scrypt(pw.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26).hex()


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    return salt.hex() + "$" + stretch(pw, salt)


def check_password(pw: str, stored: str | None) -> bool:
    salt, _, want = (stored or "00" * 16 + "$").partition("$")
    got = stretch(pw, bytes.fromhex(salt))
    return hmac.compare_digest(got, want) and stored is not None


class DB:
    def __init__(self, path=None):
        if path is None:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            path = DATA_DIR / "pring.db"
        self.lock = threading.RLock()
        self.c = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        os.chmod(path, 0o600)
        self.c.row_factory = sqlite3.Row
        self.c.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON;" + SCHEMA)
        self._upgrade()

    def _upgrade(self):
        """Adds what newer versions need to a database made by an older one."""
        def columns(table):
            return {r["name"] for r in self.c.execute(f"PRAGMA table_info({table})")}
        if "avatar" not in columns("users"):
            self.c.execute("ALTER TABLE users ADD COLUMN avatar TEXT NOT NULL DEFAULT ''")
            for i, (uid,) in enumerate(self.c.execute("SELECT id FROM users ORDER BY id").fetchall()):
                self.c.execute("UPDATE users SET avatar=? WHERE id=?", (AVATARS[i % len(AVATARS)], uid))
            for old, new in zip(OLD_COLORS, COLORS):  # only colors nobody picked by hand
                self.c.execute("UPDATE users SET color=? WHERE color=?", (new, old))
        if "icon" not in columns("places"):
            self.c.execute("ALTER TABLE places ADD COLUMN icon TEXT NOT NULL DEFAULT 'star'")
            for pid, name in self.c.execute("SELECT id,name FROM places").fetchall():
                self.c.execute("UPDATE places SET icon=? WHERE id=?", (guess_icon(name), pid))

        if "role" not in columns("users"):
            self.c.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'family'")
            self.c.execute("ALTER TABLE users ADD COLUMN child INTEGER NOT NULL DEFAULT 0")
        for table, name, kind in (("users", "prefs", "TEXT NOT NULL DEFAULT '{}'"), ("users", "number", "TEXT NOT NULL DEFAULT ''"),
                                  ("phones", "low", "INTEGER NOT NULL DEFAULT 0"), ("phones", "quiet", "INTEGER NOT NULL DEFAULT 0"),
                                  # An admin asked for an update (when, and when an older app was told), and what the phone says about it.
                                  ("phones", "package", "TEXT"), ("phones", "up_ask", "INTEGER"), ("phones", "up_told", "INTEGER"),
                                  ("phones", "power", "TEXT NOT NULL DEFAULT ''"), ("phones", "up_state", "TEXT"), ("phones", "up_note", "TEXT"), ("phones", "up_at", "INTEGER"),
                                  ("pings", "loud", "INTEGER NOT NULL DEFAULT 0"), ("pings", "message", "TEXT NOT NULL DEFAULT ''"),
                                  ("pings", "stopped", "INTEGER"), ("events", "note", "TEXT"),
                                  ("users", "speed_limit", "REAL"), ("users", "off_until", "TEXT NOT NULL DEFAULT ''"),
                                  ("sos", "reason", "TEXT NOT NULL DEFAULT 'help'"), ("tokens", "ip", "TEXT NOT NULL DEFAULT ''"),
                                  # Two-step sign-in: the secret, one being set up, the last code used, and hashes of the recovery codes.
                                  ("users", "suggest", "INTEGER"),  # NULL: adults in the family, yes
                                  ("users", "totp", "TEXT"), ("users", "totp_new", "TEXT"), ("users", "totp_step", "INTEGER NOT NULL DEFAULT 0"),
                                  ("users", "recovery", "TEXT NOT NULL DEFAULT '[]'")):
            if name not in columns(table):
                self.c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        if "friends" not in columns("places"):
            self.c.execute("ALTER TABLE places ADD COLUMN friends INTEGER NOT NULL DEFAULT 0")
        if "owner" not in columns("places"):
            self.c.execute("ALTER TABLE places ADD COLUMN owner INTEGER REFERENCES users(id) ON DELETE SET NULL")
            # Who made the older ones wasn't recorded, so they belong to the first admin.
            self.c.execute("UPDATE places SET owner=(SELECT MIN(id) FROM users WHERE admin=1)")
        if "category" not in columns("places"):
            self.c.execute("ALTER TABLE places ADD COLUMN category TEXT NOT NULL DEFAULT 'other'")
            rows = self.c.execute("SELECT id,name,icon FROM places ORDER BY id").fetchall()
            homes = [(i, n) for i, n, icon in rows if "home" in words_of(n) or (icon == "home" and "'" not in n and "’" not in n and guess_category(n) == "other")]
            home = min(homes, key=lambda x: (x[1].strip().lower() != "home", "'" in x[1] or "’" in x[1], x[0]), default=None)
            for pid, name, icon in rows:
                self.c.execute("UPDATE places SET category=? WHERE id=?", ("home" if home and pid == home[0] else guess_category(name, icon), pid))
        if "alerts" not in columns("places"):
            self.c.execute("ALTER TABLE places ADD COLUMN alerts INTEGER NOT NULL DEFAULT 1")
            self.c.execute(f"""UPDATE places SET alerts=0 WHERE category IN ({','.join('?' * len(MARKERS))})
                               AND id NOT IN (SELECT place_id FROM watches WHERE arrive=1 OR leave=1)""", MARKERS)  # unless somebody asked for them
        for name, kind in (("due", "INTEGER"), ("others", "TEXT NOT NULL DEFAULT '[]'"), ("quiet", "INTEGER NOT NULL DEFAULT 0")):  # held back until everyone who came along is in, see settle()
            if name not in columns("notices"):
                self.c.execute(f"ALTER TABLE notices ADD COLUMN {name} {kind}")

        # What phones used before the log existed, worked out from their positions, so an improvement can be seen.
        if not self.c.execute("SELECT 1 FROM kv WHERE key='battery_log'").fetchone():
            self.c.execute("""INSERT OR IGNORE INTO battery_log SELECT user_id, ts, battery, battery>was, '' FROM
                              (SELECT user_id, ts, battery, LAG(battery) OVER (PARTITION BY user_id ORDER BY ts) AS was FROM points WHERE battery IS NOT NULL)
                              WHERE was IS NOT NULL AND battery<>was""")
            self.c.execute("INSERT INTO kv VALUES('battery_log','1')")

        # Since 1.6.1 things are on until someone turns them off. Places where someone already chose their alerts keep that choice.
        if not self.c.execute("SELECT 1 FROM kv WHERE key='defaults_on'").fetchone():
            self.c.execute("""INSERT OR IGNORE INTO watches SELECT DISTINCT w.viewer, u.id, w.place_id, 0, 0
                              FROM watches w JOIN users u ON u.id<>w.viewer""")
            if r := self.c.execute("SELECT value FROM kv WHERE key='config'").fetchone():
                self.c.execute("UPDATE kv SET value=? WHERE key='config'", (json.dumps(json.loads(r[0]) | {"auto_addresses": True}),))
            # Friends are now only connected to the people chosen for them. For friends from before, that is the first admin
            # (who invites them is not on record), plus children an admin had approved by hand.
            self.c.execute("DELETE FROM sees WHERE allow=0")
            for a, b in (("a.id", "f.id"), ("f.id", "a.id")):
                self.c.execute(f"""INSERT OR IGNORE INTO sees SELECT {a}, {b}, 1 FROM users f, users a
                                   WHERE f.role='friend' AND a.id=(SELECT MIN(id) FROM users WHERE admin=1)""")
            self.c.execute("INSERT INTO kv VALUES('defaults_on','1')")

    @contextmanager
    def tx(self):
        with self.lock:
            self.c.execute("BEGIN IMMEDIATE")
            try:
                yield
                self.c.execute("COMMIT")
            except BaseException:
                self.c.execute("ROLLBACK")
                raise

    def run(self, sql, *a) -> sqlite3.Cursor:
        with self.lock:
            return self.c.execute(sql, a)

    def all(self, sql, *a) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.c.execute(sql, a)]

    def one(self, sql, *a) -> dict | None:
        with self.lock:
            r = self.c.execute(sql, a).fetchone()
        return dict(r) if r else None

    def config(self) -> Config:
        r = self.one("SELECT value FROM kv WHERE key='config'")
        return Config(**json.loads(r["value"])) if r else Config()

    def save_config(self, cfg: Config):
        self.run("INSERT OR REPLACE INTO kv VALUES('config',?)", cfg.model_dump_json())

    def new_token(self, kind: str, user_id: int | None, label="", ttl_ms: int | None = None, ip="") -> str:
        t, now = secrets.token_urlsafe(32), now_ms()
        self.run("INSERT INTO tokens(hash,kind,user_id,label,created,last_used,expires,ip) VALUES(?,?,?,?,?,?,?,?)", digest(t), kind, user_id, label, now, now,
                 now + ttl_ms if ttl_ms else None, ip)
        return t
