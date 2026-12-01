"""Backups you can trust (SPEC §16): `nextbox db backup` checks the copy it made, `--keep N` keeps the newest N, the
nightly timer is written by install.sh but never turned on by a script, and doctor says where backups stand."""
from __future__ import annotations

import io
import os
import shutil
import sqlite3
import stat
import time
from pathlib import Path

import pytest

from nextbox import cli, db, dbtools, doctor
from nextbox.auth import Accounts
from nextbox.config import PROJECT_DIR, Settings

ON_POSTGRES = bool(os.environ.get("DATABASE_URL"))


def _mode(p: Path) -> str:
    return oct(stat.S_IMODE(p.stat().st_mode))


def test_backup_is_a_checked_private_copy(tmp_path):
    a = Accounts(tmp_path)
    a.create("sam", "sam password")
    a.create("kim", "kim password")
    report = dbtools.backup(tmp_path)
    assert report.path.parent == tmp_path / "backups" and _mode(report.path) == "0o600"
    assert report.tables == len(db.metadata.tables) and report.rows >= 3  # two people and their household
    assert report.removed == [] and report.kept == 0
    words = report.words()
    assert words[0] == f"Saved {report.path}"
    assert words[1] == f"Checked: {report.tables} tables, {report.rows:,} rows, the same as the database."
    assert len(words) == 2  # nothing about keeping: --keep wasn't asked for
    if ON_POSTGRES:
        text = report.path.read_text()
        assert report.path.suffix == ".sql" and dbtools.PG_DUMP_DONE in text
        assert "CREATE TABLE public.users" in text and "sam" in text
    else:
        assert report.path.suffix == ".db"
        with sqlite3.connect(report.path) as c:
            assert sorted(r[0] for r in c.execute("SELECT username FROM users")) == ["kim", "sam"]


@pytest.mark.skipif(ON_POSTGRES, reason="the SQLite check")
def test_sqlite_copy_that_does_not_match_is_deleted(tmp_path, monkeypatch):
    Accounts(tmp_path).create("sam", "sam password")
    real = dbtools._sqlite_counts
    seen = []

    def wrong(conn):  # the second count (the copy's) comes back different
        seen.append(conn)
        counts = real(conn)
        return {**counts, "users": counts["users"] + 1} if len(seen) == 2 else counts
    monkeypatch.setattr(dbtools, "_sqlite_counts", wrong)
    with pytest.raises(RuntimeError) as e:
        dbtools.backup(tmp_path)
    assert "didn't match" in str(e.value) and "nextbox doctor" in str(e.value)
    assert list((tmp_path / "backups").iterdir()) == []  # the bad copy is gone


def test_pg_dump_check_wants_the_completion_line_and_every_table():
    good = "".join(f"CREATE TABLE public.{t} (\n    id integer\n);\n" for t in db.metadata.tables)
    good += "COPY public.users (username) FROM stdin;\nsam\nkim\n\\.\n\nCOPY public.tasks (id) FROM stdin;\n1\n\\.\n"
    check = lambda text: dbtools.check_pg_dump(io.StringIO(text))  # read line by line, like the file
    assert check(good + f"\n{dbtools.PG_DUMP_DONE}\n") == (len(db.metadata.tables), 3)
    assert check(good) == (None, 0)  # cut off: no completion line
    missing = good.replace("CREATE TABLE public.journal (", "CREATE TABLE public.journal_old (")
    assert check(missing + dbtools.PG_DUMP_DONE) == (None, 0)


@pytest.mark.skipif(ON_POSTGRES, reason="a missing SQLite file")
def test_no_database_yet_means_nothing_to_copy(tmp_path):
    with pytest.raises(RuntimeError) as e:
        dbtools.backup(tmp_path)
    assert "no database at" in str(e.value) and not (tmp_path / "nextbox.db").exists()  # and none was made


def test_keep_removes_only_older_copies_this_command_made(tmp_path):
    Accounts(tmp_path).create("sam", "sam password")
    folder = tmp_path / "backups"
    folder.mkdir()
    suffix = ".sql" if ON_POSTGRES else ".db"
    old = [folder / f"nextbox-2026010{i}-033000{suffix}" for i in range(1, 6)]
    for p in old:
        p.write_bytes(b"old copy")
    other_kind = folder / ("nextbox-20251210-033000.db" if ON_POSTGRES else "nextbox-20251210-033000.sql")
    other_kind.write_bytes(b"a copy from before the move to the other database")
    (folder / "before-move-2026-01-15").mkdir()  # what a move set aside (move.py): never touched
    (folder / "before-move-2026-01-15" / "nextbox.db").write_bytes(b"kept")
    mine = folder / "my-own-copy.db"  # something a person put there: never touched
    mine.write_bytes(b"mine")
    report = dbtools.backup(tmp_path, keep=3)
    assert report.kept == 3
    left = dbtools.list_backups(folder)
    assert left[0] == report.path and len(left) == 3 and old[4] in left  # the newest three, the new one first
    assert sorted(report.removed) == sorted(old[:3] + [other_kind]) and not any(p.exists() for p in report.removed)
    assert (folder / "before-move-2026-01-15" / "nextbox.db").exists() and mine.exists()
    assert report.words()[2] == "Kept the newest 3 copies and removed 4 older ones."
    again = dbtools.backup(tmp_path, keep=4)
    assert again.removed == [] and again.words()[2] == "Kept the newest 4 copies; nothing older to remove."
    with pytest.raises(ValueError):
        dbtools.backup(tmp_path, keep=0)


