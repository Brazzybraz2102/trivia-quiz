from __future__ import annotations

# --- the test-database guard (SPEC §16). Runs when pytest loads this file, before any test, fixture or test module. --
# install.sh runs this suite in the installed app folder, next to the person's REAL .env. load_settings() used to
# read that .env and copy its DATABASE_URL into os.environ for the rest of the run, and fresh_database then wiped the
# real database before every test (2.4.0, on Mike's PC). So:
# 1. The only database tests may use is DATABASE_URL exactly as the shell gave it (None: SQLite in temp folders).
# 2. No test ever reads a real .env: NEXTBOX_ENV_FILE points at a file that can't exist (a test that wants an .env
#    makes its own and points NEXTBOX_ENV_FILE at it).
# 3. A test that changes DATABASE_URL and leaves it changed fails (`_guard_database_url`).
# 4. A PostgreSQL database is wiped only if its name says it's for tests (or NEXTBOX_TEST_DATABASE_OK=1 this run) and
#    it's empty or carries the test-database marker (`guard_test_database`).
# 5. No Next Box setting comes from the shell either (a sourced .env exports NEXTBOX_PRACTICE_URL, NEXTBOX_DATA_DIR,
#    NEXTBOX_BACKUP_TO ...: the practice database is dropped and re-seeded by tests), and every test starts with the
#    environment the one before it started with (`_guard_database_url`).
import atexit
import os
import shutil
import tempfile
from pathlib import Path

TEST_DATABASE_OK = "NEXTBOX_TEST_DATABASE_OK"
for _key in [k for k in os.environ if k.startswith("NEXTBOX_") and k != TEST_DATABASE_OK]:
    del os.environ[_key]
SHELL_DATABASE_URL = os.environ.get("DATABASE_URL")
TEST_DATABASE_URL = SHELL_DATABASE_URL or None  # the one database tests may wipe (None: SQLite, a temp file each)
# The database addresses a test may never leave changed (NEXTBOX_PRACTICE_URL: build_practice drops and re-seeds it).
DATABASE_ADDRESSES = {"DATABASE_URL": SHELL_DATABASE_URL, "NEXTBOX_PRACTICE_URL": None}
_NO_ENV_DIR = tempfile.mkdtemp(prefix="nextbox-tests-")
atexit.register(shutil.rmtree, _NO_ENV_DIR, True)
NO_ENV_FILE = str(Path(_NO_ENV_DIR) / "never-made" / ".env")  # its folder is never made, so it can't exist
os.environ["NEXTBOX_ENV_FILE"] = NO_ENV_FILE

from datetime import date  # noqa: E402

import pytest  # noqa: E402

from nextbox import config, printer  # noqa: E402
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


_checked: set[str] = set()


def _name(url: str) -> str:
    """The database's own name (a SQLite file's name), without its address or password."""
    from sqlalchemy.engine import make_url
    try:
        return Path(make_url(url).database or "").name
    except Exception:
        return ""


def _which(url: str) -> str:
    """A database named without its address or password: "the database nbtest on 127.0.0.1"."""
    from sqlalchemy.engine import make_url
    try:
        u = make_url(url)
        return f"the database {u.database} on {u.host or 'this computer'}" if u.database else "that database"
    except Exception:
        return "that database"


def looks_like_a_test_database(url: str) -> bool:
    """Its name says it's for tests: "test" somewhere in it (nbtest, nextbox_test, nbtest_practice)."""
    return "test" in _name(url).lower()


