"""`nextbox db ...`: look inside the database, safely, and practice SQL on a sandbox copy.

- The real database is only ever opened read-only here, and password hashes, salts, session
  hashes and connection secrets are masked in every result.
- `nextbox db demo` builds a separate practice database full of realistic fake data. You can
  run INSERT / UPDATE / DELETE there as much as you like.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import func, insert, inspect, select, text
from sqlalchemy.engine import make_url

from . import db

# Plain-English meaning of every table, shown by `nextbox db tables` and `schema`.
TABLE_NOTES = {
    "households": "A home (or family) using Next Box. Everyone belongs to one.",
    "users": "People who can sign in. Passwords are stored only as scrypt hashes.",
    "sessions": "Signed-in devices. Only a SHA-256 hash of each sign-in token is stored.",
    "invites": "Codes a household manager hands out so someone can join their household.",
    "tickets": "Every ticket printed or previewed: what was on it (record) and its image (png).",
    "scans": "Photo read-backs: what the photo said and what changed in the to-do app.",
    "auto_guard": "Remembers the day the automatic print last ran, so it never runs twice.",
    "events": "The activity, audit and error log.",
    "server_settings": "Switches for the whole server (pause printing, banner, ...).",
    "printers": "Each household's printers and the label color loaded in each.",
    "feedback": "The public feedback board: anonymous, dated by day only.",
    "feedback_identities": "Who sent each piece of feedback. The only place that link exists.",
    "tasks": "Everyone's built-in to-do list (My list). Linked apps' tasks are never stored here.",
    "tags": "Each person's tags and the label color for each.",
    "wins": "What each person finished, by day (My list tasks by name; a linked app's by id only).",
    "journal": "Each person's private journal pages: photo and notes (both hidden here), by day.",
    "task_slides": "How many times each task moved to a later day (task ids and counts only, never text).",
    "friend_codes": "Each person's friend link code (the link they share so friends can add them).",
    "friendships": "Who is friends with whom, and friend requests waiting for an answer (or taken back: shown to "
                   "nobody, until they fade after 30 days).",
    "blocks": "Who blocked whom (and the name the blocker saw, if any): no friend requests or notes from them.",
    "friend_notes": "Notes, doodles, photos and hearts between friends: private, so the words, pictures and "
                    "reactions are hidden here. Deleted 30 days after they arrive unless kept.",
    "helper_tokens": "Print Helper tokens (one per home PC): only a SHA-256 hash of each token is stored, so the "
                     "token itself is hidden here.",
    "print_jobs": "Labels waiting for a home printer helper (hosted only): the label images are hidden here and "
                  "cleared once a job is done or failed.",
}
# notes/photo/win: private journal pages. body/image/reaction: private notes between friends.
MASKED_COLUMNS = {"hash", "salt", "token_hash", "claimed_by", "notes", "photo", "win", "body", "image", "reaction"}
# The same columns by table. On SQLite they read as NULL whatever the query calls them
# (`SELECT notes AS n`, `hash || ''`, `length(notes)`), so an alias can't get past the masking.
UNREADABLE = {("journal", "notes"), ("journal", "photo"), ("journal", "win"), ("users", "hash"), ("users", "salt"),
              ("sessions", "token_hash"), ("friend_notes", "body"), ("friend_notes", "image"),
              ("friend_notes", "reaction"), ("helper_tokens", "token_hash")}


def _authorizer(action, table, column, _db, _source):
    if action == sqlite3.SQLITE_READ and (table, column) in UNREADABLE:
        return sqlite3.SQLITE_IGNORE  # the value reads as NULL
    if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
        return sqlite3.SQLITE_DENY  # read-only means no new database files either
    return sqlite3.SQLITE_OK


# Read-only still lets these make files (ATTACH a new name, VACUUM INTO), so they're refused up front.
FILE_MAKERS = re.compile(r"^\s*(?:(?:--[^\n]*\n|/\*.*?\*/)\s*)*(ATTACH|DETACH|VACUUM)\b", re.I | re.S)
READ_ONLY_REFUSED = ("db sql is read-only here: ATTACH, DETACH and VACUUM aren't allowed "
                     "(add --practice --write to try them on the practice database).")


# PostgreSQL has no authorizer, so before a query runs on the real database its plan (EXPLAIN VERBOSE)
# is checked: the plan names every column the query reads, under the table it reads it from. Those
# columns may only pass straight through to a result column of their own name (which _mask hides);
# an alias, a WHERE, a sort, a join, a function or a subquery over them is refused.
PG_REFUSED = ("On PostgreSQL, db sql can't read journal text or password columns, or friends' notes (only show "
              "them hidden, as in SELECT * FROM journal). Leave them out of WHERE, ORDER BY, functions and aliases.")
PG_ONE_QUERY = "On PostgreSQL, db sql runs one query at a time: a SELECT (WITH, VALUES, TABLE and EXPLAIN work too)."
_PROTECTED: dict[str, set[str]] = {}
for _table, _column in UNREADABLE:
    _PROTECTED.setdefault(_table, set()).add(_column)
# A node hands its columns to its parent under the same names (Outer, Inner), unless the parent gives
# them new ones: a subquery, a CTE, a UNION or a sub-select (InitPlan, SubPlan) does.
_PASS_LINKS = {"Outer", "Inner"}
_RENAMING = {"Subquery Scan", "CTE Scan", "WorkTable Scan", "Named Tuplestore Scan", "Append", "Merge Append",
             "Recursive Union", "SetOp", "Function Scan", "Table Function Scan", "Values Scan", "Foreign Scan",
             "Custom Scan", "ModifyTable"}
_NAME_KEYS = {"Node Type", "Parent Relationship", "Relation Name", "Schema", "Alias", "Index Name", "CTE Name",
              "Subplan Name", "Function Name", "Join Type", "Strategy", "Partial Mode", "Scan Direction",
              "Operation", "Command", "Sort Method", "Plans"}
# These run SQL from a string, which a plan can't see into; the planner's statistics hold sample values.
_RUNS_SQL = re.compile(r"(?<![\w.])(?:pg_catalog\.)?(?:\w+_to_xml\w*|ts_stat|ts_rewrite|dblink\w*)\s*\(", re.I)
_STATISTICS = {"pg_statistic", "pg_statistic_ext_data"}
# A quoted name ("j'k") is read whole first, so a quote inside it doesn't start a string.
_TOKENS = re.compile(r'"(?:[^"]|"")*"|\'(?:[^\']|\'\')*\'')
_EXPLAIN = re.compile(r"^\s*explain\b(?:\s*\((?:[^()]|\([^()]*\))*\))?(?:\s+(?:analy[sz]e|verbose)\b)*", re.I)


def _no_strings(expr: str) -> str:
    """An expression with its string constants emptied: what they say isn't a column."""
    return _TOKENS.sub(lambda m: m[0] if m[0].startswith('"') else "''", expr)


