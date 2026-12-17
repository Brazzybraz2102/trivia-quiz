"""The database. SQLite in the data dir by default; PostgreSQL when DATABASE_URL is set.

Every store (accounts, tickets, events, feedback, printers, settings) takes either a data-dir path
or a URL and gets the shared engine for it from `database()`.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

from sqlalchemy import (JSON, BigInteger, Boolean, Column, Float, Index, Integer, LargeBinary, MetaData,
                        String, Table, Text, create_engine, event, inspect, text)
from sqlalchemy.engine import Engine, make_url

metadata = MetaData()

households = Table(
    "households", metadata,
    Column("id", String(32), primary_key=True),
    Column("name", String(80), nullable=False),
    Column("created", BigInteger, nullable=False),
    Column("plan", String(20), nullable=False, default="free"),
)

users = Table(
    "users", metadata,
    Column("username", String(32), primary_key=True),
    Column("email", String(254), unique=True, nullable=True),
    Column("household_id", String(32), nullable=False, index=True),
    Column("role", String(16), nullable=False, default="user"),       # user | admin (household owner) | superadmin (staff)
    Column("disabled", Boolean, nullable=False, default=False),
    Column("beta", Boolean, nullable=False, default=False),
    Column("debug", Boolean, nullable=False, default=False),
    Column("must_change", Boolean, nullable=False, default=False),
    Column("salt", String(64), nullable=False),
    Column("hash", String(128), nullable=False),
    Column("created", BigInteger, nullable=False),
    Column("last_login", BigInteger, nullable=True),
    Column("prefs", JSON, nullable=False, default=dict),
    Column("connection", JSON, nullable=True),      # to-do app; the secret inside is sealed by the Vault
    Column("calendars", JSON, nullable=True),       # [{id, provider, config, secret (sealed), account, ...}]
    Column("consent", JSON, nullable=True),
    Column("support_until", BigInteger, nullable=True),  # time-limited support access granted by the person
    Column("last_seen", BigInteger, nullable=True),      # last time a signed-in device was used (hourly)
    Column("reset_by", String(32), nullable=True),       # the admin who last set a one-time password...
    Column("reset_at", BigInteger, nullable=True),       # ...and when (the person is told)
)

sessions = Table(
    "sessions", metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("username", String(32), nullable=False, index=True),
    Column("created", BigInteger, nullable=False),
    Column("expires", BigInteger, nullable=False),
    Column("ip", String(64), nullable=False, default=""),
    Column("agent", String(200), nullable=False, default=""),
    Column("last_used", BigInteger, nullable=True),  # added in 0.10.2: when the device was last used (10-minute steps)
)

invites = Table(
    "invites", metadata,
    Column("code", String(32), primary_key=True),
    Column("household_id", String(32), nullable=False, index=True),
    Column("created_by", String(32), nullable=False),
    Column("created", BigInteger, nullable=False),
    Column("expires", BigInteger, nullable=False),
    Column("used_by", String(32), nullable=True),
    # Added in 0.8 (filled in by _add_missing_columns on older databases):
    Column("beta", Boolean, nullable=True),          # people who join with it are beta testers
    Column("note", String(80), nullable=True),       # who it's for, e.g. "Sam from work"
    Column("own_household", Boolean, nullable=True), # they get their own household instead of joining one
)

tickets = Table(
    "tickets", metadata,
    Column("id", String(16), primary_key=True),
    Column("household_id", String(32), nullable=False),
    Column("by", String(32), nullable=False),
    Column("created_at", String(19), nullable=False),
    Column("record", JSON, nullable=False),
    Column("png", LargeBinary, nullable=True),
    Column("parts", LargeBinary, nullable=True),  # stickers: each one's image (a small zip), for printing on paper
    Index("ix_tickets_by_time", "by", "created_at"),
    Index("ix_tickets_household_time", "household_id", "created_at"),
)

scans = Table(
    "scans", metadata,
    Column("id", String(16), primary_key=True),
    Column("household_id", String(32), nullable=False),
    Column("by", String(32), nullable=False),
    Column("created_at", String(19), nullable=False),
    Column("record", JSON, nullable=False),
    Index("ix_scans_by_time", "by", "created_at"),
)

auto_guard = Table(
    "auto_guard", metadata,
    Column("key", String(80), primary_key=True),   # "<scope>:real" or "<scope>:dry"
    Column("day", String(10), nullable=False),
)

events = Table(
    "events", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ts", Float, nullable=False, index=True),
    Column("user", String(64), nullable=False, index=True),
    Column("household_id", String(32), nullable=True),
    Column("kind", String(16), nullable=False, index=True),
    Column("action", String(64), nullable=False),
    Column("ok", Boolean, nullable=False),
    Column("detail", JSON, nullable=True),
    Column("error", Text, nullable=True),
    Column("trace", Text, nullable=True),
    Column("target", String(64), nullable=True),  # audit: whose account an admin action was about
)

server_settings = Table(
    "server_settings", metadata,
    Column("key", String(64), primary_key=True),
    Column("value", JSON, nullable=True),
)

printers = Table(
    "printers", metadata,
    Column("id", String(16), primary_key=True),
    Column("household_id", String(32), nullable=False, index=True),
    Column("position", Integer, nullable=False, default=0),
    Column("config", JSON, nullable=False),
)

# Feedback: the board is anonymous. feedback_identities is the ONLY place that links a person to a post.
feedback = Table(
    "feedback", metadata,
    Column("id", String(16), primary_key=True),
    Column("n", Integer, nullable=False, index=True),
    Column("date", String(10), nullable=False),
    Column("item", JSON, nullable=False),
)

feedback_identities = Table(
    "feedback_identities", metadata,
    Column("id", String(16), primary_key=True),
    Column("sender", String(80), nullable=False, index=True),
    Column("user", String(32), nullable=True, index=True),
    Column("ts", BigInteger, nullable=False),
    Column("ip", String(64), nullable=False, default=""),
    Column("agent", String(200), nullable=False, default=""),
    Column("debug", JSON, nullable=True),
)

# The built-in to-do list ("My list"). A linked app (Todoist, CalDAV) keeps its own tasks; they are
# never copied in here.
tasks = Table(
    "tasks", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("owner", String(32), nullable=False),
    Column("household_id", String(32), nullable=False),
    Column("content", String(500), nullable=False),
    Column("description", Text, nullable=False, default=""),
    Column("priority", Integer, nullable=False, default=1),         # 1..4, 4 = most urgent (Todoist's scale)
    Column("due_date", String(10), nullable=True),                   # YYYY-MM-DD
    Column("due_time", String(5), nullable=True),                    # HH:MM
    Column("repeat", String(16), nullable=True),                     # daily | weekdays | weekly | monthly
    Column("tags", JSON, nullable=False, default=list),              # tag names
    Column("steps", JSON, nullable=False, default=list),             # [{"text": str, "done": bool}]
    Column("minutes", Integer, nullable=True),                       # how long it'll take (a guess)
    Column("created", BigInteger, nullable=False),
    Column("done_at", BigInteger, nullable=True),
    # Added after 0.10.3 (filled in by _add_missing_columns on older databases):
    Column("repeat_day", Integer, nullable=True),                    # a repeat's own day: 1-31 monthly, 0-6 (Mon-Sun) weekly
    Index("ix_tasks_owner_open", "owner", "done_at"),
    # A deleted task's id is never handed out again, so an old ticket's row or slide count can't
    # land on a newer task (upkeep "tasks-autoincrement-v1" rebuilds older SQLite tables this way).
    sqlite_autoincrement=True,
)

tags = Table(
    "tags", metadata,
    Column("owner", String(32), primary_key=True),
    Column("name", String(24), primary_key=True),
    Column("color", String(12), nullable=False),                     # a label stock color (printer.COLORS)
    Column("position", Integer, nullable=False, default=0),
)

# The journal: one page per photo or typed note, by day. Private: only its owner can read it (not
# even a superadmin), because it holds handwritten notes. The photo is the backup of the paper page.
journal = Table(
    "journal", metadata,
    Column("id", String(16), primary_key=True),
    Column("owner", String(32), nullable=False),
    Column("household_id", String(32), nullable=False),
    Column("day", String(10), nullable=False),                       # YYYY-MM-DD
    Column("created", BigInteger, nullable=False),
    Column("updated", BigInteger, nullable=False),
    Column("notes", Text, nullable=False, default=""),               # read from the photo, then editable
    Column("photo", LargeBinary, nullable=True),                     # JPEG
    Column("scan_id", String(16), nullable=True),
    Column("label_id", String(16), nullable=True),
    # Added in 0.10.2 (filled in by _add_missing_columns on older databases):
    Column("win", Text, nullable=True),                              # handwritten after "Today's win:"
    Column("photo_sha", String(64), nullable=True),                  # the same photo twice is one page
    Index("ix_journal_owner_day", "owner", "day"),
)

# Wins: one row per task finished, filed under the day it was done (the ticket's day for a photo
# read-back). Private like the journal and kept until the account is deleted. `content` is kept for
# My list tasks only: a linked app's task text is never stored, so those show as a count.
wins = Table(
    "wins", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("owner", String(32), nullable=False),
    Column("household_id", String(32), nullable=False),
    Column("day", String(10), nullable=False),                       # YYYY-MM-DD
    Column("ts", BigInteger, nullable=False),
    Column("task_id", String(200), nullable=True),
    Column("source", String(16), nullable=False),                    # nextbox | linked | readback
    Column("content", String(500), nullable=True),
    Column("scan_id", String(16), nullable=True),
    Index("ix_wins_owner_day", "owner", "day"),
)

# How many times each task was moved to a later day ("slid"). Only ids and counts, never the task
# text, so a linked app's tasks still aren't copied here.
task_slides = Table(
    "task_slides", metadata,
    Column("owner", String(32), primary_key=True),
    Column("task_id", String(200), primary_key=True),
    Column("moves", Integer, nullable=False, default=0),
    Column("last_moved", BigInteger, nullable=False),
)

# Friends and notes (nextbox/friends.py, SPEC §34). Friends may be in any household: this is the one way
# to reach someone outside your own, and only once they accept. Notes are private to the sender and the
# recipient: no admin view, never in events or debug bundles, masked in `nextbox db sql`.
friend_codes = Table(
    "friend_codes", metadata,
    Column("username", String(32), primary_key=True),
    Column("code", String(32), nullable=False, unique=True),         # in the friend link: /app/#friend=CODE
    Column("created", BigInteger, nullable=False),
)

friendships = Table(
    "friendships", metadata,
    Column("a", String(32), primary_key=True),                       # the pair, a < b
    Column("b", String(32), primary_key=True),
    # pending | accepted | withdrawn (a request taken back: shown to nobody, kept until it fades so taking
    # it back and asking again can't get round the daily limit or undo a quiet no)
    Column("status", String(12), nullable=False),
    Column("requested_by", String(32), nullable=False),
    Column("created", BigInteger, nullable=False),
    Column("accepted", BigInteger, nullable=True),
    # A request the other person never sees (no such account, they blocked the asker, or they said no):
    # the asker's list shows it like any other, so nobody can find out who has an account.
    Column("hidden", Boolean, nullable=False, default=False),
    Index("ix_friendships_b", "b"),
)

blocks = Table(
    "blocks", metadata,
    Column("blocker", String(32), primary_key=True),
    Column("blocked", String(32), primary_key=True),
    Column("created", BigInteger, nullable=False),
    # The name the blocker could already see (a friend's, a request's or a note's display name), else NULL
    # and the Blocked list shows the username typed: it never tells whether that name has an account.
    Column("shown", String(64), nullable=True),
)

friend_notes = Table(
    "friend_notes", metadata,
    Column("id", String(16), primary_key=True),
    Column("sender", String(32), nullable=False),
    Column("recipient", String(32), nullable=False),
    Column("kind", String(8), nullable=False),                       # note | draw | photo | heart
    Column("body", Text, nullable=True),                             # the words, or a photo's caption (private)
    Column("color", String(12), nullable=True),                      # a note's background
    Column("image", LargeBinary, nullable=True),                     # draw: 1-bit PNG, photo: JPEG (private)
    Column("created", BigInteger, nullable=False),
    Column("seen", BigInteger, nullable=True),
    Column("printed", BigInteger, nullable=True),
    Column("kept", Boolean, nullable=False, default=False),          # kept notes aren't deleted after 30 days
    Column("reaction", String(16), nullable=True),                   # the recipient's ♥ (private)
    Column("gone_sender", Boolean, nullable=False, default=False),   # "Delete for me" from Sent
    Column("gone_recipient", Boolean, nullable=False, default=False),  # "Delete for me" from the feed
    Index("ix_friend_notes_recipient", "recipient", "created"),
    Index("ix_friend_notes_sender", "sender", "created"),
)

# Print Helper (nextbox/print_queue.py): a home PC's helper token for one household. Only the SHA-256 hash of the
# token is stored (shown once, at pairing); the token itself is never kept, logged or put in events.
helper_tokens = Table(
    "helper_tokens", metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("household_id", String(32), nullable=False, index=True),
    Column("label", String(40), nullable=False, default="Print Helper"),
    Column("created", BigInteger, nullable=False),
    Column("last_used", BigInteger, nullable=True),
    Column("revoked", BigInteger, nullable=True),        # when it was revoked (None while it works)
)

# The print queue: a label a person confirmed, waiting for their household's helper to print it. Only a hosted
# Next Box fills it, but the table is created on every install (create_all). `parts` is one zip of the finalized
# PNGs (the same format tickets use); it is cleared once the job is done or failed, so the queue keeps no label
# images after printing.
print_jobs = Table(
    "print_jobs", metadata,
    Column("id", String(32), primary_key=True),          # uuid4 hex
    Column("household_id", String(32), nullable=False, index=True),
    Column("ticket_id", String(16), nullable=True),      # the ticket this label is (its record is updated on the result)
    Column("label_kind", String(16), nullable=False),     # task | today | list | text | stickers | strips | focus
    Column("status", String(12), nullable=False, index=True),  # waiting | printing | done | failed
    Column("created", BigInteger, nullable=False),
    Column("claimed", BigInteger, nullable=True),
    Column("claimed_by", String(64), nullable=True),      # the hash of the helper token that claimed it: only it may report
    Column("done", BigInteger, nullable=True),
    Column("attempts", Integer, nullable=False, default=0),
    Column("reason", String(32), nullable=True),          # a short reason code when failed, never text
    Column("parts", LargeBinary, nullable=True),
    Index("ix_print_jobs_household_status", "household_id", "status"),
)

# The test-database marker (SPEC §16, the test-database guard): an empty table the test suite (tests/conftest.py)
# puts in a PostgreSQL database before it may wipe it. A real Next Box database never has it, so the tests refuse to
# wipe a database that has tables but no marker. Never part of `metadata`: Next Box never makes, copies, moves or
# counts it (dbtools leaves it out of backup checks and restores).
TEST_DATABASE_MARKER = "nextbox_test_database"

_engines: dict[str, Engine] = {}
_lock = threading.Lock()


def url_for(root_or_url) -> str:
    if isinstance(root_or_url, str) and "://" in root_or_url:
        return root_or_url
    env = os.environ.get("DATABASE_URL")
    if env:
        return env
    root = Path(root_or_url)
    root.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{root / 'nextbox.db'}"


def _engine_url(root_or_url) -> str:
    url = url_for(root_or_url)
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]  # Fly/Heroku style
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


PG_CONNECT_TIMEOUT = 5  # seconds to reach PostgreSQL before giving up (libpq's connect_timeout)
PG_POOL_TIMEOUT = 10    # seconds to wait for a free pooled connection


def postgres_engine(url: str) -> Engine:
    """The PostgreSQL engine, with time limits: a database that accepts the connection but never answers (hung,
    or behind a firewall that drops packets) is an error within seconds, not a wait for the operating system's
    TCP timeout while /health and every other request hold a worker thread. A connect_timeout already in the
    URL's query is kept."""
    connect_args = {}
    if "connect_timeout" not in make_url(url).query:
        connect_args["connect_timeout"] = PG_CONNECT_TIMEOUT
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=10, pool_timeout=PG_POOL_TIMEOUT,
                         connect_args=connect_args)