def guard_test_database(url: str | None, *, missing_ok: bool = False) -> None:
    """Before the first wipe of a database in this run, look at it (opened with a plain engine: db.database() would
    make Next Box's tables first). It's used only when (a) its name says it's for tests (`looks_like_a_test_database`)
    or NEXTBOX_TEST_DATABASE_OK=1 is set for this run, and (b) it has no tables (then it's marked: an empty table
    named db.TEST_DATABASE_MARKER) or carries the marker. Anything else stops the whole run (pytest.exit) before
    anything is wiped. A database with tables and no marker is never marked, whatever is set: it may be a real Next
    Box database, and only a person emptying it makes it a test database. `missing_ok`: a database that isn't there
    (no practice twin) has nothing to wipe."""
    if not url or url in _checked:
        return
    from sqlalchemy import create_engine, inspect, text

    from nextbox import db
    marker = db.TEST_DATABASE_MARKER
    said_ok = os.environ.get(TEST_DATABASE_OK) == "1"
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
            if names and marker not in names:
                pytest.exit(
                    f"The tests stopped before touching anything: {_which(url)} already has tables "
                    f"({len(names)}) but isn't marked as a test database, so it looks like a real Next Box database, "
                    "and the tests wipe the database they use. Point DATABASE_URL at a new, empty database made for "
                    "the tests, with \"test\" in its name (for example nextbox_test). The tests never mark or wipe "
                    "this one.", returncode=3)
            if not (looks_like_a_test_database(url) or said_ok):
                pytest.exit(
                    f"The tests stopped before touching anything: {_which(url)} doesn't have \"test\" in its name, "
                    "and the tests wipe the database they use. Point DATABASE_URL at an empty database made for the "
                    f"tests, with \"test\" in its name (for example nextbox_test). ({TEST_DATABASE_OK}=1 lets one "
                    "run use it anyway; it isn't remembered.)", returncode=3)
            if marker not in names:
                conn.execute(text(f'CREATE TABLE "{marker}" (note TEXT)'))
                if engine.dialect.name == "postgresql":
                    conn.execute(text(f"COMMENT ON TABLE \"{marker}\" IS 'The Next Box tests may wipe this "
                                      "database. Never in a real Next Box database.'"))
    finally:
        engine.dispose()
    _checked.add(url)


_real_load_dotenv = config.load_dotenv


def _load_dotenv_in_tests(*args, **kwargs):
    """config.load_dotenv in tests: a .env that sets a database address (a real one, beside the installed app)
    fails the test at once, before anything in it can use that database, and the address is put back."""
    before = {key: os.environ.get(key) for key in DATABASE_ADDRESSES}
    try:
        return _real_load_dotenv(*args, **kwargs)
    finally:
        if changed := [key for key, value in before.items() if os.environ.get(key) != value]:
            for key in changed:
                _put_back(key, before[key])
            pytest.fail(f"a .env set {', '.join(changed)} (it's back as it was now): tests may only use the "
                        "database the shell gave them. Use monkeypatch.setenv for a test's own address.",
                        pytrace=False)


config.load_dotenv = _load_dotenv_in_tests


def _put_back(key: str, value: str | None) -> None:
    if value is None:
        os.environ.pop(key, None)
    else:
        os.environ[key] = value


@pytest.fixture(autouse=True)
def _guard_database_url():
    """Fails the test when a database address (DATABASE_URL, NEXTBOX_PRACTICE_URL) isn't what the shell gave:
    something loaded a .env or set it and left it set. And every variable a test leaves changed is put back (a .env
    sets more than addresses: NEXTBOX_DATA_DIR ...), so the next test starts as this one did. Named with a leading _
    so it's the first autouse fixture set up (pytest orders a file's fixtures by name) and so the last torn down:
    after monkeypatch has put back what a test set with it. test_test_database_guard pins that order."""
    def check(when: str) -> None:
        changed = [key for key, value in DATABASE_ADDRESSES.items() if os.environ.get(key) != value]
        for key in changed:
            _put_back(key, DATABASE_ADDRESSES[key])
        if changed:
            pytest.fail(f"{', '.join(changed)} changed {when} (it's back as the shell gave it now). Something loaded "
                        "a .env or set it and left it set; tests may only use the database the shell gave them. Use "
                        "monkeypatch.setenv for a test's own address.", pytrace=False)
    if os.environ.get("NEXTBOX_ENV_FILE") != NO_ENV_FILE:
        os.environ["NEXTBOX_ENV_FILE"] = NO_ENV_FILE
        pytest.fail("NEXTBOX_ENV_FILE was changed and left changed by an earlier test: tests never read a real .env "
                    "(use monkeypatch.setenv)", pytrace=False)
    check("before this test")
    before = dict(os.environ)
    yield
    try:
        check("during this test")
    finally:
        for key in set(before) | set(os.environ):
            if key != "PYTEST_CURRENT_TEST" and os.environ.get(key) != before.get(key):
                _put_back(key, before.get(key))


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


PRINT_COMMANDS = ("lp", "lpr", "lpstat", "lpoptions", "lpadmin", "lpinfo", "ipptool", "driverless", "cupsaccept",
                  "cupsenable")


# Programs that run the program named after them (env lpstat, nice lp, sh -c "lpstat -r"): every word after one
# of these is looked at, so a print command can't hide behind it.
COMMAND_RUNNERS = ("env", "nice", "nohup", "timeout", "stdbuf", "setsid", "sudo", "doas", "ionice", "chrt",
                   "taskset", "time", "xargs", "exec", "command", "sh", "bash", "dash", "zsh", "ksh", "busybox")


