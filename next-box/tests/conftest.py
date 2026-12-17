from __future__ import annotations

# --- the test-database guard (SPEC §16). Runs when pytest loads this file, before any test, fixture or test module. --
# install.sh runs this suite in the installed app folder, next to the person's REAL .env. load_settings() used to
# read that .env and copy its DATABASE_URL into os.environ for the rest of the run, and fresh_database then wiped the
# real database before every test (2.4.0, on Mike's PC). So:
# 1. The only database tests may use is DATABASE_URL exactly as the shell gave it (None: SQLite in temp folders).
# 2. No test ever reads a real .env: NEXTBOX_ENV_FILE points at a file that can't exist (a test that wants an .env
#    makes its own and points NEXTBOX_ENV_FILE at it).
# 3. A test that changes DATABASE_URL and leaves it changed fails (`_guard_database_url`).
# 4. A PostgreSQL database is wiped only if it's empty or carries the test-database marker (`guard_test_database`).
import atexit
import os
import shutil
import tempfile
from pathlib import Path

SHELL_DATABASE_URL = os.environ.get("DATABASE_URL")
TEST_DATABASE_URL = SHELL_DATABASE_URL or None  # the one database tests may wipe (None: SQLite, a temp file each)
_NO_ENV_DIR = tempfile.mkdtemp(prefix="nextbox-tests-")
atexit.register(shutil.rmtree, _NO_ENV_DIR, True)
NO_ENV_FILE = str(Path(_NO_ENV_DIR) / "never-made" / ".env")  # its folder is never made, so it can't exist
os.environ["NEXTBOX_ENV_FILE"] = NO_ENV_FILE

from datetime import date  # noqa: E402

import pytest  # noqa: E402

from nextbox import printer  # noqa: E402
from nextbox.config import Settings  # noqa: E402
from nextbox.jobs import Context  # noqa: E402
from nextbox.store import Store  # noqa: E402

TODAY = date(2026, 9, 28)


def tiny_jpeg(size=(40, 30)) -> bytes:
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", size, "white").save(buf, "JPEG")
    return buf.getvalue()


class FakeTodoist:
    def __init__(self, tasks: list[dict] | None = None):
        self.tasks = {t["id"]: t for t in (tasks or [])}
        self.calls: list[tuple] = []

    def check(self):
        return {"account": "fake@example.com", "lists": ["Inbox"]}

    def today(self):
        return self.filter_tasks("today | overdue")

    def filter_tasks(self, query):
        self.calls.append(("filter", query))
        return list(self.tasks.values())

    def projects(self):
        return [{"id": "p1", "name": "Inbox"}]

    def get_task(self, task_id):
        return self.tasks[task_id]

    def add_task(self, content, due_string=None, description=""):
        tid = f"new{len(self.tasks)}"
        self.tasks[tid] = {"id": tid, "content": content, "description": description, "priority": 1}
        self.calls.append(("add", content))
        return self.tasks[tid]

    def close_task(self, task_id):
        self.calls.append(("close", task_id))

    def set_due_date(self, task_id, date_iso):
        self.calls.append(("due_date", task_id, date_iso))

    def delete_task(self, task_id):
        self.calls.append(("delete", task_id))


SAMPLE = [
    {"id": "1", "content": "Call the dentist", "priority": 4, "due": {"date": "2026-09-28"}},
    {"id": "2", "content": "Water plants", "priority": 1,
     "due": {"date": "2026-09-28", "is_recurring": True, "string": "every day"}},
    {"id": "3", "content": "Renew passport", "priority": 2, "due": {"date": "2026-09-25"}},
    {"id": "4", "content": "Old idea", "priority": 1, "due": {"date": "2026-09-28"}},
]


def rows(data_dir, table: str) -> list[dict]:
    """Every row of a database table, for tests that check what's stored."""
    from sqlalchemy import select

    from nextbox import db
    with db.database(data_dir).connect() as conn:
        return [dict(r) for r in conn.execute(select(db.metadata.tables[table])).mappings()]


def dump(data_dir, *, skip: tuple = ()) -> str:
    """All stored data as text (every table except `skip`), for "is this anywhere?" checks."""
    import json

    from nextbox import db
    return "\n".join(f"{t}: {json.dumps(rows(data_dir, t), default=str)}"
                     for t in db.metadata.tables if t not in skip)


