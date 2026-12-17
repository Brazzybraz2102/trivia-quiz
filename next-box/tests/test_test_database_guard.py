"""The test-database guard (SPEC §16). 2.4.0's install.sh ran this suite in the installed app folder, next to the
person's real .env: the first load_settings() in a test copied its DATABASE_URL into os.environ, and fresh_database
then wiped the real PostgreSQL database before every test. Now the tests never read a .env, use only the database
the shell gave them, fail when DATABASE_URL is left changed, and wipe a database only when it's empty or marked as a
test database."""
from __future__ import annotations

import os
import re
import shutil
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

import conftest
from nextbox import config, db, dbtools
from nextbox.config import PROJECT_DIR, load_settings

TESTS = Path(__file__).resolve().parent
PG = conftest.TEST_DATABASE_URL if (conftest.TEST_DATABASE_URL or "").startswith("postgres") else ""


def test_tests_never_read_a_real_env_file():
    assert os.environ["NEXTBOX_ENV_FILE"] == conftest.NO_ENV_FILE and not Path(conftest.NO_ENV_FILE).exists()
    assert not Path(conftest.NO_ENV_FILE).parent.exists()  # its folder is never made, so nothing can put one there
    assert os.environ.get("DATABASE_URL") == conftest.SHELL_DATABASE_URL


def test_the_incident_load_settings_beside_a_real_env_changes_nothing(tmp_path, monkeypatch):
    """The installed app folder: code and a real .env side by side. load_settings() with no file of its own read
    PROJECT_DIR/.env and set DATABASE_URL for the rest of the run. Under the guard it reads nothing."""
    project = tmp_path / "app"
    project.mkdir()
    (project / ".env").write_text("DATABASE_URL=postgresql://someone@127.0.0.1:1/real\n"
                                  "NEXTBOX_PUBLIC_URL=https://next.example.org\nNEXTBOX_KEY=real-key\n")
    monkeypatch.setattr(config, "PROJECT_DIR", project)
    before = os.environ.get("DATABASE_URL")
    settings = load_settings()
    assert os.environ.get("DATABASE_URL") == before == conftest.SHELL_DATABASE_URL
    assert "127.0.0.1:1/real" not in (os.environ.get("DATABASE_URL") or "")
    assert "NEXTBOX_PUBLIC_URL" not in os.environ or os.environ["NEXTBOX_PUBLIC_URL"] != "https://next.example.org"
    assert settings.server_key != "real-key"
    # And the database tests use is the shell's, whatever a .env says.
    assert db.url_for(tmp_path / "data") == (conftest.TEST_DATABASE_URL or f"sqlite:///{tmp_path / 'data' / 'nextbox.db'}")


def test_the_guard_is_set_up_first_and_torn_down_last(request, monkeypatch):
    """pytest sets a file's autouse fixtures up in name order, and tears them down the other way round. The guard
    must be first (before fresh_database) and torn down after monkeypatch puts back what a test set with it: so
    this test, which sets DATABASE_URL with monkeypatch, passes."""
    names = request.fixturenames
    assert names[0] == "_guard_database_url", names[:5]
    assert names.index("_guard_database_url") < names.index("fresh_database") < names.index("monkeypatch")
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody:pw@127.0.0.1:1/not-a-test-database")


def _run_inner(tmp_path: Path, tests: str, env_extra: dict | None = None, database_url: str | None = None):
    """Run a small suite with this conftest in a fresh folder, as its own pytest process."""
    inner = tmp_path / "inner"
    inner.mkdir(exist_ok=True)
    shutil.copy2(TESTS / "conftest.py", inner / "conftest.py")
    (inner / "pytest.ini").write_text("[pytest]\n")
    (inner / "test_inner.py").write_text(textwrap.dedent(tests))
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "NEXTBOX_ENV_FILE", "PYTEST_ADDOPTS",
                                                            conftest.TEST_DATABASE_OK)}
    env["PYTHONPATH"] = str(PROJECT_DIR)
    if database_url:
        env["DATABASE_URL"] = database_url
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", str(inner),
                           str(inner)], cwd=inner, env=env, capture_output=True, text=True, timeout=300)


def test_a_test_that_loads_a_env_fails_and_the_next_one_is_safe(tmp_path):
    """Whatever loads a .env with a DATABASE_URL in it (here load_settings given that file), the test that did it
    fails loudly, DATABASE_URL is put back, and the next test's fresh_database never targets it (nothing listens on
    port 1, so a wipe there would be an error)."""
    real_env = tmp_path / "real.env"
    real_env.write_text("DATABASE_URL=postgresql://someone@127.0.0.1:1/real\n")
    r = _run_inner(tmp_path, f"""
        import os
        from pathlib import Path
        from nextbox.config import load_settings

        def test_a_loads_the_real_env():
            load_settings(Path({str(real_env)!r}))
            assert os.environ["DATABASE_URL"].endswith(":1/real")  # loaded, as 2.4.0 did

        def test_b_runs_on_sqlite():
            assert "DATABASE_URL" not in os.environ
    """)
    out = r.stdout + r.stderr
    assert r.returncode == 1, out
    # test_a passes its own checks, then errors at teardown; test_b runs on SQLite with DATABASE_URL gone again.
    assert "2 passed, 1 error" in out and "DATABASE_URL changed during this test" in out, out
    assert "ERROR test_inner.py::test_a_loads_the_real_env" in out and "127.0.0.1" not in out  # never the address


def _sqlite(tmp_path: Path, name: str, tables: tuple = ()) -> str:
    path = tmp_path / name
    with sqlite3.connect(path) as c:
        for t in tables:
            c.execute(f'CREATE TABLE "{t}" (x TEXT)')
            c.execute(f'INSERT INTO "{t}" VALUES (\'kept\')')
    return f"sqlite:///{path}"


