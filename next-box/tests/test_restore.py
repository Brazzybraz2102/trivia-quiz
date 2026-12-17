"""`nextbox db restore BACKUP_FILE [--yes]` (SPEC §16): put a backup `nextbox db backup` made back in place of the
database. It refuses while Next Box runs, checks the backup first, asks (RESTORE), makes a safety copy, and counts
every table afterwards. Plain words, never the database's address or password.

On PostgreSQL (DATABASE_URL set) the round trip restores into the test database's practice twin
(conftest.spare_postgres_url), never the test database itself and never a real one."""
from __future__ import annotations

import os
import sqlite3
import stat

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from conftest import spare_postgres_url
from nextbox import cli, db, dbtools
from nextbox.auth import Accounts

PG = os.environ.get("DATABASE_URL", "")
REAL_WEB_APP_ANSWERS = cli.web_app_answers
SENTINEL = "SENTINEL-restore-pw-9"
AWAY = f"postgresql://nextbox:{SENTINEL}@127.0.0.1:1/nextbox"  # nothing listens on port 1


@pytest.fixture
def sqlite_home(tmp_path, monkeypatch):
    """A Next Box on its SQLite file (whatever database this run uses), stopped, with two people in it."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    data = tmp_path / "data"
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(data))
    monkeypatch.setattr(cli, "service_active", lambda: False)
    monkeypatch.setattr(cli, "web_app_answers", lambda port: False)  # a real Next Box may run on this PC meanwhile
    a = Accounts(data)
    a.create("sam", "sam password")
    a.create("kim", "kim password")
    db.reset_engines()
    return data


def _users(url_or_dir) -> list[str]:
    with db.database(url_or_dir).connect() as conn:
        return sorted(r[0] for r in conn.execute(text("SELECT username FROM users")))


def _safety(backups) -> list:
    """Restore's safety copies: never named like the nightly ones, so --keep never counts them."""
    return sorted(backups.glob(f"{dbtools.SAFETY_NAME}-*"))


def _restore(*args, capsys):
    code = cli.main(["db", "restore", *map(str, args)])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_sqlite_round_trip_with_a_safety_copy(sqlite_home, capsys):
    good = dbtools.backup(sqlite_home)
    Accounts(sqlite_home).create("lee", "lee password")  # after the backup: the restore takes it away again
    db.reset_engines()
    assert _users(sqlite_home) == ["kim", "lee", "sam"]
    code, out, err = _restore(good.path, "--yes", capsys=capsys)
    assert code == 0, out + err
    assert _users(sqlite_home) == ["kim", "sam"]
    assert "Current database (SQLite): " in out and f"Backup {good.path}: {good.tables} tables" in out
    assert f"Restored {good.path}: {good.tables} tables, {good.rows:,} rows, the same as the backup." in out
    assert "systemctl --user start nextbox" in out
    target = sqlite_home / "nextbox.db"
    assert oct(stat.S_IMODE(target.stat().st_mode)) == "0o600"
    with sqlite3.connect(target) as c:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    # The safety copy holds the database as it was (lee too), and the words say how to undo.
    safety = _safety(sqlite_home / "backups")
    assert dbtools.list_backups(sqlite_home / "backups") == [good.path]  # --keep 14 never counts or removes it
    assert dbtools.prune_backups(sqlite_home / "backups", 1) == [] and safety[0].exists()
    assert len(safety) == 1 and f"Safety copy of the database as it was: {safety[0]}" in out
    assert f"To undo this restore: nextbox db restore {safety[0]}" in out
    with sqlite3.connect(safety[0]) as c:
        assert sorted(r[0] for r in c.execute("SELECT username FROM users")) == ["kim", "lee", "sam"]
    # ... and undoing works the same way.
    code, out, err = _restore(safety[0], "--yes", capsys=capsys)
    assert code == 0, out + err
    assert _users(sqlite_home) == ["kim", "lee", "sam"]
    assert not list(sqlite_home.glob(".nextbox.db.restoring"))


