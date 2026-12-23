import hashlib
import hmac
import json
import os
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
CREATE TABLE IF NOT EXISTS presence(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, state TEXT NOT NULL);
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


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    return salt.hex() + "$" + hashlib.scrypt(pw.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26).hex()


def check_password(pw: str, stored: str | None) -> bool:
    salt, _, want = (stored or "00" * 16 + "$").partition("$")
    got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=2**26).hex()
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

    def new_token(self, kind: str, user_id: int | None, label="", ttl_ms: int | None = None) -> str:
        t, now = secrets.token_urlsafe(32), now_ms()
        self.run("INSERT INTO tokens VALUES(?,?,?,?,?,?,?)", digest(t), kind, user_id, label, now, now,
                 now + ttl_ms if ttl_ms else None)
        return t
