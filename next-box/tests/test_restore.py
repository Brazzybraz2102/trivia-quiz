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
SENTINEL = "SENTINEL-restore-pw-9"
AWAY = f"postgresql://nextbox:{SENTINEL}@127.0.0.1:1/nextbox"  # nothing listens on port 1


@pytest.fixture
def sqlite_home(tmp_path, monkeypatch):
    """A Next Box on its SQLite file (whatever database this run uses), stopped, with two people in it."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    data = tmp_path / "data"
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(data))
    monkeypatch.setattr(cli, "service_active", lambda: False)
    a = Accounts(data)
    a.create("sam", "sam password")
    a.create("kim", "kim password")
    db.reset_engines()
    return data


def _users(url_or_dir) -> list[str]:
    with db.database(url_or_dir).connect() as conn:
        return sorted(r[0] for r in conn.execute(text("SELECT username FROM users")))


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
    safety = [p for p in dbtools.list_backups(sqlite_home / "backups") if p != good.path]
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
    assert dbtools.list_backups(sqlite_home / "backups") == [good.path]  # no safety copy either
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
    assert dbtools.list_backups(sqlite_home / "backups") == [good.path]


def test_service_check_asks_systemd_and_skips_without_it(monkeypatch):
    calls = []

    class Done:
        returncode = 0
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/bin/systemctl")
    monkeypatch.setattr(cli.subprocess, "run", lambda args, **k: calls.append(args) or Done())
    assert cli.service_active() is True
    assert calls == [["systemctl", "--user", "is-active", "--quiet", "nextbox"]]
    Done.returncode = 3  # inactive
    assert cli.service_active() is False
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)  # no systemctl at all: nothing to ask
    assert cli.service_active() is False and len(calls) == 2


def test_a_broken_or_foreign_sqlite_file_is_refused(sqlite_home, tmp_path, capsys):
    before = _users(sqlite_home)
    damaged = tmp_path / "damaged.db"
    damaged.write_bytes(dbtools.SQLITE_HEADER + b"\x00" * 90 + b"not really a database" * 50)
    foreign = tmp_path / "foreign.db"
    with sqlite3.connect(foreign) as c:
        c.execute("CREATE TABLE photos (x TEXT)")
    for path, words in ((damaged, "is damaged"), (foreign, "isn't a Next Box backup"),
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


def _dump(users: list[str], done: bool = True) -> str:
    text_ = "".join(f"CREATE TABLE public.{t} (\n    id integer\n);\n" for t in db.metadata.tables)
    text_ += "COPY public.users (username) FROM stdin;\n" + "".join(f"{u}\n" for u in users) + "\\.\n"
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
    # The database it goes back into: the practice twin, holding someone else.
    twin = spare_postgres_url(PG)
    db.metadata.drop_all(db.database(twin))
    db.reset_engines()
    monkeypatch.setenv("DATABASE_URL", twin)
    monkeypatch.setattr(cli, "service_active", lambda: False)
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
        safety = dbtools.list_backups(there / "backups")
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
        assert _users(twin) == ["kim", "pat", "sam"]
        assert (not password or f":{password}@" not in out + err) and "postgresql://" not in out + err
    finally:
        db.reset_engines()
        db.metadata.drop_all(db.database(twin))
        db.reset_engines()