def _strings(value) -> list[str]:
    """Every expression in a plan node's fields (not its children or names)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    if isinstance(value, dict):
        return [s for k, v in value.items() if k not in _NAME_KEYS for s in _strings(v)]
    return []


def _pg_plan_check(plan: dict) -> list[tuple[int, str]]:
    """Raise PermissionError when the plan reads a protected column other than straight through.
    Returns [(result position, column)] for the ones passed straight to the result, whose result
    column must keep the column's own name (checked once the result's names are known)."""
    # (node, is the root, its parent sees its columns under their own names). A scan often lists every
    # column of its table even when the parent uses none (SELECT count(*)): that's fine as long as
    # the parent doesn't rename them, and anything the parent does with them shows in its own fields.
    nodes: list[tuple[dict, bool, bool]] = []

    def walk(node: dict, parent_type: str | None) -> None:
        same_names = parent_type is None or (node.get("Parent Relationship") in _PASS_LINKS
                                             and parent_type not in _RENAMING)
        nodes.append((node, parent_type is None, same_names))
        for child in node.get("Plans") or []:
            walk(child, node.get("Node Type") or "?")
    walk(plan, None)
    aliases: dict[str, set[str]] = {}
    for node, _, _ in nodes:
        rel = node.get("Relation Name")
        if rel in _STATISTICS:
            raise PermissionError(PG_REFUSED)
        if rel in _PROTECTED:
            aliases.setdefault(node.get("Alias") or rel, set()).update(_PROTECTED[rel])
    if any(_RUNS_SQL.search(_no_strings(s)) for node, _, _ in nodes for s in _strings(node)):
        raise PermissionError(PG_REFUSED)
    if not aliases:
        return []
    cols = sorted(set().union(*aliases.values()))
    quals = "|".join(sorted({re.escape(a) for a in aliases} | {re.escape('"' + a.replace('"', '""') + '"')
                                                                for a in aliases}, key=len, reverse=True))
    col = "|".join(cols)
    # A protected column, qualified by a protected table's alias or (one table only) on its own, or a whole row.
    ref = re.compile(rf'(?<![\w."])(?:(?:{quals})\.)?"?({col})"?(?![\w"(])|(?<![\w."])(?:{quals})\.\*')
    bare = re.compile(rf'(?:(?:{quals})\.)?"?({col})"?')
    passed: list[tuple[int, str]] = []
    for node, root, same_names in nodes:
        for key, value in node.items():
            if key in _NAME_KEYS:
                continue
            if key == "Output" and isinstance(value, list):
                for i, item in enumerate(value):
                    text_ = _no_strings(str(item))
                    if not ref.search(text_):
                        continue
                    straight = bare.fullmatch(text_)
                    if not (straight and same_names):
                        raise PermissionError(PG_REFUSED)
                    if root:
                        passed.append((i, straight[1]))
                continue
            if any(ref.search(_no_strings(s)) for s in _strings(value)):
                raise PermissionError(PG_REFUSED)
    return passed


def _pg_one(conn, sql: str):
    """Run `sql` on PostgreSQL as ONE statement and return the psycopg cursor. A plain query string
    (the simple protocol) runs every statement in it, so `SELECT 1; COMMIT; UPDATE users ...` would
    end the read-only transaction and commit the UPDATE before anything noticed the `;`. The extended
    protocol can't hold a second command: it fails whole, and nothing in it runs.

    psycopg picks the protocol itself: `prepare=True` is ignored (simple protocol) when the connection's
    prepare_threshold is None, as it is set for PgBouncer. A pipeline always sends the extended protocol
    (unnamed, so PgBouncer is fine), whatever that setting is."""
    import psycopg

    raw = conn.connection.driver_connection
    cur = raw.cursor()
    if psycopg.Pipeline.is_supported():
        with raw.pipeline():
            cur.execute(sql, prepare=False)
    elif raw.prepare_threshold is not None:  # libpq before 14: a prepared statement is the extended protocol too
        cur.execute(sql, prepare=True)
    else:  # neither: this connection would run every statement in the string, so none of it is sent
        raise PermissionError(PG_ONE_QUERY)
    if cur.nextset():  # more than one result: never shown (and the guard stops the real query)
        raise PermissionError(PG_ONE_QUERY)
    return cur


def _pg_guard(conn, sql: str) -> list[tuple[int, str]]:
    """Check one query against the real PostgreSQL database before it runs (see _pg_plan_check)."""
    lead = _EXPLAIN.match(sql)
    inner = sql[lead.end():] if lead else sql  # their own EXPLAIN: check what it explains
    try:
        plan = _pg_one(conn, "EXPLAIN (VERBOSE, FORMAT JSON) " + inner).fetchone()[0]
    except PermissionError:
        raise
    except Exception as exc:  # not a query EXPLAIN takes (COPY, SHOW, two statements, a typo)
        why = str(getattr(exc, "orig", exc)).strip().splitlines()
        raise PermissionError(PG_ONE_QUERY + (f" The database said: {why[0]}" if why else "")) from None
    if isinstance(plan, str):
        plan = json.loads(plan)
    passed = _pg_plan_check(plan[0]["Plan"])
    return [] if lead else passed  # EXPLAIN's own result is the plan, never the values

DIAGRAM = """
  households ─┬─< users ─┬─< sessions          ( ─< means "one to many" )
              │          ├─< tickets
              │          ├─< scans
              │          └─< events
              ├─< printers
              └─< invites
  users ─┬─< tasks (owner)
         ├─< tags  (owner)
         ├── friend_codes (username)
         ├─< friendships (a, b: a pair of people) and blocks (blocker, blocked)
         └─< friend_notes (sender, recipient)

  feedback ── feedback_identities    (one to one, kept apart on purpose: the board is anonymous)
  auto_guard, server_settings        (stand-alone settings tables)

  The links are by value: users.household_id = households.id, tickets.by = users.username, ...