def database(root_or_url) -> Engine:
    """The shared engine for a data dir (SQLite) or a URL. Creates tables on first use."""
    url = _engine_url(root_or_url)
    with _lock:
        engine = _engines.get(url)
        if engine is None:
            if url.startswith("sqlite"):
                engine = create_engine(url, connect_args={"timeout": 30, "check_same_thread": False})

                @event.listens_for(engine, "connect")
                def _pragmas(conn, _):
                    cur = conn.cursor()
                    cur.execute("PRAGMA journal_mode=WAL")
                    cur.execute("PRAGMA busy_timeout=30000")
                    cur.close()
                path = Path(url.removeprefix("sqlite:///"))
            else:
                engine = postgres_engine(url)
                path = None
            metadata.create_all(engine)
            _add_missing_columns(engine)
            if path is not None and path.exists():
                os.chmod(path, 0o600)
            _engines[url] = engine
        return engine


def _add_missing_columns(engine: Engine) -> None:
    """A tiny migration step: create_all makes new tables but never changes existing ones, so
    columns added in a newer version are added here. Only nullable columns are ever added, so old
    rows stay valid. (Bigger changes would use a migration tool such as Alembic.)"""
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in metadata.sorted_tables:
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have and col.nullable:
                    kind = col.type.compile(dialect=engine.dialect)
                    conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {kind}'))


def forget_engine(root_or_url) -> None:
    """Close and forget one cached engine (e.g. a temporary SQLite copy that's about to be packed or deleted)."""
    url = _engine_url(root_or_url)
    with _lock:
        engine = _engines.pop(url, None)
    if engine is not None:
        engine.dispose()


def reset_engines() -> None:
    """Tests: forget cached engines (each test gets a fresh temp data dir)."""
    with _lock:
        for e in _engines.values():
            e.dispose()
        _engines.clear()