def test_nothing_happens_without_restore_typed(sqlite_home, capsys, monkeypatch):
    good = dbtools.backup(sqlite_home)
    Accounts(sqlite_home).create("lee", "lee password")
    db.reset_engines()
    for answer in ("", "yes", "restore", "RESTORE please"):
        monkeypatch.setattr("builtins.input", lambda prompt, a=answer: a)
        code, out, err = _restore(good.path, capsys=capsys)
        assert code == 1 and out.rstrip().endswith("Nothing was changed."), out + err
        assert "A safety copy of the current database is made first" in out
    assert _users(sqlite_home) == ["kim", "lee", "sam"]
    assert dbtools.list_backups(sqlite_home / "backups") == [good.path] and not _safety(sqlite_home / "backups")
    asked = []
    monkeypatch.setattr("builtins.input", lambda prompt: asked.append(prompt) or "RESTORE")
    code, out, err = _restore(good.path, capsys=capsys)
    assert code == 0 and asked == ["Type RESTORE to go ahead: "], out + err
    assert _users(sqlite_home) == ["kim", "sam"]


def test_refused_while_next_box_runs(sqlite_home, capsys, monkeypatch):
    good = dbtools.backup(sqlite_home)
    monkeypatch.setattr(cli, "service_active", lambda: True)
    code, out, err = _restore(good.path, "--yes", capsys=capsys)
    assert code == 1 and "Next Box is running, so nothing was restored" in err
    assert "systemctl --user stop nextbox" in err
    assert not _safety(sqlite_home / "backups")
    # systemd says no, but a Next Box answers on this computer's port (`nextbox serve` by hand, a container).
    monkeypatch.setattr(cli, "service_active", lambda: None)
    monkeypatch.setattr(cli, "web_app_answers", lambda port: port == 8799)
    monkeypatch.setenv("NEXTBOX_PORT", "8799")
    code, out, err = _restore(good.path, "--yes", capsys=capsys)
    assert code == 1 and "A Next Box answers on this computer (port 8799), so nothing was restored" in err
    assert not _safety(sqlite_home / "backups") and _users(sqlite_home) == ["kim", "sam"]


def test_the_port_check_asks_the_web_app(sqlite_home, capsys, monkeypatch):
    """`nextbox serve` started by hand: systemd knows nothing of it, the web app's /health answers."""
    import http.server
    import threading

    class Health(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/health" else 404)
            self.end_headers()

        def log_message(self, *a):
            pass
    server = http.server.HTTPServer(("127.0.0.1", 0), Health)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(cli, "web_app_answers", REAL_WEB_APP_ANSWERS)
        good = dbtools.backup(sqlite_home)
        monkeypatch.setenv("NEXTBOX_PORT", str(server.server_address[1]))
        code, out, err = _restore(good.path, "--yes", capsys=capsys)
        assert code == 1 and "A Next Box answers on this computer" in err, out + err
    finally:
        server.shutdown()
        server.server_close()
    assert not _safety(sqlite_home / "backups")


def test_unknown_service_state_is_said_not_taken_as_stopped(sqlite_home, capsys, monkeypatch):
    good = dbtools.backup(sqlite_home)
    monkeypatch.setattr(cli, "service_active", lambda: None)
    code, out, err = _restore(good.path, "--yes", capsys=capsys)
    assert code == 0, out + err
    assert "couldn't ask systemd whether Next Box is running" in err and "Make sure no Next Box uses" in err


def test_service_check_asks_systemd_and_says_when_it_cant_tell(monkeypatch):
    calls = []

    class Done:
        returncode = 0
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/bin/systemctl")
    monkeypatch.setattr(cli.subprocess, "run", lambda args, **k: calls.append(args) or Done())
    assert cli.service_active() is True
    assert calls == [["systemctl", "--user", "is-active", "--quiet", "nextbox"]]
    for code, state in ((3, False), (4, False), (1, None)):  # inactive, no such service, no user bus (sudo, ssh)
        Done.returncode = code
        assert cli.service_active() is state, code

    def timeout(args, **k):
        raise cli.subprocess.TimeoutExpired(args, 15)
    monkeypatch.setattr(cli.subprocess, "run", timeout)
    assert cli.service_active() is None
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)  # no systemctl at all (a container): can't tell
    assert cli.service_active() is None