"""


# --- opening databases ------------------------------------------------------------------
def practice_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "practice"


def is_postgres(url: str) -> bool:
    return url.startswith(("postgres://", "postgresql://", "postgresql+"))


def practice_url(data_dir: Path) -> str:
    """The practice database sits next to the real one: a SQLite file, or a second PostgreSQL
    database with "_practice" on the end of its name (NEXTBOX_PRACTICE_URL overrides)."""
    if os.environ.get("NEXTBOX_PRACTICE_URL"):
        return os.environ["NEXTBOX_PRACTICE_URL"]
    real = db.url_for(data_dir)
    if is_postgres(real):
        base, _, name = real.rpartition("/")
        name, q, query = name.partition("?")
        return f"{base}/{name}_practice{q}{query}"
    return f"sqlite:///{practice_dir(data_dir) / 'nextbox.db'}"


def practice_exists(data_dir: Path) -> bool:
    url = practice_url(data_dir)
    if not is_postgres(url):
        return Path(url.removeprefix("sqlite:///")).exists()
    try:
        with db.database(url).connect() as conn:
            return bool(conn.execute(text("SELECT COUNT(*) FROM users")).scalar())
    except Exception:
        return False


def describe_location(data_dir: Path) -> str:
    url = db.url_for(data_dir)
    if url.startswith("sqlite:///"):
        return url.removeprefix("sqlite:///")
    head, _, tail = url.partition("@")  # hide the password in postgres://user:pass@host/db
    return (head.split(":")[0] + "://…@" + tail) if tail else url


def _mask(columns: list[str], row: tuple) -> list:
    out = []
    for col, val in zip(columns, row, strict=False):
        if col in MASKED_COLUMNS and (val or val is None):  # None: the authorizer hid it
            val = "•••• (hidden)"
        elif col == "connection" and val:
            data = json.loads(val) if isinstance(val, str) else val  # 'null' for someone with no linked app
            if isinstance(data, dict):
                data = {k: v for k, v in data.items() if k != "secret"}
            val = json.dumps(data)
        elif col == "calendars" and val:
            data = json.loads(val) if isinstance(val, str) else val
            if isinstance(data, list):
                data = [{k: v for k, v in c.items() if k != "secret"} if isinstance(c, dict) else c for c in data]
            val = json.dumps(data)
        elif col in ("png", "parts") and val:
            val = f"<image, {len(val):,} bytes>"
        out.append(val)
    return out


def run_sql(data_dir: Path, sql: str, practice: bool = False, write: bool = False,
            limit: int = 200) -> tuple[list[str], list[list], str]:
    """Run one SQL statement. Read-only on the real database; writes allowed on the practice one."""
    if write and not practice:
        raise PermissionError("Changes are only allowed on the practice database (add --practice). "
                              "The real one is changed through the app, so nothing breaks.")
    engine = db.database(practice_url(data_dir) if practice else data_dir)
    with engine.connect() as conn:
        raw = conn.connection.driver_connection if engine.dialect.name == "sqlite" and not practice else None
        passed: list[tuple[int, str]] = []
        if not write and FILE_MAKERS.match(sql):
            raise PermissionError(READ_ONLY_REFUSED)
        if not write:
            if engine.dialect.name == "sqlite":
                conn.exec_driver_sql("PRAGMA query_only = ON")
            else:
                conn.exec_driver_sql("SET TRANSACTION READ ONLY")
                if not practice:  # no authorizer here: the query's plan is checked first
                    passed = _pg_guard(conn, sql)
        if raw is not None:
            raw.set_authorizer(_authorizer)
        try:
            if write or engine.dialect.name == "sqlite":  # SQLite refuses a second statement before running any
                result = conn.execute(text(sql))
                cols = list(result.keys()) if result.returns_rows else None
            else:  # PostgreSQL, read-only: one prepared statement, so nothing after a `;` ever runs
                try:
                    result = _pg_one(conn, sql)
                except Exception as exc:  # the practice database has no _pg_guard to say it first
                    if "multiple commands" not in str(exc):
                        raise
                    raise PermissionError(PG_ONE_QUERY) from None
                cols = [d.name for d in result.description] if result.description else None
            if cols is not None:
                if any(i >= len(cols) or cols[i] != name for i, name in passed):  # SELECT notes AS n
                    raise PermissionError(PG_REFUSED)
                rows = [_mask(cols, tuple(r)) for r in result.fetchmany(limit)]
                note = f"{len(rows)} row(s)" + (f" (showing the first {limit})" if len(rows) == limit else "")
            else:
                cols, rows, note = [], [], f"{result.rowcount} row(s) changed"
            if write:
                conn.commit()
            return cols, rows, note
        finally:
            if raw is not None:
                raw.set_authorizer(None)  # the connection goes back to the pool
            if not write and engine.dialect.name == "sqlite":
                conn.exec_driver_sql("PRAGMA query_only = OFF")


def format_table(cols: list[str], rows: list[list], width: int = 40) -> str:
    def cell(v) -> str:
        s = "NULL" if v is None else (json.dumps(v) if isinstance(v, (dict, list)) else str(v))
        s = s.replace("\n", " ")
        return s if len(s) <= width else s[:width - 1] + "…"
    if not cols:
        return ""
    cells = [[cell(v) for v in r] for r in rows]
    widths = [max([len(c)] + [len(r[i]) for r in cells]) for i, c in enumerate(cols)]
    line = "─┼─".join("─" * w for w in widths)
    out = [" │ ".join(c.ljust(w) for c, w in zip(cols, widths, strict=False)), line]
    out += [" │ ".join(v.ljust(w) for v, w in zip(r, widths, strict=False)) for r in cells]
    return "\n".join(out)


# --- looking around -----------------------------------------------------------------------
def tables(data_dir: Path, practice: bool = False) -> list[tuple[str, int, str]]:
    engine = db.database(practice_url(data_dir) if practice else data_dir)
    out = []
    with engine.connect() as conn:
        for name in db.metadata.tables:
            count = conn.execute(text(f'SELECT COUNT(*) FROM "{name}"')).scalar()
            out.append((name, count, TABLE_NOTES.get(name, "")))
    return out


def schema(data_dir: Path, table: str, practice: bool = False) -> str:
    if table not in db.metadata.tables:
        raise KeyError(f"no table {table!r}. Tables: {', '.join(db.metadata.tables)}")
    engine = db.database(practice_url(data_dir) if practice else data_dir)
    insp = inspect(engine)
    pk = set(insp.get_pk_constraint(table).get("constrained_columns") or [])
    lines = [f"{table}: {TABLE_NOTES.get(table, '')}", ""]
    for c in insp.get_columns(table):
        flags = ["primary key"] if c["name"] in pk else []
        if not c.get("nullable", True) and c["name"] not in pk:
            flags.append("required")
        lines.append(f"  {c['name']:<16} {c['type']!s:<14} {', '.join(flags)}")
    idx = insp.get_indexes(table)
    if idx:
        lines += ["", "  indexes (make lookups by these columns fast):"]
        lines += [f"    {i['name']}: {', '.join(i['column_names'])}" for i in idx]
    return "\n".join(lines)


# --- backups ---------------------------------------------------------------------------------------
BACKUP_NAMES = re.compile(r"^nextbox-(\d{8}-\d{6})(?:-(\d+))?\.(db|sql)$")  # what `nextbox db backup` makes, and nothing else
PG_DUMP_DONE = "-- PostgreSQL database dump complete"
BACKUP_KEEP = 14  # the daily timer (scripts/install.sh) keeps this many copies


@dataclass
class Backup:
    """One checked copy of the database, and what `nextbox db backup` says about it."""
    path: Path
    tables: int
    rows: int
    removed: list[Path] = field(default_factory=list)
    kept: int = 0
    copy: Path | None = None  # --to: the second, checked copy
    copy_bytes: int = 0
    copy_removed: list[Path] = field(default_factory=list)
    copy_error: str = ""  # --to: why the second copy couldn't be made (the first one is fine)
    hosted: bool = False

    def words(self) -> list[str]:
        out = [f"Saved {self.path}",
               f"Checked: {self.tables} tables, {self.rows:,} rows, the same as the database."]
        if self.kept:
            out.append(f"Kept the newest {_copies(self.kept)}" + _gone(self.removed))
        if self.copy is not None:
            out.append(f"Copied to {self.copy} and checked: the same {self.copy_bytes:,} bytes.")
            if self.kept:
                out.append(f"There too, kept the newest {_copies(self.kept)}" + _gone(self.copy_removed))
        if self.hosted:
            out.append(HOSTED_NOTE)
        return out


def _copies(n: int) -> str:
    return f"{n} {'copy' if n == 1 else 'copies'}"


def _gone(removed: list[Path]) -> str:
    n = len(removed)
    return f" and removed {n} older {'one' if n == 1 else 'ones'}." if n else "; nothing older to remove."


# Where disks and USB sticks appear on Linux. A --to folder under one of these whose disk isn't there is refused
# instead of made, so a copy never lands on the main disk in place of the unplugged one.
REMOVABLE_ROOTS = ("/media", "/run/media", "/mnt")
HOSTED_NOTE = ("This server's folders are temporary (emptied when it restarts or deploys), so this copy won't last: "
               "the hosting company keeps the database itself (DEPLOY.md step 6).")


def backup(data_dir: Path, keep: int | None = None, to: str | Path | None = None, hosted: bool = False,
           to_later: bool = False, name: str = "nextbox", need=None) -> Backup:
    """Copy the database safely, even while the server is running, and check the copy before saying so:
    SQLite's online backup (then PRAGMA integrity_check, and every table's row count against the database as it
    was at that moment), or pg_dump for PostgreSQL (a plain .sql file you can read and restore with psql; checked
    for its completion line and every table). A copy that fails its check is deleted and an error raised, so a
    bad backup is never left looking like a good one. `keep`: afterwards, keep only the newest `keep` copies in
    backups/ (this one included). Only files named like the ones this makes are ever removed: what a move set
    aside (before-move-*/) and anything a person put there stays.
    `to` (--to, or NEXTBOX_BACKUP_TO): also copy it to that folder (a second disk, a USB stick, a synced folder),
    checked byte for byte, and apply `keep` there too by the same name rule. The folder is checked before anything
    is made (`check_backup_to`); a copy there that fails sets `copy_error` and leaves the first copy in place.
    `to_later` (NEXTBOX_BACKUP_TO, not a typed --to): the folder is checked only after the first copy is made, so
    an unplugged USB stick at night still leaves tonight's copy in backups/ (and `copy_error` says why not there).
    `hosted`: the words add that the folder is temporary there (HOSTED_NOTE).
    `name`: what the file's name starts with (restore's safety copies: SAFETY_NAME, never counted by --keep).
    `need`: PostgreSQL, the tables the copy must have (default: all of Next Box's; check_pg_dump)."""
    if keep is not None and keep < 1:
        raise ValueError("--keep needs a number of copies to keep, 1 or more")
    wanted = to is not None and bool(str(to).strip())
    folder = check_backup_to(data_dir, to) if wanted and not to_later else None
    url = db.url_for(data_dir)
    src = None if is_postgres(url) else Path(url.removeprefix("sqlite:///"))
    if src is not None and not src.exists():
        raise RuntimeError(f"there's no database at {src} yet (Next Box hasn't run here), so there's nothing to copy")
    dest_dir = Path(data_dir) / "backups"
    dest_dir.mkdir(parents=True, exist_ok=True)  # PostgreSQL: the data folder may not be there yet
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    if src is None:
        dest = _free_name(dest_dir, f"{name}-{stamp}", ".sql")
        tables, rows = _backup_postgres(url, dest, need)
    else:
        dest = _free_name(dest_dir, f"{name}-{stamp}", ".db")
        tables, rows = _backup_sqlite(src, dest)
    report = Backup(path=dest, tables=tables, rows=rows, hosted=hosted)
    if keep is not None:
        report.removed = prune_backups(dest_dir, keep)
        report.kept = keep
    if wanted and to_later:
        try:
            folder = check_backup_to(data_dir, to)
        except ValueError as exc:
            report.copy_error = str(exc)
    if folder is not None:
        try:
            report.copy, report.copy_bytes = copy_checked(dest, folder)
        except RuntimeError as exc:
            report.copy_error = str(exc)
        else:
            if keep is not None:
                report.copy_removed = prune_backups(folder, keep)
    return report


def check_backup_to(data_dir: Path, to: str | Path) -> Path:
    """The --to folder, made if it's missing, or ValueError with one plain sentence: never / itself, never inside
    the data folder (that goes wherever the data folder goes), never a disk that isn't plugged in, and it must
    take a file. Nothing is left there: the test file is deleted at once."""
    if has_control(str(to).strip()):
        raise ValueError(BACKUP_TO_CONTROL)
    folder = Path(str(to).strip()).expanduser().resolve()
    if folder == Path(folder.anchor):
        raise ValueError(f"--to can't be {folder} itself: pick a folder on the other disk, for example "
                         "/media/mike/USB/nextbox")
    data = Path(data_dir).expanduser().resolve()
    if folder == data or data in folder.parents:
        raise ValueError(f"{folder} is inside Next Box's data folder ({data}), so one broken disk would take both "
                         "copies: pick a folder on another disk or a synced folder")
    if not folder.exists():
        there = next(p for p in folder.parents if p.exists())
        if any(there == Path(r) or Path(r) in there.parents for r in REMOVABLE_ROOTS) and not os.path.ismount(there):
            raise ValueError(f"{folder} isn't there: plug in the disk or USB stick it's on, then try again")
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ValueError(f"can't make the folder {folder} ({exc.strerror or type(exc).__name__}): pick a folder "
                             "you can write to") from exc
    if not folder.is_dir():
        raise ValueError(f"{folder} is a file, not a folder: pick a folder")
    probe = folder / f".nextbox-write-test-{os.getpid()}"
    with contextlib.suppress(OSError):  # a stale one, or something planted there: unlink never follows a link
        os.unlink(probe)
    try:
        # A new file of its own or nothing: never follows a link someone put there, never truncates a file.
        os.close(os.open(probe, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
        probe.unlink()
    except OSError as exc:
        with contextlib.suppress(OSError):
            probe.unlink()
        raise ValueError(f"can't write in {folder} ({exc.strerror or type(exc).__name__}): pick a folder you can "
                         "write to") from exc
    return folder


BACKUP_TO_CONTROL = ("the second backup folder's name has an invisible character in it (a line break, tab or other "
                     "control character): type the folder name again")


def has_control(text: str) -> bool:
    """A control character (a line break, CR, tab, NUL, DEL ...): never part of a folder name Next Box accepts."""
    return any(ord(c) < 32 or ord(c) == 127 for c in text)


def backup_unit_line(to: str, data_dir: Path | None = None) -> str:
    """The line scripts/install.sh adds to nextbox-backup.service for NEXTBOX_BACKUP_TO: the service may write only
    in the data folder (ProtectSystem=strict), so the second folder is allowed by name. Quoted (a space in a folder
    name is fine), % doubled (systemd's specifiers), and "-" so an unplugged disk doesn't stop the service: the
    copy in backups/ is still made. Empty when there's no second folder. With `data_dir`, the folder is made now
    if it can be (check_backup_to; a refusal is left for doctor and the backup itself to say)."""
    raw = str(to or "").strip()
    if not raw or has_control(raw):  # systemd ends a line at CR too: no control character ever reaches the unit
        return ""
    if data_dir is not None:
        with contextlib.suppress(ValueError, OSError):
            check_backup_to(data_dir, raw)
    folder = str(Path(raw).expanduser().resolve())
    esc = folder.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return f'ReadWritePaths="-{esc}"'


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_checked(src: Path, folder: Path) -> tuple[Path, int]:
    """Copy one backup into `folder` under the same name (-2, -3 ... if that's taken), check it (same size and
    SHA-256, read back after it was flushed to the disk) and only then give it its name. Returns (copy, size).
    A copy that doesn't match is deleted and RuntimeError says so; the first copy is never touched."""
    m = BACKUP_NAMES.match(src.name)
    dest = folder / src.name
    if os.path.lexists(dest):
        dest = _free_name(folder, f"nextbox-{m.group(1)}" if m else src.stem, src.suffix)
    part = folder / f".{dest.name}.partial"  # never named like a backup, so --keep never counts it
    try:
        size, want = src.stat().st_size, _sha256(src)
        with contextlib.suppress(FileNotFoundError):  # a stale one, or a planted link: unlink removes the link itself
            os.unlink(part)
        # "x": a new file or nothing, so a link put there (a shared or synced folder) is never followed.
        with open(src, "rb") as fi, open(part, "xb") as fo:
            shutil.copyfileobj(fi, fo, 1 << 20)
            fo.flush()
            os.fsync(fo.fileno())
            with contextlib.suppress(AttributeError, OSError):  # read it back from the disk, not from memory
                os.posix_fadvise(fo.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        if part.stat().st_size != size or _sha256(part) != want:
            part.unlink(missing_ok=True)
            raise RuntimeError(f"the copy in {folder} didn't match, so it was deleted (the copy in backups/ is "
                               "fine). Try again; if it fails again, try another disk")
        with contextlib.suppress(OSError):  # a USB stick's FAT has no file permissions
            part.chmod(0o600)
        os.replace(part, dest)
    except OSError as exc:
        if not isinstance(exc, FileExistsError):  # FileExistsError: what's there now isn't ours to delete
            part.unlink(missing_ok=True)
        raise RuntimeError(f"couldn't copy it to {folder} ({exc.strerror or type(exc).__name__}); the copy in "
                           "backups/ is fine") from exc
    return dest, size


def _free_name(folder: Path, stem: str, suffix: str) -> Path:
    """nextbox-<stamp>.db, or -2, -3 ... when a copy was made the same second (never over a file, nor a link)."""
    dest = folder / f"{stem}{suffix}"
    n = 2
    while os.path.lexists(dest):
        dest = folder / f"{stem}-{n}{suffix}"
        n += 1
    return dest


def _sqlite_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Rows in every table of a SQLite database (SQLite's own and the test-database marker left out)."""
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' "
                                        "AND name NOT LIKE 'sqlite_%' ORDER BY name")
             if r[0] != db.TEST_DATABASE_MARKER]
    return {n: conn.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0] for n in names}


def _backup_sqlite(src: Path, dest: Path) -> tuple[int, int]:
    """One read transaction on the source: the counts and the copy see the same moment, whatever the server
    writes meanwhile. Then the copy is opened on its own and checked."""
    _new_private_file(dest)
    try:
        with contextlib.closing(sqlite3.connect(src, isolation_level=None)) as s:
            s.execute("BEGIN")
            try:
                expected = _sqlite_counts(s)
                with contextlib.closing(sqlite3.connect(dest, isolation_level=None)) as d:
                    s.backup(d)  # SQLite's online backup: a consistent copy without stopping anything
                    d.execute("PRAGMA journal_mode=DELETE")  # one plain file, safe to copy anywhere on its own
            finally:
                s.rollback()
        dest.chmod(0o600)
        with contextlib.closing(sqlite3.connect(dest)) as c:
            verdict = c.execute("PRAGMA integrity_check").fetchone()[0]
            got = _sqlite_counts(c)
    except sqlite3.Error as exc:
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"couldn't copy the database ({type(exc).__name__})") from exc
    if verdict != "ok" or got != expected:
        dest.unlink(missing_ok=True)
        raise RuntimeError("the copy didn't match the database, so it was deleted. Try again; if it fails again, "
                           "check the database with: .venv/bin/nextbox doctor")
    return len(got), sum(got.values())


def _new_private_file(dest: Path) -> None:
    """Make `dest` as a new empty file only this user can read: never through a link planted there."""
    try:
        os.close(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
    except OSError as exc:
        raise RuntimeError(f"couldn't make {dest} ({exc.strerror or type(exc).__name__})") from exc


def _conninfo_value(value) -> str:
    """One libpq conninfo value, quoted ('...' with backslash and quote escaped) so nothing in it can split it."""
    value = value[-1] if isinstance(value, tuple) else value
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"


def pg_conninfo(url: str) -> tuple[str, str]:
    """DATABASE_URL as one libpq conninfo string and its password (or ""). Everything but the password goes in the
    conninfo, with the URL's own settings such as sslmode=require and sslrootcert (dropping them would let the client
    fall back to sslmode=prefer). The password is for PGPASSWORD only, never a command line."""
    u = make_url(url)
    query = dict(u.query)
    password = query.pop("password", None)
    if isinstance(password, tuple):
        password = password[-1]
    if u.password is not None:
        password = u.password
    parts = {}
    if u.host or "host" not in query:
        parts["host"] = u.host or "127.0.0.1"
    if u.port or "port" not in query:
        parts["port"] = u.port or 5432
    if u.username:
        parts["user"] = u.username
    if u.database:
        parts["dbname"] = u.database
    parts.update(query)
    return " ".join(f"{key}={_conninfo_value(value)}" for key, value in parts.items()), password or ""


def pg_dump_args(url: str) -> tuple[list[str], dict[str, str]]:
    """pg_dump's command line and the extra environment for DATABASE_URL. Everything goes in one --dbname=<conninfo>
    (so a database name can never be read as an option); the password goes only in PGPASSWORD (pg_conninfo)."""
    conninfo, password = pg_conninfo(url)
    return ["pg_dump", "--no-owner", f"--dbname={conninfo}"], {"PGPASSWORD": password}


def _backup_postgres(url: str, dest: Path, need=None) -> tuple[int, int]:
    if not shutil.which("pg_dump"):
        raise RuntimeError("pg_dump isn't installed (sudo apt install postgresql-client)")
    args, extra = pg_dump_args(url)
    env = {**os.environ, **extra}  # the password never on the command line
    _new_private_file(dest)
    try:
        with open(dest, "w") as fh:
            r = subprocess.run(args, stdout=fh, stderr=subprocess.PIPE, text=True, env=env, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"pg_dump didn't finish ({type(exc).__name__})") from exc
    if r.returncode != 0:
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"pg_dump failed: {mask_secret(r.stderr.strip()[:300], url)}")
    dest.chmod(0o600)
    with open(dest, errors="replace") as fh:
        tables, rows = check_pg_dump(fh, need)
    if tables is None:
        dest.unlink(missing_ok=True)
        raise RuntimeError("the copy wasn't complete, so it was deleted. Try again; if it fails again, check the "
                           "database with: .venv/bin/nextbox doctor")
    return tables, rows


_PG_TABLE = re.compile(r'^(?:"?(\w+)"?\.)?"?(\w+)"?')


def _pg_table(text: str) -> tuple[str, str]:
    """(schema, table) from the start of `public.users (...` or `"public"."users" ...` in a dump."""
    m = _PG_TABLE.match(text)
    return (m.group(1) or "", m.group(2)) if m else ("", "")


@dataclass
class DumpContents:
    """What a plain pg_dump holds: whether it finished (its completion line), the tables it makes (schema, name)
    and the rows it copies into each. The test-database marker is left out of both."""
    done: bool = False
    tables: dict[str, str] = field(default_factory=dict)  # name -> schema
    rows: dict[str, int] = field(default_factory=dict)    # name -> rows copied
    columns: dict[str, set[str]] = field(default_factory=dict)  # name -> the columns its COPY line names
    marker: str | None = None  # the schema of the test-database marker, when the dump makes it (a test database's)

    @property
    def total_rows(self) -> int:
        return sum(self.rows.values())


def read_pg_dump(lines) -> DumpContents:
    """Read a plain pg_dump line by line (a dump with photos in it is big). COPY's text format writes one line per
    row (a newline inside a value is written as \\n), ended by a line holding only \\."""
    out = DumpContents()
    copying = None
    for line in lines:
        line = line.rstrip("\n")
        if copying is not None:
            if line == "\\.":
                copying = None
            elif copying != db.TEST_DATABASE_MARKER:
                out.rows[copying] = out.rows.get(copying, 0) + 1
        elif line.startswith("COPY ") and line.endswith(" FROM stdin;"):
            copying = _pg_table(line[len("COPY "):])[1]
            if copying != db.TEST_DATABASE_MARKER:
                out.rows.setdefault(copying, 0)
                _, _, cols = line[:-len(" FROM stdin;")].partition(" (")
                out.columns[copying] = {c.strip().strip('"') for c in cols.rstrip(")").split(",") if c.strip()}
        elif line.startswith("CREATE TABLE "):
            schema, name = _pg_table(line[len("CREATE TABLE "):])
            if name == db.TEST_DATABASE_MARKER:
                out.marker = schema
            elif name:
                out.tables[name] = schema
        elif line.startswith(PG_DUMP_DONE):
            out.done = True
    return out


def check_pg_dump(lines, need=None) -> tuple[int | None, int]:
    """A plain pg_dump, read line by line: its completion line must be there and every table in `need` (default:
    every table Next Box has) must be created in it. Returns (tables, rows copied) or (None, 0) when it isn't a
    complete copy. The test-database marker (db.TEST_DATABASE_MARKER) is never counted."""
    found = read_pg_dump(lines)
    need = set(db.metadata.tables) if need is None else set(need)
    if not found.done or not need <= set(found.tables):
        return None, 0
    return len(found.tables), found.total_rows


def list_backups(dest_dir: Path) -> list[Path]:
    """The copies `nextbox db backup` made, newest first (their names carry the time)."""
    if not dest_dir.is_dir():
        return []
    found = [(m.group(1), int(m.group(2) or 0), p) for p in dest_dir.iterdir()
             if p.is_file() and (m := BACKUP_NAMES.match(p.name))]
    return [p for _, _, p in sorted(found, key=lambda x: x[:2], reverse=True)]


def prune_backups(dest_dir: Path, keep: int) -> list[Path]:
    """Remove every copy but the newest `keep`. Returns what was removed."""
    gone = []
    for old in list_backups(dest_dir)[keep:]:
        old.unlink()
        gone.append(old)
    return gone


# --- restoring a backup (`nextbox db restore`) -----------------------------------------------------------------
SQLITE_HEADER = b"SQLite format 3\x00"
# What every Next Box database has had since its first version: a backup without them isn't a Next Box backup. A
# backup from an older Next Box may lack tables added since (2.3.0 had no print_jobs); Next Box makes those, empty,
# when it starts.
CORE_TABLES = ("households", "users")
# ... and these columns of them (newer columns are added when Next Box starts: db._add_missing_columns).
CORE_COLUMNS = {"households": ("id", "name"), "users": ("username", "household_id", "hash")}
# Restore's safety copies, in backups/ beside the nightly ones but never named like them (BACKUP_NAMES), so
# `nextbox db backup --keep` never counts or removes them.
SAFETY_NAME = "nextbox-before-restore"
NO_PSQL = "psql isn't installed, and restoring a PostgreSQL backup needs it: sudo apt install postgresql-client"


@dataclass
class BackupFile:
    """A backup checked before it's restored: its kind ("sqlite" or "postgresql"), its tables and rows."""
    path: Path
    kind: str
    rows: dict[str, int]                      # table -> rows
    schemas: dict[str, str] = field(default_factory=dict)  # PostgreSQL: table -> schema, as the dump makes it
    marker: str | None = None  # PostgreSQL: the dump makes the test-database marker too (in this schema)

    @property
    def tables(self) -> int:
        return len(self.rows)

    @property
    def total(self) -> int:
        return sum(self.rows.values())

    def missing(self) -> list[str]:
        """Next Box's tables this backup doesn't have (it's from an older Next Box)."""
        return [t for t in db.metadata.tables if t not in self.rows]


@dataclass
class Restored:
    backup: BackupFile
    safety: Backup | None
    rows: dict[str, int]          # what the database holds now, for the backup's tables
    owners: list[str] = field(default_factory=list)  # PostgreSQL: tables owned by another role than the app's

    def differences(self) -> list[str]:
        out = []
        for table, want in self.backup.rows.items():
            got = self.rows.get(table)
            if got is None:
                out.append(f"{table} isn't there (the backup has {_plural(want, 'row')})")
            elif got != want:
                out.append(f"{table} has {_plural(got, 'row')} (the backup has {want})")
        return out


def _missing_columns(path: Path, columns: dict[str, set[str]]) -> None:
    """ValueError when a core table lacks one of Next Box's core columns (CORE_COLUMNS): a foreign database."""
    for table, want in CORE_COLUMNS.items():
        if table in columns and (lack := [c for c in want if c not in columns[table]]):
            raise ValueError(f"{path} isn't a Next Box backup (its {table} table has no {', '.join(lack)})")


def backup_kind(path: Path) -> str:
    """"sqlite" for a SQLite file, else "postgresql" (a plain-text pg_dump, checked by check_restore)."""
    with open(path, "rb") as fh:
        return "sqlite" if fh.read(len(SQLITE_HEADER)) == SQLITE_HEADER else "postgresql"


def check_restore(path: Path) -> BackupFile:
    """Look at a backup before restoring it: a SQLite copy must pass PRAGMA integrity_check and have Next Box's core
    tables; a PostgreSQL copy (a plain pg_dump) must have its completion line and the core tables. ValueError with
    one plain sentence when it isn't a backup that can be restored."""
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"there's no file at {path}")
    try:
        kind = backup_kind(path)
    except OSError as exc:
        raise ValueError(f"can't read {path} ({exc.strerror or type(exc).__name__})") from exc
    if kind == "sqlite":
        try:
            with contextlib.closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as c:
                verdict = c.execute("PRAGMA integrity_check").fetchone()[0]
                rows = _sqlite_counts(c) if verdict == "ok" else {}
                columns = {t: {r[1] for r in c.execute(f'PRAGMA table_info("{t}")')} for t in CORE_TABLES if t in rows}
        except sqlite3.Error as exc:
            raise ValueError(f"{path} is damaged: SQLite can't read it ({type(exc).__name__})") from exc
        if verdict != "ok":
            raise ValueError(f"{path} is damaged: SQLite's integrity check failed, so it can't be restored")
        if not set(CORE_TABLES) <= set(rows):
            raise ValueError(f"{path} isn't a Next Box backup (it has no users or households table)")
        _missing_columns(path, columns)
        return BackupFile(path, kind, rows)
    try:
        with open(path, errors="replace") as fh:
            found = read_pg_dump(fh)
    except OSError as exc:
        raise ValueError(f"can't read {path} ({exc.strerror or type(exc).__name__})") from exc
    if not found.done:
        raise ValueError(f"{path} isn't a complete PostgreSQL backup (its last line, \"{PG_DUMP_DONE}\", isn't "
                         "there: it was cut off, or it isn't a backup at all), so it can't be restored")
    if not set(CORE_TABLES) <= set(found.tables):
        raise ValueError(f"{path} isn't a Next Box backup (it has no users or households table)")
    _missing_columns(path, found.columns)
    return BackupFile(path, kind, {t: found.rows.get(t, 0) for t in found.tables}, dict(found.tables), found.marker)


