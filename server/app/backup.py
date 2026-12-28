"""Nightly copies of the database, and putting one back.

    docker compose stop pring
    docker compose run --rm pring python -m app.backup restore pring-2026-12-24.db.gz
    docker compose up -d pring
"""
import gzip
import os
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from .settings import BACKUP_DIR, DATA_DIR

NAME = re.compile(r"^pring-\d{4}-\d{2}-\d{2}(-\d{6})?\.db\.gz$")


def listing() -> list[dict]:
    files = [f for f in BACKUP_DIR.glob("pring-*.db.gz") if NAME.match(f.name)] if BACKUP_DIR.is_dir() else []
    return [{"name": f.name, "size": f.stat().st_size, "made": int(f.stat().st_mtime * 1000)} for f in sorted(files, reverse=True)]


def make(keep: int, by_hand=False) -> str:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    name = time.strftime("pring-%Y-%m-%d-%H%M%S.db.gz" if by_hand else "pring-%Y-%m-%d.db.gz")
    raw = DATA_DIR / "backup.tmp"
    raw.unlink(missing_ok=True)
    try:
        src, dst = sqlite3.connect(DATA_DIR / "pring.db"), sqlite3.connect(raw)
        with src, dst:
            src.backup(dst, pages=2000, sleep=0.01)  # in steps, so phones can keep reporting meanwhile
        try:
            sound = dst.execute("PRAGMA quick_check").fetchone()[0] == "ok" and dst.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        except sqlite3.DatabaseError:
            sound = False
        src.close(); dst.close()
        if not sound:  # better no new backup than one that pushes out the last good one
            raise RuntimeError("The database didn't pass its check, so no backup was made and the older ones were kept")
        part = BACKUP_DIR / (name + ".part")
        with open(raw, "rb") as i, gzip.open(part, "wb", 6) as o:
            shutil.copyfileobj(i, o)
        os.chmod(part, 0o600)
        part.replace(BACKUP_DIR / name)
    finally:
        raw.unlink(missing_ok=True)
    for old in listing()[keep:]:
        (BACKUP_DIR / old["name"]).unlink(missing_ok=True)
    return name


def restore(name: str):
    f = BACKUP_DIR / Path(name).name
    if not NAME.match(f.name) or not f.is_file():
        sys.exit(f"No backup called {name}. There are: " + (", ".join(b["name"] for b in listing()) or "none"))
    new = DATA_DIR / "restore.tmp"
    with gzip.open(f, "rb") as i, open(new, "wb") as o:
        shutil.copyfileobj(i, o)
    c = sqlite3.connect(new)
    if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or not c.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        sys.exit("That backup is damaged. Nothing was changed.")
    c.close()
    now = DATA_DIR / "pring.db"
    if now.exists():
        shutil.move(now, DATA_DIR / time.strftime("pring-before-restore-%Y%m%d-%H%M%S.db"))
    for extra in ("pring.db-wal", "pring.db-shm"):
        (DATA_DIR / extra).unlink(missing_ok=True)
    os.chmod(new, 0o600)
    new.replace(now)
    print(f"Restored {f.name}. The previous database is kept next to it in the data folder.")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "restore":
        restore(sys.argv[2])
    else:
        print("\n".join(b["name"] for b in listing()) or "No backups yet.")