def test_a_broken_or_foreign_sqlite_file_is_refused(sqlite_home, tmp_path, capsys):
    before = _users(sqlite_home)
    damaged = tmp_path / "damaged.db"
    damaged.write_bytes(dbtools.SQLITE_HEADER + b"\x00" * 90 + b"not really a database" * 50)
    foreign = tmp_path / "foreign.db"
    with sqlite3.connect(foreign) as c:
        c.execute("CREATE TABLE photos (x TEXT)")
    lookalike = tmp_path / "lookalike.db"  # the right table names, none of Next Box's columns
    with sqlite3.connect(lookalike) as c:
        c.execute("CREATE TABLE users (x TEXT)")
        c.execute("CREATE TABLE households (x TEXT)")
    for path, words in ((damaged, "is damaged"), (foreign, "isn't a Next Box backup"),
                        (lookalike, "isn't a Next Box backup (its households table has no id, name)"),
                        (tmp_path / "missing.db", "there's no file at")):
        code, out, err = _restore(path, "--yes", capsys=capsys)
        assert code == 1 and words in err and "Nothing was changed." in err, (path, out, err)
    assert _users(sqlite_home) == before and not (sqlite_home / "backups").exists()


def test_the_live_database_itself_is_not_a_backup(sqlite_home, capsys):
    code, out, err = _restore(sqlite_home / "nextbox.db", "--yes", capsys=capsys)
    assert code == 1 and "the database itself" in err
    assert _users(sqlite_home) == ["kim", "sam"]


def test_a_backup_from_an_older_next_box_restores(sqlite_home, capsys):
    """2.3.0's backups have no helper_tokens or print_jobs: Next Box makes those when it starts."""
    good = dbtools.backup(sqlite_home)
    with sqlite3.connect(good.path) as c:
        c.execute("DROP TABLE print_jobs")
        c.execute("DROP TABLE helper_tokens")
    code, out, err = _restore(good.path, "--yes", capsys=capsys)
    assert code == 0, out + err
    assert "It's from an older Next Box: it has no helper_tokens, print_jobs." in out
    with sqlite3.connect(sqlite_home / "nextbox.db") as c:
        assert not c.execute("SELECT 1 FROM sqlite_master WHERE name = 'print_jobs'").fetchall()
    assert _users(sqlite_home) == ["kim", "sam"]  # Next Box opening it makes the missing tables
    with sqlite3.connect(sqlite_home / "nextbox.db") as c:
        assert c.execute("SELECT COUNT(*) FROM print_jobs").fetchone() == (0,)


def test_a_sqlite_backup_on_a_postgres_next_box_and_the_other_way_round(sqlite_home, tmp_path, capsys, monkeypatch):
    good = dbtools.backup(sqlite_home)
    monkeypatch.setenv("DATABASE_URL", AWAY)
    code, out, err = _restore(good.path, "--yes", capsys=capsys)
    assert code == 1 and "that's a SQLite backup, but Next Box here uses PostgreSQL" in err
    assert SENTINEL not in out + err and "127.0.0.1" not in out + err
    monkeypatch.delenv("DATABASE_URL")
    dump = tmp_path / "nextbox-20261216-172448.sql"
    dump.write_text(_dump(["sam"]))
    code, out, err = _restore(dump, "--yes", capsys=capsys)
    assert code == 1 and "that's a PostgreSQL backup, but Next Box here uses a SQLite file" in err


def test_a_lookalike_dump_is_refused(tmp_path):
    dump = tmp_path / "nextbox-20261216-172448.sql"
    dump.write_text(_dump(["sam"]).replace("COPY public.users (username, household_id, hash)", "COPY public.users (x)"))
    with pytest.raises(ValueError, match=r"its users table has no username, household_id, hash"):
        dbtools.check_restore(dump)
    dump.write_text(_dump(["sam"]).replace("COPY public.users (username, household_id, hash)",
                                           'COPY public.users (username, email, household_id, "hash")'))
    assert dbtools.check_restore(dump).rows["users"] == 1