def database_counts(data_dir: Path) -> dict[str, int] | None:
    """Rows in each table of the database Next Box uses here (Next Box's own tables, plus any other table in a
    SQLite file; never the test-database marker). None when there's no database yet: no SQLite file, or none of
    Next Box's tables in PostgreSQL (a new, empty database)."""
    url = db.url_for(data_dir)
    if not is_postgres(url):
        path = Path(url.removeprefix("sqlite:///"))
        if not path.exists():
            return None
        with contextlib.closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)) as c:
            return _sqlite_counts(c)
    return _pg_counts(url, list(db.metadata.tables)) or None


def _pg_counts(url: str, names) -> dict[str, int]:
    """Rows in each of these tables that exists (opened without making any table, unlike db.database)."""
    from sqlalchemy import create_engine
    engine = create_engine(db._engine_url(url))
    try:
        with engine.connect() as conn:
            have = set(inspect(conn).get_table_names())
            return {n: conn.execute(text(f'SELECT COUNT(*) FROM "{n}"')).scalar() or 0 for n in names if n in have}
    finally:
        engine.dispose()


def restore(data_dir: Path, source: BackupFile, safety: bool = True) -> Restored:
    """Put a checked backup (check_restore) in place of the database Next Box uses here. Next Box must be stopped
    (the CLI checks). First a safety copy of the current database (backup(): checked, in backups/ as
    SAFETY_NAME-<time>, never pruned by --keep; of the tables it has, so an older or half-made database is copied
    too; none when there's no database yet), so a mistaken restore can be undone; no safety copy, no restore. Then:
    - SQLite: the backup is copied next to nextbox.db, checked, and put in its place in one step (os.replace), with
      the old -wal/-shm files removed first (SQLite would apply a stale -wal to the new file); private (600).
    - PostgreSQL: one psql run, all or nothing (--single-transaction, ON_ERROR_STOP): drop Next Box's tables (and
      any other table the dump makes), then run the dump. The same connection as pg_dump (pg_conninfo: one --dbname,
      the password only in PGPASSWORD); -X so no ~/.psqlrc. The dump was made with --no-owner, so the tables belong
      to the role psql signs in as: the app's own (checked: `owners`).
    The test-database marker (db.TEST_DATABASE_MARKER) never comes through a restore, and one already there goes.
    Ctrl+C before the backup is in place: RuntimeError saying nothing was changed.
    Afterwards every table's rows are counted again and compared with the backup (Restored.differences)."""
    url = db.url_for(data_dir)
    kind = "postgresql" if is_postgres(url) else "sqlite"
    if source.kind != kind:
        here = "PostgreSQL (DATABASE_URL in .env)" if kind == "postgresql" else "a SQLite file"
        raise RuntimeError(f"that's a {'SQLite' if source.kind == 'sqlite' else 'PostgreSQL'} backup, but Next Box "
                           f"here uses {here}: restore a backup of the same kind")
    if kind == "postgresql" and not shutil.which("psql"):
        raise RuntimeError(NO_PSQL)
    target = None if kind == "postgresql" else Path(url.removeprefix("sqlite:///"))
    if target is not None and target.exists() and target.resolve() == source.path.resolve():
        raise RuntimeError("that file is the database itself, not a backup of it")
    db.reset_engines()  # no pooled connection in this process keeps the old database open
    made = None
    if safety:
        try:
            have = database_counts(data_dir)
            if have is not None:
                made = backup(data_dir, name=SAFETY_NAME, need=set(have) if target is None else None)
        except KeyboardInterrupt:
            raise RuntimeError("stopped (Ctrl+C) while making the safety copy, so nothing was restored") from None
        except Exception as exc:
            raise RuntimeError(f"couldn't make a safety copy of the current database first ({mask_secret(exc, url)}), "
                               "so nothing was restored") from exc
    if target is None:
        rows, owners = _restore_postgres(url, source)
    else:
        rows, owners = _restore_sqlite(target, source), []
    db.reset_engines()
    return Restored(backup=source, safety=made, rows=rows, owners=owners)