def spare_postgres_url(url: str = "") -> str:
    """A second PostgreSQL database for tests that copy from the test database into another one: the test
    database's own practice twin (DATABASE_URL's name + "_practice", which CI and every local test database have).
    Never a fixed name, so two people running the suite on different test databases never copy into each other's,
    and never DATABASE_URL itself, so a copy never lands on its own source. Checked by the test-database guard
    before it's handed out: tests wipe it."""
    twin = practice_twin(url or TEST_DATABASE_URL or os.environ["DATABASE_URL"])
    guard_test_database(twin)
    return twin


def practice_twin(url: str) -> str:
    base, _, name = url.rpartition("/")
    name, q, query = name.partition("?")
    return f"{base}/{name}_practice{q}{query}"


TEST_DATABASE_OK = "NEXTBOX_TEST_DATABASE_OK"
_checked: set[str] = set()


def _which(url: str) -> str:
    """A database named without its address or password: "the database nbtest on 127.0.0.1"."""
    from sqlalchemy.engine import make_url
    try:
        u = make_url(url)
        return f"the database {u.database} on {u.host or 'this computer'}" if u.database else "that database"
    except Exception:
        return "that database"


def guard_test_database(url: str | None, *, missing_ok: bool = False) -> None:
    """Before the first wipe of a database in this run, look at it. No tables: mark it as a test database (an empty
    table named db.TEST_DATABASE_MARKER) and go on. The marker: go on. Tables but no marker: this looks like a real
    Next Box database, so stop the whole run (pytest.exit) before anything is wiped, unless NEXTBOX_TEST_DATABASE_OK=1
    says it's for tests (then it's marked, once). Opened with a plain engine: db.database() would make Next Box's
    tables first. `missing_ok`: a database that isn't there (no practice twin) has nothing to wipe."""
    if not url or url in _checked:
        return
    from sqlalchemy import create_engine, inspect, text

    from nextbox import db
    marker = db.TEST_DATABASE_MARKER
    engine = create_engine(db._engine_url(url))
    try:
        try:
            conn = engine.connect()
        except Exception as exc:
            if missing_ok and "does not exist" in str(exc):
                _checked.add(url)
                return
            raise
        with conn, conn.begin():
            names = set(inspect(conn).get_table_names())
            if names and marker not in names and os.environ.get(TEST_DATABASE_OK) != "1":
                pytest.exit(
                    f"The tests stopped before touching anything: {_which(url)} already has tables "
                    f"({len(names)}) but isn't marked as a test database, so it looks like a real Next Box database, "
                    "and the tests wipe the database they use. Point DATABASE_URL at an empty database made for the "
                    f"tests. If this one really is only for tests, run the tests once with {TEST_DATABASE_OK}=1: that "
                    f"marks it (the empty table {marker}), and everything in it will be deleted.", returncode=3)
            if marker not in names:
                conn.execute(text(f'CREATE TABLE "{marker}" (note TEXT)'))
                if engine.dialect.name == "postgresql":
                    conn.execute(text(f"COMMENT ON TABLE \"{marker}\" IS 'The Next Box tests may wipe this "
                                      "database. Never in a real Next Box database.'"))
    finally:
        engine.dispose()
    _checked.add(url)


@pytest.fixture(autouse=True)
def _guard_database_url():
    """Fails the test (and puts it back) when DATABASE_URL isn't what the shell gave: something loaded a .env or
    set it and left it set. Named with a leading _ so it's the first autouse fixture set up (pytest orders a file's
    fixtures by name) and so the last torn down: after monkeypatch has put back what a test set with it.
    test_test_database_guard pins that order."""
    def check(when: str) -> None:
        now = os.environ.get("DATABASE_URL")
        if now == SHELL_DATABASE_URL:
            return
        if SHELL_DATABASE_URL is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = SHELL_DATABASE_URL
        pytest.fail(f"DATABASE_URL changed {when} (it's back as the shell gave it now). Something loaded a .env or "
                    "set it and left it set; tests may only use the database the shell gave them. Use "
                    "monkeypatch.setenv for a test's own address.", pytrace=False)
    if os.environ.get("NEXTBOX_ENV_FILE") != NO_ENV_FILE:
        os.environ["NEXTBOX_ENV_FILE"] = NO_ENV_FILE
        pytest.fail("NEXTBOX_ENV_FILE was changed and left changed by an earlier test: tests never read a real .env "
                    "(use monkeypatch.setenv)", pytrace=False)
    check("before this test")
    yield
    check("during this test")