def test_ctrl_c_says_nothing_was_changed(sqlite_home, capsys, monkeypatch):
    good = dbtools.backup(sqlite_home)
    Accounts(sqlite_home).create("lee", "lee password")
    db.reset_engines()

    def ctrl_c(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr("builtins.input", ctrl_c)  # at the question
    code, out, err = _restore(good.path, capsys=capsys)
    assert code == 1 and out.rstrip().endswith("Nothing was changed.") and "Traceback" not in out + err
    monkeypatch.setattr(dbtools.shutil, "copyfileobj", ctrl_c)  # while the backup is copied in
    code, out, err = _restore(good.path, "--yes", capsys=capsys)
    assert code == 1 and "stopped (Ctrl+C) before the backup was put in place, so nothing was changed" in err
    assert not list(sqlite_home.glob(".nextbox.db.restoring")) and _users(sqlite_home) == ["kim", "lee", "sam"]


def test_ctrl_c_while_psql_runs_and_psql_s_error_is_shown(tmp_path, monkeypatch):
    """psql's own words, not the NOTICEs before them; a Ctrl+C stops psql before its COMMIT. No PostgreSQL needed."""
    dump = tmp_path / "nextbox-20261216-172448.sql"
    dump.write_text(_dump(["sam"]))
    source = dbtools.check_restore(dump)
    seen = []

    class Failed:
        returncode = 3
        stdout = ""
        stderr = "".join(f'NOTICE:  table "{t}" does not exist, skipping\n' for t in db.metadata.tables) * 2 + \
            f'psql:{dump}:40: ERROR:  invalid input syntax for type bigint: "x"\nCONTEXT:  COPY tickets, line 3\n'
    monkeypatch.setattr(dbtools.subprocess, "run", lambda args, **k: seen.append(args) or Failed())
    with pytest.raises(RuntimeError) as e:
        dbtools._restore_postgres(AWAY, source)
    assert "ERROR:  invalid input syntax for type bigint" in str(e.value) and "NOTICE" not in str(e.value)
    assert SENTINEL not in str(e.value)
    args = seen[0]
    assert args[args.index("-c") + 1].startswith("SET client_min_messages = warning;")
    assert args[-2:] == ["-c", f'RESET search_path;DROP TABLE IF EXISTS "{db.TEST_DATABASE_MARKER}";']

    def ctrl_c(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(dbtools.subprocess, "run", ctrl_c)
    with pytest.raises(RuntimeError, match=r"stopped \(Ctrl\+C\) while psql ran, so nothing was changed"):
        dbtools._restore_postgres(AWAY, source)


def test_the_test_database_marker_never_comes_through_a_restore(sqlite_home, capsys):
    """A backup of a test database carries its marker; a marked database gets real data restored into it. Either
    way the restored database isn't marked, so the test-database guard never takes it for a throwaway one."""
    marker = db.TEST_DATABASE_MARKER
    live = sqlite_home / "nextbox.db"
    with sqlite3.connect(live) as c:
        c.execute(f'CREATE TABLE "{marker}" (note TEXT)')
    marked = dbtools.backup(sqlite_home)
    with sqlite3.connect(marked.path) as c:
        assert c.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (marker,)).fetchall()
    code, out, err = _restore(marked.path, "--yes", capsys=capsys)
    assert code == 0, out + err
    with sqlite3.connect(live) as c:
        assert not c.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (marker,)).fetchall()
    assert _users(sqlite_home) == ["kim", "sam"]


def _dump(users: list[str], done: bool = True) -> str:
    text_ = "".join(f"CREATE TABLE public.{t} (\n    id integer\n);\n" for t in db.metadata.tables)
    text_ += "COPY public.users (username, household_id, hash) FROM stdin;\n"
    text_ += "".join(f"{u}\n" for u in users) + "\\.\n"
    return text_ + (f"\n{dbtools.PG_DUMP_DONE}\n" if done else "")