def _restore_sqlite(target: Path, backup: BackupFile) -> dict[str, int]:
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.parent / f".{target.name}.restoring"
    with contextlib.suppress(FileNotFoundError):
        os.unlink(part)
    try:
        _new_private_file(part)
        with open(backup.path, "rb") as fi, open(part, "wb") as fo:
            shutil.copyfileobj(fi, fo, 1 << 20)
            fo.flush()
            os.fsync(fo.fileno())
        with contextlib.closing(sqlite3.connect(part, isolation_level=None)) as c:
            c.execute("PRAGMA journal_mode=DELETE")  # one plain file: nothing of it waits in a -wal beside it
            c.execute(f'DROP TABLE IF EXISTS "{db.TEST_DATABASE_MARKER}"')  # a test database's backup: not any more
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or _sqlite_counts(c) != backup.rows:
                raise RuntimeError("the copy of the backup didn't match it, so nothing was restored. Try again")
    except (OSError, sqlite3.Error) as exc:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"couldn't copy the backup ({getattr(exc, 'strerror', None) or type(exc).__name__}), "
                           "so nothing was restored") from exc
    except RuntimeError:
        part.unlink(missing_ok=True)
        raise
    except KeyboardInterrupt:
        part.unlink(missing_ok=True)
        raise RuntimeError("stopped (Ctrl+C) before the backup was put in place, so nothing was changed") from None
    # The safety copy holds what was in the old -wal too (SQLite's online backup reads through it), so the old
    # -wal and -shm can go: left there, SQLite would apply the old database's changes to the restored file.
    for suffix in ("-wal", "-shm", "-journal"):
        Path(f"{target}{suffix}").unlink(missing_ok=True)
    os.replace(part, target)
    target.chmod(0o600)
    with contextlib.closing(sqlite3.connect(f"{target.resolve().as_uri()}?mode=ro", uri=True)) as c:
        if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("the restored database failed SQLite's integrity check: restore the safety copy")
        return _sqlite_counts(c)


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _restore_postgres(url: str, backup: BackupFile) -> tuple[dict[str, int], list[str]]:
    conninfo, password = pg_conninfo(url)
    # Next Box's tables where it made them (the default schema), the test-database marker, and every table the dump
    # makes, as the dump names it (the marker too, when a test database's dump makes it). Nothing else is dropped.
    # No NOTICEs ("table ... does not exist, skipping"): psql's error, if any, is what's left to show.
    marker = _quote_ident(db.TEST_DATABASE_MARKER)
    drops = [_quote_ident(t) for t in db.metadata.tables] + [marker]
    made = dict(backup.schemas)
    if backup.marker is not None:
        made[db.TEST_DATABASE_MARKER] = backup.marker
    drops += [(_quote_ident(schema) + "." if schema else "") + _quote_ident(t) for t, schema in made.items()]
    drop_sql = "SET client_min_messages = warning;" + "".join(f"DROP TABLE IF EXISTS {n};"
                                                              for n in dict.fromkeys(drops))
    # After the dump (which empties search_path): a test database's dump made the marker again, so it goes again,
    # in the same transaction. A real database restored from a test database's backup is never marked.
    unmark = "RESET search_path;" + (f"DROP TABLE IF EXISTS {_quote_ident(backup.marker)}.{marker};"
                                     if backup.marker else "") + f"DROP TABLE IF EXISTS {marker};"
    args = ["psql", f"--dbname={conninfo}", "-X", "-q", "-v", "ON_ERROR_STOP=1", "--single-transaction",
            "-c", drop_sql, "-f", str(backup.path), "-c", unmark]
    env = {**os.environ, "PGPASSWORD": password}
    try:
        r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, timeout=3600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"psql didn't finish ({type(exc).__name__}); nothing was changed (it's all or nothing)") \
            from exc
    except KeyboardInterrupt:  # psql is stopped too (subprocess.run kills it), before its COMMIT
        raise RuntimeError("stopped (Ctrl+C) while psql ran, so nothing was changed (it's all or nothing)") from None
    if r.returncode != 0:
        lines = (r.stderr or r.stdout).strip().splitlines()
        errors = [line for line in lines if "ERROR:" in line or "FATAL:" in line] or lines[-3:]
        said = mask_secret(" ".join(errors)[:400], url)
        raise RuntimeError(f"psql stopped, so nothing was changed (it's all or nothing). It said: {said}")
    from sqlalchemy import create_engine
    engine = create_engine(db._engine_url(url))
    try:
        with engine.connect() as conn:
            me = conn.execute(text("SELECT current_user")).scalar()
            owned = dict(conn.execute(text("SELECT tablename, tableowner FROM pg_tables "
                                           "WHERE schemaname = current_schema()")).all())
    finally:
        engine.dispose()
    owners = sorted(t for t in backup.rows if t in owned and owned[t] != me)
    return _pg_counts(url, list(backup.rows)), owners