def _words(line: str) -> list[str]:
    """The words of a shell line, split at spaces and at ; | & ( ) as a shell would."""
    import shlex
    try:
        lex = shlex.shlex(line, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        return list(lex)
    except ValueError:
        return line.split()


def programs_in(args, shell: bool = False, executable=None) -> list[str]:
    """Every name a process start could run as a program: the executable= one, the first word, and, behind
    env/nice/sh -c and the like (COMMAND_RUNNERS), every word after it. A str is a shell line (every word
    counts) or one program; bytes and paths are decoded, so b"lpstat" is caught too."""
    found = [os.fsdecode(executable)] if executable is not None else []
    if isinstance(args, (str, bytes, os.PathLike)):
        text = os.fsdecode(args)
        return found + (_words(text) if shell else [text, *_words(text)[:1]])
    try:
        argv = [os.fsdecode(a) for a in args]
    except TypeError:
        return found
    if not argv:
        return found
    found.append(argv[0])
    if os.path.basename(argv[0]) in COMMAND_RUNNERS:
        for a in argv[1:]:
            found += _words(a) if any(c in a for c in " ;|&()") else [a]
    return found


def check_print_programs(names, env=None) -> None:
    """Fail the test when one of `names` is a real lp, lpstat, ... (a stand-in in the test's temp folder may run)."""
    temp = os.path.realpath(tempfile.gettempdir())
    for first in names:
        if os.path.basename(first) not in PRINT_COMMANDS:
            continue
        path = first if "/" in first else shutil.which(first, path=(env or os.environ).get("PATH"))
        if not path or not os.path.realpath(path).startswith(temp + os.sep):
            raise AssertionError(f"tests must never run the real {os.path.basename(first)}")


@pytest.fixture(autouse=True)
def no_real_print_commands(monkeypatch):
    """Fails the test if anything starts a real lp, lpstat, lpoptions, lpadmin, ipptool or driverless: any
    subprocess (run, check_output, Popen, with shell=True or executable=), os.system and os.posix_spawn(p),
    including behind env, nice or sh -c (programs_in). A stand-in script a test writes in its own temp folder may
    run (the cups driver's `lp` test). On Mike's PC the real ones would ask (or print on) his real printers."""
    import subprocess as sp
    real = sp.Popen

    class GuardedPopen(real):
        def __init__(self, args, *a, **k):
            check_print_programs(programs_in(args, bool(k.get("shell")), k.get("executable")), k.get("env"))
            super().__init__(args, *a, **k)
    monkeypatch.setattr(sp, "Popen", GuardedPopen)
    real_system, real_spawn, real_spawnp = os.system, os.posix_spawn, os.posix_spawnp

    def system(command):
        check_print_programs(programs_in(command, shell=True))
        return real_system(command)

    def spawn(real_one):
        def guarded(path, argv, env, *a, **k):
            check_print_programs([os.fsdecode(path), *programs_in(argv)], env)
            return real_one(path, argv, env, *a, **k)
        return guarded
    monkeypatch.setattr(os, "system", system)
    monkeypatch.setattr(os, "posix_spawn", spawn(real_spawn))
    monkeypatch.setattr(os, "posix_spawnp", spawn(real_spawnp))


@pytest.fixture(autouse=True)
def no_real_cups(monkeypatch):
    """The system printer kind asks CUPS (nextbox/sysprint.py). Tests see a computer without CUPS, so doctor and
    the rest answer the same on every PC, unless a test gives sysprint its own stand-in answers."""
    from nextbox import sysprint

    def no_cups(argv, timeout, data=None):
        raise sysprint.NoCups(sysprint.NO_CUPS)
    monkeypatch.setattr(sysprint, "_run", no_cups)
    monkeypatch.setattr(sysprint, "read_ppd", lambda queue: "")  # never this PC's real PPDs
    sysprint.forget_capabilities()
    yield
    sysprint.forget_capabilities()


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
def no_real_tunnel(monkeypatch):
    """Doctor asks systemd whether cloudflared runs (a PC Next Box moved away from flags a tunnel left on). Tests
    never ask the real one: on Mike's PC the tunnel runs, which failed the move tests during his update. A test
    that needs the tunnel on or off sets its own."""
    from nextbox import doctor
    monkeypatch.setattr(doctor, "_cloudflared_on", lambda: False)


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
    for name in ("NEXTBOX_AI", "NEXTBOX_LOCAL_AI_URL", "NEXTBOX_LOCAL_VISION_MODEL", "NEXTBOX_LOCAL_READ",
                 "NEXTBOX_LOCAL_AUTO_APPLY"):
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