@pytest.fixture(autouse=True)
def fresh_database():
    """SQLite: every test has its own temp data dir. PostgreSQL (DATABASE_URL set in the shell): one shared
    server, so wipe the tables before each test, but only the database the shell named (TEST_DATABASE_URL, never
    one a .env names), and only once the guard has seen it's a test database (and its practice twin, which
    `nextbox db demo` and spare_postgres_url wipe)."""
    from nextbox import db
    if TEST_DATABASE_URL:
        guard_test_database(TEST_DATABASE_URL)
        if TEST_DATABASE_URL.startswith("postgres"):
            guard_test_database(practice_twin(TEST_DATABASE_URL), missing_ok=True)
        engine = db.database(TEST_DATABASE_URL)
        db.metadata.drop_all(engine)
        db.metadata.create_all(engine)
    yield
    db.reset_engines()


@pytest.fixture(autouse=True)
def local_servers_ok(monkeypatch):
    """Tests run a real CalDAV server on 127.0.0.1; the private-network guard has its own tests."""
    monkeypatch.setenv("NEXTBOX_ALLOW_PRIVATE_URLS", "1")


@pytest.fixture(autouse=True)
def no_real_printer(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("tests must never talk to the printer")
    monkeypatch.setattr(printer, "_send_raster", boom)


@pytest.fixture(autouse=True)
def no_real_networks(monkeypatch):
    """Doctor's printer hint depends on this PC's own networks (`ip -4 -o addr`). Tests see none, so they
    pass the same on every PC (install.sh runs them on Mike's), unless a test gives its own."""
    from nextbox import doctor
    monkeypatch.setattr(doctor, "_networks", lambda: [])


@pytest.fixture(autouse=True)
def no_real_timer(monkeypatch):
    """Doctor's backup line asks systemd whether nextbox-backup.timer is on. Tests never ask the real one (on Mike's
    PC the answer would depend on what he turned on), unless a test gives its own."""
    from nextbox import doctor
    monkeypatch.setattr(doctor, "_timer_state", lambda: "no-systemd")


@pytest.fixture(autouse=True)
def no_desktop_notifications(monkeypatch):
    """install.sh runs these tests on Mike's desktop: never pop up a real notification (notify-send) there.
    Tests that want to see what would have been shown read this list."""
    from nextbox import cli
    shown: list[tuple] = []
    monkeypatch.setattr(cli, "_notify", lambda *a: shown.append(a))
    return shown


@pytest.fixture(autouse=True)
def quick_password_hashes(monkeypatch):
    """Passwords are hashed with scrypt at a cost meant for a real sign-in (auth._SCRYPT, n=2**14: about 45 ms a
    hash). The suite makes and signs in accounts over two thousand times, close to a quarter of its running time,
    so tests hash at the lightest setting. Only this process: a Next Box started as a subprocess (serve.py, the CLI)
    hashes at the real cost, and its accounts are its own. test_auth pins the real setting."""
    from nextbox import auth
    monkeypatch.setitem(auth._SCRYPT, "n", 2 ** 4)


@pytest.fixture(autouse=True)
def no_anthropic_key(monkeypatch):
    """Tests never reach Anthropic: they use a fake vision and a fake coach, and a key in the
    developer's environment is hidden from them."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture(autouse=True)
def no_real_local_ai(monkeypatch):
    """Tests never reach a real local AI (Ollama, NEXTBOX_AI=local) either: settings in the developer's environment
    are hidden, and a request without a test's own stand-in transport (httpx.MockTransport) fails the test."""
    import httpx

    from nextbox import local_ai
    for name in ("NEXTBOX_AI", "NEXTBOX_LOCAL_AI_URL", "NEXTBOX_LOCAL_VISION_MODEL"):
        monkeypatch.delenv(name, raising=False)

    def boom(request):  # pytest.fail is a BaseException: no `except Exception` on the way can swallow it
        pytest.fail("tests must never reach a real local AI")
    monkeypatch.setattr(local_ai, "_transport", lambda: httpx.MockTransport(boom))


@pytest.fixture
def todo():
    return FakeTodoist([dict(t) for t in SAMPLE])


@pytest.fixture
def ctx(tmp_path, todo):
    settings = Settings(todoist_token="x", printer_ip="", server_key="k", dry_run=True,
                        data_dir=tmp_path)
    return Context(settings=settings, store=Store(tmp_path), tasks_factory=lambda: todo,
                   today=lambda: TODAY)