# --- the practice database ---------------------------------------------------------------
TASKS = ["Water the plants", "Call the dentist", "Pay water bill", "Pick up prescription",
         "Renew car registration", "Take out recycling", "Email the landlord", "Return library books",
         "Order printer labels", "Book haircut", "Clean gutters", "Buy birthday card", "Fix squeaky door",
         "Schedule car inspection", "Send invoice", "Plan weekend trip", "Defrost freezer", "Back up laptop"]


def build_practice(data_dir: Path, seed: int = 7) -> dict:
    """A separate, throwaway database with realistic fake data to learn SQL on."""
    from .auth import Accounts
    from .config import Settings
    from .events import ServerSettings
    from .feedback import Feedback
    from .printers import Printers
    from .store import Store

    rnd = random.Random(seed)
    pdir = practice_dir(data_dir)
    url = practice_url(data_dir)
    if pdir.exists():
        shutil.rmtree(pdir)
    pdir.mkdir(parents=True)
    if is_postgres(url):  # start clean: drop every table in the practice database, then rebuild
        db.metadata.drop_all(db.database(url))
    db.reset_engines()
    accounts, store = Accounts(url), Store(pdir, url=url)
    printers, feedback = Printers(url, Settings(data_dir=pdir)), Feedback(url)
    ServerSettings(url).update({"announcement": "Welcome to the practice database!"})

    homes = {"The Rivera house": ["ana", "luis", "sofia"], "Chen family": ["mei", "wen"],
             "Pat's apartment": ["pat"], "Office crew": ["jordan", "sam", "taylor"]}
    people = []
    first = True
    for home, names in homes.items():
        hid = accounts.create_household(home)
        for i, name in enumerate(names):
            role = "superadmin" if first else ("admin" if i == 0 else "user")
            first = False
            accounts.create(name, "practice-password", role=role, household_id=hid,
                            email=f"{name}@example.com", beta=rnd.random() < 0.3)
            people.append((name, hid))
        printers.add({"name": "Kitchen", "driver": "escpos", "address": "192.168.1.60"}, hid)
        if rnd.random() < 0.6:
            printers.add({"name": "Red roll", "driver": "zpl", "address": "192.168.1.70", "stock_color": "red"}, hid)
        accounts.create_invite(hid, names[0])

    now = datetime.now()
    kinds = [("today", "today"), ("today", "overdue"), ("list", "list"), ("task", "task"), ("text", "note")]
    for name, hid in people:
        for day in range(30):
            if rnd.random() < 0.55:
                continue
            when = (now - timedelta(days=day, hours=rnd.randint(0, 10), minutes=rnd.randint(0, 59)))
            kind, reason = rnd.choice(kinds)
            label_id = store.new_id(when.date())
            picked = rnd.sample(TASKS, rnd.randint(1, 6)) if kind != "text" else []
            manifest = [{"row": n + 1, "task_id": f"t{rnd.randint(1000, 9999)}", "content": t,
                         "due_date": (when.date() - timedelta(days=rnd.randint(0, 4))).isoformat(),
                         "is_recurring": rnd.random() < 0.2} for n, t in enumerate(picked)]
            record = {"id": label_id, "kind": kind, "reason": reason, "title": kind.title(),
                      "source": rnd.choice(["manual", "manual", "auto"]), "dry_run": rnd.random() < 0.3,
                      "by": name, "household_id": hid,
                      "printer": {"id": "p", "name": "Kitchen", "color": "white"},
                      "created_at": when.isoformat(timespec="seconds"), "png": "", "manifest": manifest}
            store.save_printed(record)
            if manifest and rnd.random() < 0.35:
                applied = [{**m, "mark": rnd.choice(["done", "tomorrow"]), "confidence": round(rnd.uniform(.7, .99), 2)}
                           for m in manifest[:rnd.randint(0, len(manifest))]]
                store.save_scan({"id": store.new_id(when.date()), "by": name, "household_id": hid,
                                 "created_at": (when + timedelta(hours=3)).isoformat(timespec="seconds"),
                                 "label_id": label_id, "applied": applied, "needs_confirmation": [],
                                 "ignored": [], "errors": []})
    with db.database(url).begin() as conn:  # spread the activity log over the month too
        for name, hid in people:
            for _ in range(rnd.randint(10, 40)):
                ts = time.time() - rnd.uniform(0, 30 * 86400)
                action = rnd.choice(["login", "print_today_manual", "print_list", "scan", "settings", "connect"])
                ok = rnd.random() > 0.08
                conn.execute(db.events.insert().values(
                    ts=ts, user=name, household_id=hid, kind="auth" if action == "login" else ("activity" if ok else "error"),
                    action=action, ok=ok, detail={"ms": rnd.randint(40, 900)},
                    error=None if ok else "Todoist didn't answer"))
    from .mylist import LocalTasks, Tags
    for name, hid in people:  # everyone's built-in list, with tags
        Tags(url, name).all()
        mine = LocalTasks(url, name, hid)
        for task in rnd.sample(TASKS, rnd.randint(3, 8)):
            due = (datetime.now() + timedelta(days=rnd.randint(-4, 6))).date().isoformat() if rnd.random() < 0.75 else None
            t = mine.create({"content": task, "due_date": due, "priority": rnd.choice([1, 1, 1, 3, 4]),
                             "tags": rnd.sample(["urgent", "errand", "call", "home", "work"], rnd.randint(0, 2)),
                             "minutes": rnd.choice([None, 5, 15, 30, 60]),
                             "steps": ["Get started", "Finish it"] if rnd.random() < 0.3 else []})
            if rnd.random() < 0.25:
                mine.close_task(t["id"])
    for msg in ["Love the red labels for overdue stuff!", "Scanning missed a checkmark on row 3",
                "Can it print my grocery list sorted by aisle?", "The setup screen was confusing"]:
        feedback.submit(mode="open", kind="other", page="print", rating=rnd.randint(2, 5), fields={},
                        message=msg, who=rnd.choice(people)[0], ip="192.168.1.20", agent="Practice phone",
                        names=[], enforce_limit=False)
    counts = {name: count for name, count, _ in tables(data_dir, practice=True)}
    db.reset_engines()
    return counts