def test_two_copies_in_one_second_never_share_a_name(tmp_path, monkeypatch):
    Accounts(tmp_path).create("sam", "sam password")

    class Frozen(dbtools.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 1, 3, 30, 0)
    monkeypatch.setattr(dbtools, "datetime", Frozen)
    first, second = dbtools.backup(tmp_path), dbtools.backup(tmp_path)
    assert first.path.name.startswith("nextbox-20261201-033000") and second.path.name.endswith("-2" + first.path.suffix)
    assert first.path.exists() and second.path.exists()
    assert [p.name for p in dbtools.list_backups(tmp_path / "backups")] == [second.path.name, first.path.name]


def test_cli_backup_says_it_in_plain_words(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))
    Accounts(tmp_path).create("sam", "sam password")
    assert cli.main(["db", "backup", "--keep", "2"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Saved ") and "Checked: " in out and "the same as the database." in out
    assert "Kept the newest 2 copies; nothing older to remove." in out
    assert cli.main(["db", "backup", "--keep", "0"]) == 1
    assert "1 or more" in capsys.readouterr().err


# --- doctor: where backups stand ------------------------------------------------------------------------------------
def _doctor_lines(tmp_path, monkeypatch, timer: str, copies=()):
    monkeypatch.setattr(doctor, "_timer_state", lambda: timer)
    folder = tmp_path / "backups"
    shutil.rmtree(folder, ignore_errors=True)  # each call starts from an empty backups/
    folder.mkdir()
    for name, days_old in copies:
        p = folder / name
        p.write_bytes(b"copy")
        os.utime(p, (time.time() - days_old * 86400,) * 2)
    said = []
    doctor._backup_checks(Settings(data_dir=tmp_path), lambda mark, text, fix="": said.append((mark, text, fix)))
    return said


def test_doctor_says_when_the_last_backup_was_and_how_to_turn_them_on(tmp_path, monkeypatch):
    said = _doctor_lines(tmp_path, monkeypatch, "disabled")
    assert said[0][0] == doctor.NOTE and said[0][1] == "no backup copy of the database yet"
    assert ".venv/bin/nextbox db backup" in said[0][2]
    assert said[1] == (doctor.NOTE, "daily backups are off", f"turn them on with: {doctor.BACKUP_ON}")
    assert doctor.BACKUP_ON == "systemctl --user enable --now nextbox-backup.timer"

    said = _doctor_lines(tmp_path, monkeypatch, "enabled", [("nextbox-20261130-033000.db", 0.5), ("nextbox-20261129-033000.db", 1.5)])
    assert said[0][0] == doctor.OK and said[0][1].startswith("last backup copy: today (nextbox-20261130-033000.db, in ")
    assert said[1][0] == doctor.OK and said[1][1].startswith("daily backups are on (")

    said = _doctor_lines(tmp_path, monkeypatch, "enabled", [("nextbox-20261120-033000.sql", 5)])
    assert said[0][1].startswith("last backup copy: 5 days ago (")
    assert said[1][0] == doctor.BAD and said[1][1] == "daily backups are on, but no copy was made in the last two days"
    assert "journalctl --user -u nextbox-backup" in said[1][2]

    said = _doctor_lines(tmp_path, monkeypatch, "not-found", [("nextbox-20261130-033000.db", 1.2)])
    assert said[0][1].startswith("last backup copy: yesterday (")
    assert said[1][1] == "daily backups aren't set up yet" and "install.sh again" in said[1][2] and doctor.BACKUP_ON in said[1][2]

    assert len(_doctor_lines(tmp_path, monkeypatch, "no-systemd")) == 1  # nothing to turn on without systemd


def test_doctor_never_mentions_backups_when_hosted(monkeypatch, tmp_path):
    """The host keeps that database and its backups; there's no timer to turn on there."""
    monkeypatch.setattr(doctor, "_timer_state", lambda: (_ for _ in ()).throw(AssertionError("hosted never asks systemd")))
    said = []
    settings = Settings(data_dir=tmp_path, hosted=True, server_key="")
    doctor._checks(settings, Accounts(tmp_path), lambda mark, text, fix="": said.append(text))
    assert not any("backup" in t for t in said)


# --- install.sh writes the timer, off; move-out.sh --forget takes it away ---------------------------------------------
def test_install_writes_the_timer_but_never_turns_it_on():
    install = (PROJECT_DIR / "scripts" / "install.sh").read_text()
    assert "nextbox-backup.service" in install and "nextbox-backup.timer" in install
    assert "ExecStart=%h/.local/share/nextbox/app/.venv/bin/nextbox db backup --keep 14" in install
    assert "OnCalendar=*-*-* 03:30:00" in install and "Persistent=true" in install and "Type=oneshot" in install
    for line in install.splitlines():
        if "systemctl --user enable" in line and "nextbox-backup" in line:
            assert line.strip().startswith("echo "), line  # the command is only ever shown to the person
    assert "disable --now nextbox-backup.timer" in install  # moved away: the timer goes off with the service
    assert dbtools.BACKUP_KEEP == 14
    out = (PROJECT_DIR / "scripts" / "move-out.sh").read_text()
    assert "disable --now nextbox-backup.timer" in out and "nextbox-backup.timer\"" in out