def _tables(url: str) -> set[str]:
    engine = create_engine(db._engine_url(url))
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_an_empty_database_is_marked_and_a_marked_one_is_used(tmp_path):
    empty = _sqlite(tmp_path, "empty.db")
    conftest.guard_test_database(empty)
    assert _tables(empty) == {db.TEST_DATABASE_MARKER}
    marked = _sqlite(tmp_path, "marked.db", ("users", db.TEST_DATABASE_MARKER))
    conftest.guard_test_database(marked)
    assert _tables(marked) == {"users", db.TEST_DATABASE_MARKER}


def test_a_database_with_tables_and_no_marker_is_refused(tmp_path, monkeypatch):
    monkeypatch.delenv(conftest.TEST_DATABASE_OK, raising=False)
    real = _sqlite(tmp_path, "real.db", ("users", "households"))
    with pytest.raises(pytest.exit.Exception) as e:
        conftest.guard_test_database(real)
    words = str(e.value)
    assert "looks like a real Next Box database" in words and "NEXTBOX_TEST_DATABASE_OK=1" in words
    assert _tables(real) == {"users", "households"} and real not in conftest._checked  # untouched, asked again next time
    with sqlite3.connect(real.removeprefix("sqlite:///")) as c:
        assert c.execute("SELECT x FROM users").fetchall() == [("kept",)]
    # Said to be for tests (NEXTBOX_TEST_DATABASE_OK=1, once): marked, and from then on used without asking.
    monkeypatch.setenv(conftest.TEST_DATABASE_OK, "1")
    conftest.guard_test_database(real)
    assert db.TEST_DATABASE_MARKER in _tables(real)
    monkeypatch.delenv(conftest.TEST_DATABASE_OK)
    conftest._checked.discard(real)
    conftest.guard_test_database(real)


def test_the_marker_is_never_next_box_s_own_table(tmp_path):
    assert db.TEST_DATABASE_MARKER not in db.metadata.tables
    url = _sqlite(tmp_path, "nextbox.db", (db.TEST_DATABASE_MARKER,))
    with sqlite3.connect(url.removeprefix("sqlite:///")) as c:
        assert db.TEST_DATABASE_MARKER not in dbtools._sqlite_counts(c)
    dump = "".join(f"CREATE TABLE public.{t} (\n    id integer\n);\n" for t in db.metadata.tables)
    dump += f"CREATE TABLE public.{db.TEST_DATABASE_MARKER} (\n    note text\n);\n"
    dump += f"COPY public.{db.TEST_DATABASE_MARKER} (note) FROM stdin;\nx\n\\.\n"
    dump += f"COPY public.users (username) FROM stdin;\nsam\n\\.\n{dbtools.PG_DUMP_DONE}\n"
    assert dbtools.check_pg_dump(dump.splitlines(True)) == (len(db.metadata.tables), 1)
    found = dbtools.read_pg_dump(dump.splitlines(True))
    assert found.marker == "public" and db.TEST_DATABASE_MARKER not in found.tables | found.rows


def test_install_runs_the_tests_on_throwaway_sqlite_only():
    """A home install tests on temp SQLite files, whatever DATABASE_URL the shell or .env holds."""
    install = (PROJECT_DIR / "scripts" / "install.sh").read_text()
    runs = [line.strip() for line in install.splitlines() if "pytest" in line and not line.strip().startswith("#")]
    assert runs == ["if ! env -u DATABASE_URL NEXTBOX_ENV_FILE=/dev/null/no-such.env .venv/bin/python -m pytest -q; then"]
    check = (PROJECT_DIR / "scripts" / "check.sh").read_text()
    assert "NO_ENV=/dev/null/no-such.env" in check
    for line in check.splitlines():
        if "-m pytest" in line:
            assert 'NEXTBOX_ENV_FILE="$NO_ENV"' in line, line
    assert len(re.findall(r'env -u DATABASE_URL TZ=\S+ NEXTBOX_ENV_FILE="\$NO_ENV"', check)) == 2


@pytest.mark.skipif(not PG, reason="PostgreSQL: a real-looking database next to the test database")
def test_a_real_looking_postgres_database_is_never_wiped(tmp_path):
    """A whole run pointed at a PostgreSQL database that has tables and no marker stops before any test, and the
    database keeps its rows. With NEXTBOX_TEST_DATABASE_OK=1 it's marked and used."""
    from sqlalchemy.engine import make_url
    base = make_url(PG)
    name = f"{base.database}_guard_{os.getpid()}"
    admin = create_engine(db._engine_url(PG), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            try:
                conn.execute(text(f'CREATE DATABASE "{name}"'))
            except Exception as exc:
                pytest.skip(f"can't make a database here ({type(exc).__name__})")
        url = base.set(database=name).render_as_string(hide_password=False)
        real = create_engine(db._engine_url(url))
        with real.begin() as conn:
            conn.execute(text("CREATE TABLE users (username TEXT)"))
            conn.execute(text("INSERT INTO users VALUES ('mike'), ('sam')"))
        r = _run_inner(tmp_path, "def test_anything():\n    pass\n", database_url=url)
        out = r.stdout + r.stderr
        assert r.returncode == 3 and "looks like a real Next Box database" in out, out
        assert base.password not in out
        with real.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM users")).scalar() == 2
            assert db.TEST_DATABASE_MARKER not in inspect(conn).get_table_names()
        r = _run_inner(tmp_path, "def test_anything():\n    pass\n", database_url=url,
                       env_extra={conftest.TEST_DATABASE_OK: "1"})
        assert r.returncode == 0, r.stdout + r.stderr
        with real.connect() as conn:
            assert db.TEST_DATABASE_MARKER in inspect(conn).get_table_names()
        real.dispose()
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