# --- moving to another database ----------------------------------------------------------------
# Rows at a time from a table with pictures in it (journal photos are up to about 2 MB each). Measured with 70 x 2 MB
# photos on PostgreSQL: 500 at a time peaked at 496 MB for `nextbox move pack`, 5 at a time at 205 MB (scrypt's own
# 128 MiB included), and fewer didn't help.
BINARY_BATCH = 5


def batch_for(table, batch: int) -> int:
    """How many rows to hold at once: few for tables with pictures (journal, tickets), so a copy of a
    database full of journal photos never needs much memory."""
    if any(isinstance(col.type, db.LargeBinary) for col in table.columns):
        return max(1, min(batch, BINARY_BATCH))
    return batch


# --- copying into another database: PostgreSQL at home (scripts/setup-postgres.sh) or at a hosting company
# (scripts/cloud-migrate.sh, DEPLOY.md) -----------------------------------------------------------------------
LOCAL_HOSTS = {"", "localhost", "127.0.0.1", "::1"}
# Tables Next Box fills by itself the first time it starts: its one-time clean-up flags (upkeep, `_upkeep:*` in
# server_settings), the activity log and the automatic print's day. A hosted Next Box that was started once but
# never had an account holds only these; the copy replaces them with the home database's own.
BOOKKEEPING = ("events", "server_settings", "auto_guard")
PEOPLE_WORDS = {"users": "account", "households": "household", "tasks": "My list task", "journal": "journal page",
                "tickets": "ticket", "scans": "read-back", "printers": "printer", "friend_notes": "friends' note",
                "wins": "win", "invites": "invite", "sessions": "signed-in device", "tags": "tag"}