def test_a_cut_off_dump_is_refused_and_nothing_secret_is_said(sqlite_home, tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", AWAY)
    cut = tmp_path / "nextbox-20261216-172448.sql"
    cut.write_text(_dump(["sam", "kim"], done=False))
    code, out, err = _restore(cut, "--yes", capsys=capsys)
    assert code == 1 and "isn't a complete PostgreSQL backup" in err and "cut off" in err
    assert SENTINEL not in out + err
    # A complete one, but no psql here: says how to get it, before asking anything.
    cut.write_text(_dump(["sam", "kim"]))
    real_which = cli.shutil.which
    monkeypatch.setattr(cli.shutil, "which", lambda name: None if name == "psql" else real_which(name))
    code, out, err = _restore(cut, "--yes", capsys=capsys)
    assert code == 1 and "sudo apt install postgresql-client" in err and SENTINEL not in out + err
    # psql there, but PostgreSQL doesn't answer: one sentence, never the address.
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/bin/psql" if name == "psql" else real_which(name))
    code, out, err = _restore(cut, "--yes", capsys=capsys)
    assert code == 1 and "Can't reach the database" in err and "Nothing was changed." in err
    assert SENTINEL not in out + err and "127.0.0.1" not in out + err and "Traceback" not in err


def test_pg_conninfo_keeps_the_password_out_of_the_command_line():
    args, env = dbtools.pg_dump_args(f"postgresql://nextbox:{SENTINEL}@db.example:6543/next%20box?sslmode=require")
    conninfo, password = dbtools.pg_conninfo(f"postgresql://nextbox:{SENTINEL}@db.example:6543/next%20box?sslmode=require")
    assert args == ["pg_dump", "--no-owner", f"--dbname={conninfo}"] and env == {"PGPASSWORD": SENTINEL}
    assert password == SENTINEL and SENTINEL not in conninfo
    assert conninfo == "host='db.example' port='6543' user='nextbox' dbname='next box' sslmode='require'"


@pytest.mark.skipif(not PG, reason="PostgreSQL: pg_dump and psql against the test database's practice twin")
def test_postgres_round_trip_into_the_practice_twin(tmp_path, capsys, monkeypatch):
    # The backup: the test database with two people in it, as `nextbox db backup` makes it.
    home = tmp_path / "home"
    a = Accounts(home)
    a.create("sam", "sam password")
    a.create("kim", "kim password")
    good = dbtools.backup(home)
    assert good.path.suffix == ".sql"
    # And one as 2.3.0 made it, without print_jobs.
    with db.database(PG).begin() as conn:
        conn.execute(text("DROP TABLE print_jobs CASCADE"))
    older = dbtools.backup(home, need=set(db.metadata.tables) - {"print_jobs"}).path
    db.reset_engines()
    # The database it goes back into: the practice twin, holding someone else.
    twin = spare_postgres_url(PG)
    db.metadata.drop_all(db.database(twin))
    db.reset_engines()
    monkeypatch.setenv("DATABASE_URL", twin)
    monkeypatch.setattr(cli, "service_active", lambda: False)
    monkeypatch.setattr(cli, "web_app_answers", lambda port: False)
    there = tmp_path / "there"
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(there))
    try:
        Accounts(there).create("lee", "lee password")
        db.reset_engines()
        assert _users(twin) == ["lee"]
        code, out, err = _restore(good.path, "--yes", capsys=capsys)
        assert code == 0, out + err
        assert "Current database (PostgreSQL): " in out
        assert f"Restored {good.path}: {good.tables} tables, {good.rows:,} rows, the same as the backup." in out
        assert _users(twin) == ["kim", "sam"]
        # pg_dump --no-owner, psql as the app's own role: every table belongs to it.
        with db.database(twin).connect() as conn:
            me = conn.execute(text("SELECT current_user")).scalar()
            owners = dict(conn.execute(text("SELECT tablename, tableowner FROM pg_tables "
                                            "WHERE schemaname = current_schema()")).all())
        assert all(owners[t] == me for t in db.metadata.tables), owners
        # The safety copy holds the twin as it was.
        safety = _safety(there / "backups")
        assert dbtools.list_backups(there / "backups") == []  # never counted by --keep
        assert len(safety) == 1 and safety[0].suffix == ".sql" and "lee" in safety[0].read_text()
        assert f"To undo this restore: nextbox db restore {safety[0]}" in out
        password = make_url(PG).password or ""
        assert (not password or f":{password}@" not in out + err) and "postgresql://" not in out + err
        # New rows get new ids after a restore (the dump's setval moved the counters on).
        Accounts(there).create("pat", "pat password")
        assert _users(twin) == ["kim", "pat", "sam"]
        # A dump that fails halfway changes nothing (one transaction).
        broken = tmp_path / "nextbox-20261216-000000.sql"
        broken.write_text(good.path.read_text().replace("COPY public.users ", "COPY public.no_such_table ", 1))
        db.reset_engines()
        code, out, err = _restore(broken, "--yes", capsys=capsys)
        assert code == 1 and "psql stopped, so nothing was changed" in err, out + err
        assert "ERROR:" in err and "no_such_table" in err and "NOTICE" not in err  # psql's reason, not its notices
        assert _users(twin) == ["kim", "pat", "sam"]
        assert (not password or f":{password}@" not in out + err) and "postgresql://" not in out + err
        # The backup came from the (marked) test database, and the twin is marked again now: a restore leaves no
        # marker either way.
        assert good.path.read_text().count(f"CREATE TABLE public.{db.TEST_DATABASE_MARKER} ") == 1
        with db.database(twin).begin() as conn:
            conn.execute(text(f'CREATE TABLE IF NOT EXISTS "{db.TEST_DATABASE_MARKER}" (note TEXT)'))
        db.reset_engines()
        code, out, err = _restore(good.path, "--yes", capsys=capsys)
        assert code == 0, out + err
        assert not _has_marker(twin)
        # A new, empty database (disaster recovery, a new PC): nothing to make a safety copy of.
        db.reset_engines()
        db.metadata.drop_all(db.database(twin))
        db.reset_engines()
        before = set(_safety(there / "backups"))
        code, out, err = _restore(good.path, "--yes", capsys=capsys)
        assert code == 0, out + err
        assert "Current database (PostgreSQL): none yet" in out and "Safety copy" not in out
        assert set(_safety(there / "backups")) == before and _users(twin) == ["kim", "sam"]
        # Half made: an older backup restored (no print_jobs), and before Next Box starts, restored again (the
        # undo command): the safety copy is of the tables that are there.
        db.reset_engines()
        code, out, err = _restore(older, "--yes", capsys=capsys)
        assert code == 0 and "it has no print_jobs" in out, out + err
        assert "print_jobs" not in dbtools._pg_counts(twin, list(db.metadata.tables))
        before = set(_safety(there / "backups"))
        code, out, err = _restore(good.path, "--yes", capsys=capsys)
        assert code == 0, out + err
        [newest] = set(_safety(there / "backups")) - before  # made the same second: named -2, -3 ...
        assert "Safety copy" in out and "CREATE TABLE public.print_jobs " not in newest.read_text()
    finally:
        db.reset_engines()
        db.metadata.drop_all(db.database(twin))
        db.reset_engines()
        # A restore removes the test-database marker (as it must), but the twin is still the tests' own: mark it
        # again, or the next run's guard would stop at it once other tests have filled it.
        with db.database(twin).begin() as conn:
            conn.execute(text(f'CREATE TABLE IF NOT EXISTS "{db.TEST_DATABASE_MARKER}" (note TEXT)'))
        db.metadata.drop_all(db.database(twin))
        db.reset_engines()


