"""The database: one SQLite file, readable only by the person who runs Touchline."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

VERSION = 1
SCHEMA = """
CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE, name TEXT NOT NULL,
  salt BLOB NOT NULL, hash BLOB NOT NULL, super INTEGER NOT NULL DEFAULT 0, off INTEGER NOT NULL DEFAULT 0,
  totp TEXT, totp_new TEXT, totp_step INTEGER NOT NULL DEFAULT 0, codes TEXT NOT NULL DEFAULT '[]', created REAL NOT NULL);
CREATE TABLE teams(id INTEGER PRIMARY KEY, name TEXT NOT NULL, level TEXT NOT NULL DEFAULT 'college', season INTEGER,
  seq INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
CREATE TABLE seasons(id INTEGER PRIMARY KEY, team INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE, name TEXT NOT NULL,
  created REAL NOT NULL);
CREATE TABLE members(user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, team INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
  role TEXT NOT NULL, pid TEXT, off TEXT NOT NULL DEFAULT '[]', stopped INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, PRIMARY KEY(user, team));
CREATE TABLE family(user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, team INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
  pid TEXT NOT NULL, ok REAL, PRIMARY KEY(user, team, pid));
CREATE TABLE links(id INTEGER PRIMARY KEY, token TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, email TEXT NOT NULL COLLATE NOCASE, name TEXT NOT NULL,
  team INTEGER REFERENCES teams(id) ON DELETE CASCADE, role TEXT, pids TEXT NOT NULL DEFAULT '[]', by INTEGER, expires REAL NOT NULL, used REAL);
CREATE TABLE sessions(token TEXT PRIMARY KEY, user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, created REAL NOT NULL, seen REAL NOT NULL,
  device TEXT NOT NULL DEFAULT '');
CREATE TABLE records(season INTEGER NOT NULL REFERENCES seasons(id) ON DELETE CASCADE, k TEXT NOT NULL, id TEXT NOT NULL, ord INTEGER NOT NULL,
  v INTEGER NOT NULL, d TEXT, by INTEGER, at REAL NOT NULL, PRIMARY KEY(season, k, id));
CREATE TABLE log(id INTEGER PRIMARY KEY, at REAL NOT NULL, user INTEGER, who TEXT NOT NULL, team INTEGER, what TEXT NOT NULL);
CREATE TABLE usage(week TEXT NOT NULL, role TEXT NOT NULL, screen TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(week, role, screen));
CREATE INDEX members_team ON members(team);
CREATE INDEX log_team ON log(team, id);
"""


def connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path, timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def prepare(path: Path) -> None:
    """Make the database the first time, and check it belongs to this version."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not path.exists():
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
    con = connect(path)
    try:
        have = con.execute("PRAGMA user_version").fetchone()[0]
        if have == 0:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(f"BEGIN; {SCHEMA} PRAGMA user_version={VERSION}; COMMIT;")
        elif have > VERSION:
            raise SystemExit("This database was made by a newer Touchline. Update the app first.")
    finally:
        con.close()


@contextmanager
def opened(path: Path):
    con = connect(path)
    try:
        yield con
    finally:
        con.close()


@contextmanager
def change(path: Path):
    """One all-or-nothing change; other writers wait their turn."""
    con = connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def note(con, user, team, what: str) -> None:
    """Add a line to the activity log."""
    who = con.execute("SELECT name FROM users WHERE id=?", (user,)).fetchone() if user else None
    con.execute("INSERT INTO log(at, user, who, team, what) VALUES(?,?,?,?,?)", (time.time(), user, who["name"] if who else "Touchline", team, what[:300]))


def records(con, season: int) -> list[dict]:
    rows = con.execute("SELECT k, id, v, d, by FROM records WHERE season=? AND d IS NOT NULL ORDER BY k, ord", (season,))
    return [{"k": r["k"], "id": r["id"], "v": r["v"], "d": json.loads(r["d"]), "by": r["by"]} for r in rows]


def put(con, season: int, k: str, rid: str, d, by) -> int:
    """Store (or with d=None, remove) one record. A removed record keeps its place, so an undo puts it back there."""
    old = con.execute("SELECT v FROM records WHERE season=? AND k=? AND id=?", (season, k, rid)).fetchone()
    text = None if d is None else json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    if old:
        con.execute("UPDATE records SET v=v+1, d=?, at=? WHERE season=? AND k=? AND id=?", (text, time.time(), season, k, rid))
        return old["v"] + 1
    top = con.execute("SELECT COALESCE(MAX(ord),0) FROM records WHERE season=? AND k=?", (season, k)).fetchone()[0]
    con.execute("INSERT INTO records(season,k,id,ord,v,d,by,at) VALUES(?,?,?,?,1,?,?,?)", (season, k, rid, top + 1, text, by, time.time()))
    return 1


def backup(path: Path, folder: Path, keep: int = 14) -> Path:
    """A checked copy. Raises if the copy isn't sound."""
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    out = folder / time.strftime("touchline-%Y%m%d-%H%M%S.db")
    part = out.with_suffix(".part")
    os.close(os.open(part, os.O_CREAT | os.O_RDWR | os.O_TRUNC, 0o600))
    src, dst = connect(path), sqlite3.connect(part)
    try:
        src.backup(dst)
        dst.execute("PRAGMA journal_mode=DELETE")
        check(dst)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    finally:
        src.close()
        dst.close()
    part.rename(out)
    for old in sorted(folder.glob("touchline-*.db"))[:-keep]:
        old.unlink()
    return out


def check(con) -> None:
    if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or con.execute("PRAGMA user_version").fetchone()[0] != VERSION:
        raise ValueError("That file isn't a sound Touchline database.")


def restore(path: Path, source: Path) -> Path | None:
    """Put a backup in place. What was there is kept beside it. Stop the server first."""
    con = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    aside = None
    fresh = path.with_suffix(".restoring")
    fresh.unlink(missing_ok=True)
    try:
        check(con)
        os.close(os.open(fresh, os.O_CREAT | os.O_RDWR, 0o600))
        dst = sqlite3.connect(fresh)
        con.backup(dst)
        dst.execute("PRAGMA journal_mode=WAL")
        dst.close()
    finally:
        con.close()
    if path.exists():
        live = connect(path)
        live.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        live.close()
        aside = path.with_name(time.strftime("before-restore-%Y%m%d-%H%M%S.db"))
        path.rename(aside)
        for end in ("-wal", "-shm"):
            Path(f"{path}{end}").unlink(missing_ok=True)
    fresh.rename(path)
    return aside