NOT_A_URL = ("That doesn't look like a database address. It should start with postgresql:// "
             "(on Render: the database page → Connect → External Database URL).")
_URL_IN_TEXT = re.compile(r"(?:postgres(?:ql)?|sqlite)(?:\+\w+)?://\S+")
_BACKGROUND = re.compile(r"\s*\(Background on this error at: \S+\)")


def _plural(n: int, word: str) -> str:
    return f"1 {word}" if n == 1 else f"{n} {word}s"


def what_is_there(rows: dict) -> str:
    """'3 accounts, 12 My list tasks and 1 journal page' from {table: rows}: accounts first, then the rest."""
    parts = [_plural(rows[t], word) for t, word in PEOPLE_WORDS.items() if rows.get(t)]
    parts += [f"{n} rows in {t}" for t, n in rows.items() if n and t not in PEOPLE_WORDS and t not in BOOKKEEPING]
    if not parts:
        return "nothing"
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def cloud_url(url: str) -> str:
    """A database address as a hosting company gives it, ready for Next Box: `postgres://` (Render, Heroku) becomes
    `postgresql://`, and `sslmode=require` is added when the server is on another computer and the address doesn't
    say (hosting companies refuse unencrypted connections). An address that can't be read is refused with a plain
    sentence that never repeats it (it holds the password)."""
    url = (url or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    try:
        parsed = make_url(url)
        backend = parsed.get_backend_name()
    except Exception:
        raise ValueError(NOT_A_URL) from None
    if backend == "postgresql":
        if (parsed.host or "") not in LOCAL_HOSTS and "sslmode" not in parsed.query:
            parsed = parsed.update_query_dict({"sslmode": "require"})
    elif backend != "sqlite":
        raise ValueError(f"That isn't a PostgreSQL address (it starts with {backend}). {NOT_A_URL}")
    return parsed.render_as_string(hide_password=False)


def mask_secret(message, url: str = "") -> str:
    """An error's words with any database address and its password blanked, so what a server or a library said
    can be shown without ever showing the password (SQLAlchemy's "Background on this error" link goes too)."""
    words = str(getattr(message, "orig", None) or message)
    if url:
        words = words.replace(url, "<database address>")
        try:
            password = make_url(url).password
        except Exception:
            password = None
        if password:
            from urllib.parse import quote
            for form in {password, quote(password, safe="")}:
                words = words.replace(form, "<password>")
    words = _URL_IN_TEXT.sub("<database address>", words)
    return _BACKGROUND.sub("", words).strip()


def check_target(url: str) -> dict:
    """`nextbox db copy-to --check`: connect and look, copy nothing, create nothing. The answer:
    reachable (bool) and, when not, problem (the server's words, masked); server ("PostgreSQL 16.15" or "SQLite");
    ssl (True/False, None for SQLite); tables (how many of Next Box's exist); rows ({table: n} for those with rows);
    bookkeeping (rows in BOOKKEEPING tables only: a Next Box that started once); empty (no people's data)."""
    from sqlalchemy import create_engine
    report = {"reachable": False, "server": "", "ssl": None, "tables": 0, "rows": {}, "bookkeeping": 0, "empty": True}
    engine = create_engine(db._engine_url(url))
    try:
        with engine.connect() as conn:
            report["reachable"] = True
            if engine.dialect.name == "postgresql":
                version = str(conn.execute(text("SELECT version()")).scalar() or "PostgreSQL")
                report["server"] = " ".join(version.split()[:2])
                try:
                    report["ssl"] = bool(conn.execute(
                        text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")).scalar())
                except Exception:
                    report["ssl"] = None
            else:
                report["server"] = "SQLite"
            have = set(inspect(engine).get_table_names())
            for table in db.metadata.sorted_tables:
                if table.name not in have:
                    continue
                report["tables"] += 1
                n = conn.execute(select(func.count()).select_from(table)).scalar() or 0
                if n:
                    report["rows"][table.name] = n
                    if table.name in BOOKKEEPING:
                        report["bookkeeping"] += n
                    else:
                        report["empty"] = False
    except Exception as exc:
        report["problem"] = mask_secret(exc, url)
    finally:
        engine.dispose()
    return report


def describe_check(report: dict) -> list[str]:
    """The --check report, one plain line per question. Never the address."""
    if not report["reachable"]:
        return [f"Reachable:  no. {report.get('problem', '')}".rstrip(),
                "Check the address (on Render: the database page → Connect → External Database URL) and that this "
                "computer is online. Nothing was copied."]
    lines = [f"Reachable:  yes ({report['server']})"]
    if report["ssl"] is None and report["server"] == "SQLite":
        lines.append("Encrypted:  not needed (a file on this computer)")
    elif report["ssl"]:
        lines.append("Encrypted:  yes (SSL)")
    elif report["ssl"] is None:
        lines.append("Encrypted:  couldn't tell")
    else:
        lines.append("Encrypted:  NO. Add ?sslmode=require to the end of the address.")
    if not report["empty"]:
        lines.append(f"Empty:      NO. It already has {what_is_there(report['rows'])}. "
                     "Copy only into an empty database: nothing would be copied.")
    elif report["bookkeeping"]:
        lines.append(f"Empty:      yes. Next Box started there once and left {report['bookkeeping']} bookkeeping "
                     "rows (its own start-up notes, no accounts); the copy replaces them.")
    elif report["tables"]:
        lines.append("Empty:      yes. Next Box's tables are there with nothing in them.")
    else:
        lines.append("Empty:      yes. Next Box's tables aren't there yet; the copy makes them.")
    return lines


def copy_database(source_url: str, target_url: str, batch: int = 500) -> dict:
    """Copy every row of every table (pictures included: journal photos, friends' drawings and photos, ticket
    images) from one database to another (e.g. the SQLite file into a new, empty PostgreSQL database, at home or at
    a hosting company). The target must be empty, so nothing is ever overwritten: only a hosted Next Box's own
    start-up rows (BOOKKEEPING) may be there, and they're replaced. All or nothing, and the copy is counted again on
    the target before it's kept. Returns {table: rows copied}."""
    src, dst = db.database(source_url), db.database(target_url)
    with dst.connect() as conn:
        there = {t.name: conn.execute(select(func.count()).select_from(t)).scalar() or 0
                 for t in db.metadata.sorted_tables}
    busy = {name: n for name, n in there.items() if n and name not in BOOKKEEPING}
    if busy:
        raise RuntimeError(f"That database isn't empty: it already has {what_is_there(busy)}, so nothing was "
                           "copied. Copy only into an empty database.")
    counts = {}
    # PostgreSQL: every table is read from one snapshot (REPEATABLE READ), so a copy taken while Next Box
    # runs still fits together, and rows stream from the server instead of all sitting in memory.
    with src.connect() as s_conn, dst.begin() as d_conn:  # all or nothing
        if src.dialect.name == "postgresql":
            s_conn = s_conn.execution_options(isolation_level="REPEATABLE READ")
        for name, n in there.items():
            if n:  # a hosted Next Box's own start-up rows: the home database's come in their place
                d_conn.execute(db.metadata.tables[name].delete())
        for table in db.metadata.sorted_tables:
            n = 0
            size = batch_for(table, batch)
            result = s_conn.execute(select(table).execution_options(stream_results=True, yield_per=size)).mappings()
            while rows := result.fetchmany(size):
                d_conn.execute(insert(table), [dict(r) for r in rows])
                n += len(rows)
            counts[table.name] = n
        if dst.dialect.name == "postgresql":
            # Rows came with their ids, so move each id counter past the highest id copied.
            for table in db.metadata.sorted_tables:
                pk = list(table.primary_key.columns)
                if len(pk) == 1 and isinstance(pk[0].type, db.Integer):
                    col = pk[0].name  # setval does nothing when the column has no counter (NULL)
                    d_conn.execute(text(
                        f"SELECT setval(pg_get_serial_sequence('\"{table.name}\"', '{col}'), "
                        f"COALESCE((SELECT MAX(\"{col}\") FROM \"{table.name}\"), 0) + 1, false)"))
        # Count again on the target before anything is kept: a row that didn't arrive undoes the whole copy.
        for table in db.metadata.sorted_tables:
            got = d_conn.execute(select(func.count()).select_from(table)).scalar() or 0
            if got != counts[table.name]:
                raise RuntimeError(f"The copy didn't check out: {table.name} has {got} rows there but "
                                   f"{counts[table.name]} here, so nothing was kept. Run it again.")
    return counts