def _has_marker(url: str) -> bool:
    from sqlalchemy import create_engine, inspect
    engine = create_engine(db._engine_url(url))
    try:
        return db.TEST_DATABASE_MARKER in inspect(engine).get_table_names()
    finally:
        engine.dispose()



def _fill(home) -> None:
    """Rows of several kinds in several tables: people, households, labels and a ticket with a picture (bytes)."""
    a = Accounts(home)
    for name in ("sam", "kim", "lee"):
        a.create(name, f"{name} password")
    engine = db.database(home)
    with engine.begin() as conn:
        household = conn.execute(text("SELECT household_id FROM users WHERE username = 'sam'")).scalar()
        conn.execute(db.tags.insert(), [{"owner": "sam", "name": f"tag {i}", "color": "red", "position": i}
                                        for i in range(5)])
        conn.execute(db.tickets.insert(), [{"id": f"t{i}", "household_id": household, "by": "sam",
                                            "created_at": f"2026-12-1{i}T09:00:00", "record": {"n": i, "w": "é\n"},
                                            "png": bytes(range(256)) * (i + 1)} for i in range(3)])
    db.reset_engines()


def _exact_rows(url: str) -> dict[str, list]:
    """Every row of every Next Box table, in a fixed order (PostgreSQL: each row as text, so bytes and JSON too)."""
    from sqlalchemy import create_engine, inspect
    engine = create_engine(db._engine_url(url))
    try:
        with engine.connect() as conn:
            have = set(inspect(conn).get_table_names())
            if engine.dialect.name == "postgresql":
                return {t: conn.execute(text(f'SELECT t::text FROM "{t}" t ORDER BY 1')).scalars().all()
                        for t in db.metadata.tables if t in have}
            return {t: sorted(map(repr, conn.execute(text(f'SELECT * FROM "{t}"')).all()))
                    for t in db.metadata.tables if t in have}
    finally:
        engine.dispose()


