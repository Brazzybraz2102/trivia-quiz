from __future__ import annotations

from datetime import date

import pytest

from nextbox import printer
from nextbox.config import Settings
from nextbox.jobs import Context
from nextbox.store import Store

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
    and never DATABASE_URL itself, so a copy never lands on its own source."""
    import os

    base, _, name = (url or os.environ["DATABASE_URL"]).rpartition("/")  # pass it when a test took it out of os.environ
    name, q, query = name.partition("?")
    return f"{base}/{name}_practice{q}{query}"


@pytest.fixture(autouse=True)
def fresh_database():
    """SQLite: every test has its own temp data dir. PostgreSQL (DATABASE_URL set): one shared
    server, so wipe the tables before each test."""
    import os

    from nextbox import db
    if os.environ.get("DATABASE_URL"):
        engine = db.database(os.environ["DATABASE_URL"])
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