def _three_states(there, url: str, good, want: dict, capsys, marker_too: bool) -> None:
    """Restore `good` into the database at `url` (Next Box's data folder `there`) as it is (a) with no tables at
    all, (b) with Next Box's tables, empty, and (c) filled with other data: each ends with the backup's exact rows."""
    from sqlalchemy import create_engine, inspect
    for state in ("no tables", "empty tables", "other data"):
        db.reset_engines()
        db.metadata.drop_all(db.database(url))
        db.reset_engines()
        if state == "no tables":
            engine = create_engine(db._engine_url(url))
            with engine.begin() as conn:
                conn.execute(text(f'DROP TABLE IF EXISTS "{db.TEST_DATABASE_MARKER}"'))
                assert inspect(conn).get_table_names() == []
            engine.dispose()
        elif state == "empty tables":
            db.metadata.create_all(db.database(url))
            assert not any(_exact_rows(url).values())
        else:
            Accounts(there).create("pat", "pat password")
            Accounts(there).create("someone", "someone password")
        db.reset_engines()
        before = set(_safety(there / "backups"))
        code, out, err = _restore(good.path, "--yes", capsys=capsys)
        assert code == 0 and "the same as the backup" in out, (state, out, err)
        made = set(_safety(there / "backups")) - before
        # PostgreSQL with none of Next Box's tables is "none yet" (nothing to copy); a SQLite file is copied.
        nothing = state == "no tables" and dbtools.is_postgres(url)
        assert len(made) == (0 if nothing else 1) and ("none yet" in out) == nothing, (state, out)
        assert _exact_rows(url) == want, state
        if marker_too:
            engine = create_engine(db._engine_url(url))
            assert db.TEST_DATABASE_MARKER not in inspect(engine).get_table_names()
            engine.dispose()


@pytest.mark.skipif(not PG, reason="PostgreSQL: pg_dump and psql against the test database's practice twin")
def test_postgres_restore_into_an_empty_an_unfilled_and_a_full_database(tmp_path, capsys, monkeypatch):
    """The owner's case: a real database that's empty (no tables, as after createdb), or has Next Box's tables with
    nothing in them, or holds other data: the restore ends with exactly the backup's rows in every table."""
    home = tmp_path / "home"
    _fill(home)
    good = dbtools.backup(home)
    want = _exact_rows(PG)
    assert len(want["users"]) == 3 and len(want["tags"]) == 5 and len(want["tickets"]) == 3
    twin = spare_postgres_url(PG)
    monkeypatch.setenv("DATABASE_URL", twin)
    monkeypatch.setattr(cli, "service_active", lambda: False)
    monkeypatch.setattr(cli, "web_app_answers", lambda port: False)
    there = tmp_path / "there"
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(there))
    try:
        _three_states(there, twin, good, want, capsys, marker_too=True)
    finally:
        db.reset_engines()
        db.metadata.drop_all(db.database(twin))
        db.reset_engines()
        from sqlalchemy import create_engine
        engine = create_engine(db._engine_url(twin))
        with engine.begin() as conn:  # the twin is the tests' own: marked again for the next run's guard
            conn.execute(text(f'CREATE TABLE IF NOT EXISTS "{db.TEST_DATABASE_MARKER}" (note TEXT)'))
        engine.dispose()


def test_sqlite_restore_into_an_empty_an_unfilled_and_a_full_database(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    home = tmp_path / "home"
    _fill(home)
    good = dbtools.backup(home)
    want = _exact_rows(db.url_for(home))
    there = tmp_path / "there"
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(there))
    monkeypatch.setattr(cli, "service_active", lambda: False)
    monkeypatch.setattr(cli, "web_app_answers", lambda port: False)
    there.mkdir()
    _three_states(there, db.url_for(there), good, want, capsys, marker_too=False)
    # And no file at all (a new computer): nothing to make a safety copy of.
    (there / "nextbox.db").unlink()
    code, out, err = _restore(good.path, "--yes", capsys=capsys)
    assert code == 0 and "Current database (SQLite): none yet" in out, out + err
    assert _exact_rows(db.url_for(there)) == want
