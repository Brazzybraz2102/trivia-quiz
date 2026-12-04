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


# --- --to: a second checked copy on another disk (SPEC §16) ---------------------------------------------------------
@pytest.fixture
def other_disk(tmp_path_factory):
    """A folder outside the data folder, with a space in its name (like "My Passport" or "USB stick")."""
    return tmp_path_factory.mktemp("other disk") / "Next Box backups"


def test_to_puts_a_checked_copy_in_a_folder_with_a_space_in_its_name(tmp_path, other_disk):
    Accounts(tmp_path).create("sam", "sam password")
    assert " " in str(other_disk) and not other_disk.exists()
    report = dbtools.backup(tmp_path, to=other_disk)
    assert other_disk.is_dir()  # made, since it was missing
    assert report.copy == other_disk / report.path.name and report.copy_error == ""
    assert report.copy.read_bytes() == report.path.read_bytes() and report.copy_bytes == report.path.stat().st_size
    assert _mode(report.copy) == "0o600"
    assert report.words()[2] == f"Copied to {report.copy} and checked: the same {report.copy_bytes:,} bytes."
    assert [p.name for p in other_disk.iterdir()] == [report.path.name]  # no test or half-made file left behind
    again = dbtools.backup(tmp_path, to=str(other_disk))
    assert dbtools.BACKUP_NAMES.match(again.copy.name) and again.copy.name == again.path.name
    assert len(dbtools.list_backups(other_disk)) == 2


def test_keep_applies_in_the_to_folder_and_touches_nothing_else_there(tmp_path, other_disk):
    Accounts(tmp_path).create("sam", "sam password")
    other_disk.mkdir(parents=True)
    suffix = ".sql" if ON_POSTGRES else ".db"
    old = [other_disk / f"nextbox-2026010{i}-033000{suffix}" for i in range(1, 5)]
    for p in old:
        p.write_bytes(b"old copy")
    theirs = [other_disk / "holiday photos.jpg", other_disk / "nextbox-old.db", other_disk / "nextbox.db"]
    for p in theirs:
        p.write_bytes(b"not a backup this command made")
    (other_disk / "before-move-2026-01-15").mkdir()
    report = dbtools.backup(tmp_path, keep=2, to=other_disk)
    assert sorted(report.copy_removed) == sorted(old[:3]) and old[3].exists() and report.copy.exists()
    assert all(p.exists() for p in theirs) and (other_disk / "before-move-2026-01-15").is_dir()
    assert dbtools.list_backups(other_disk) == [report.copy, old[3]]
    assert report.words()[-1] == "There too, kept the newest 2 copies and removed 3 older ones."


def test_to_is_refused_in_one_plain_sentence_before_anything_is_made(tmp_path, tmp_path_factory, monkeypatch):
    Accounts(tmp_path).create("sam", "sam password")
    media = tmp_path_factory.mktemp("media")  # stands in for /media: the USB stick isn't plugged in
    monkeypatch.setattr(dbtools, "REMOVABLE_ROOTS", (str(media),))
    a_file = tmp_path_factory.mktemp("files") / "notes.txt"
    a_file.write_text("hi")
    cases = {
        "/": "can't be / itself",
        str(tmp_path): "inside Next Box's data folder",
        str(tmp_path / "backups" / "spare"): "inside Next Box's data folder",
        str(media / "mike" / "USB stick" / "nextbox"): "plug in the disk or USB stick",
        str(a_file): "is a file, not a folder",
        "/proc/nextbox backups": "can't make the folder",
        "/proc": "can't write in /proc",
    }
    for to, words in cases.items():
        with pytest.raises(ValueError) as e:
            dbtools.backup(tmp_path, to=to)
        said = str(e.value)
        assert words in said and "\n" not in said and ". " not in said, (to, said)  # one sentence
    assert dbtools.list_backups(tmp_path / "backups") == []  # nothing was made for any of them
    assert not (media / "mike").exists()  # and no stand-in folder on the main disk


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write in a read-only folder")
def test_to_folder_that_is_not_writable_is_refused(tmp_path, other_disk):
    Accounts(tmp_path).create("sam", "sam password")
    other_disk.mkdir(parents=True)
    other_disk.chmod(0o500)
    try:
        with pytest.raises(ValueError) as e:
            dbtools.backup(tmp_path, to=other_disk)
        assert "can't write in" in str(e.value)
    finally:
        other_disk.chmod(0o700)


def test_a_second_copy_that_does_not_match_is_deleted_and_the_first_stays(tmp_path, other_disk, monkeypatch):
    Accounts(tmp_path).create("sam", "sam password")
    real = dbtools._sha256
    monkeypatch.setattr(dbtools, "_sha256",  # the copy reads back different from the first
                        lambda path: "0" * 64 if path.name.endswith(".partial") else real(path))
    report = dbtools.backup(tmp_path, keep=3, to=other_disk)
    assert report.copy is None and "didn't match, so it was deleted" in report.copy_error
    assert "backups/ is fine" in report.copy_error
    assert report.path.exists() and list(other_disk.iterdir()) == []
    assert not any("Copied to" in w for w in report.words())


def test_cli_to_and_the_env_setting(tmp_path, other_disk, tmp_path_factory, monkeypatch, capsys):
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))
    monkeypatch.delenv("NEXTBOX_BACKUP_TO", raising=False)
    Accounts(tmp_path).create("sam", "sam password")
    assert cli.main(["db", "backup", "--keep", "2", "--to", str(other_disk)]) == 0
    out = capsys.readouterr().out
    assert f"Copied to {other_disk}/nextbox-" in out and "There too, kept the newest 2 copies" in out

    elsewhere = tmp_path_factory.mktemp("synced folder")
    monkeypatch.setenv("NEXTBOX_BACKUP_TO", str(elsewhere))  # .env's setting, when --to isn't typed
    assert cli.main(["db", "backup"]) == 0
    assert f"Copied to {elsewhere}/nextbox-" in capsys.readouterr().out and len(dbtools.list_backups(elsewhere)) == 1
    assert cli.main(["db", "backup", "--to", str(other_disk)]) == 0  # a typed --to wins
    capsys.readouterr()
    assert len(dbtools.list_backups(elsewhere)) == 1 and len(dbtools.list_backups(other_disk)) == 2

    # The nightly backup with the USB stick unplugged: tonight's copy is still made, and the error says why
    media = tmp_path_factory.mktemp("media")
    monkeypatch.setattr(dbtools, "REMOVABLE_ROOTS", (str(media),))
    monkeypatch.setenv("NEXTBOX_BACKUP_TO", str(media / "mike" / "USB"))
    before = len(dbtools.list_backups(tmp_path / "backups"))
    assert cli.main(["db", "backup", "--keep", "14"]) == 1
    cap = capsys.readouterr()
    assert cap.out.startswith("Saved ") and "Copied to" not in cap.out
    assert "NEXTBOX_BACKUP_TO in .env" in cap.err and "plug in the disk or USB stick" in cap.err
    assert len(dbtools.list_backups(tmp_path / "backups")) == before + 1

    # A typed --to that's refused: nothing is made
    assert cli.main(["db", "backup", "--to", str(tmp_path / "backups")]) == 1
    assert "inside Next Box's data folder" in capsys.readouterr().err
    assert len(dbtools.list_backups(tmp_path / "backups")) == before + 1


def test_hosted_backup_says_the_folder_is_temporary(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))
    monkeypatch.delenv("NEXTBOX_BACKUP_TO", raising=False)
    Accounts(tmp_path).create("sam", "sam password")
    assert cli.main(["db", "backup"]) == 0
    assert dbtools.HOSTED_NOTE not in capsys.readouterr().out  # at home: nothing about it
    monkeypatch.setenv("NEXTBOX_HOSTED", "1")
    assert cli.main(["db", "backup"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Saved ") and out.rstrip().endswith(dbtools.HOSTED_NOTE)
    assert "temporary" in dbtools.HOSTED_NOTE and "the hosting company keeps the database" in dbtools.HOSTED_NOTE


def test_unit_line_for_the_second_folder(tmp_path):
    assert dbtools.backup_unit_line("") == "" and dbtools.backup_unit_line("a\nb") == ""
    folder = tmp_path / "My Passport" / '50% "off"'
    line = dbtools.backup_unit_line(str(folder), tmp_path / "data")
    assert folder.is_dir()  # made at install time when it can be
    esc = str(folder).replace("%", "%%").replace('"', '\\"')
    assert line == f'ReadWritePaths="-{esc}"'
    if shutil.which("systemd-analyze"):  # systemd's own parser reads it as one absolute path (nothing ignored)
        import subprocess
        unit = tmp_path / "nextbox-backup.service"
        unit.write_text(f"[Unit]\nDescription=t\n[Service]\nType=oneshot\nExecStart=/bin/true\n"
                        f"ProtectSystem=strict\n{line}\n")
        r = subprocess.run(["systemd-analyze", "verify", str(unit)], capture_output=True, text=True, timeout=60)
        assert "ReadWritePaths" not in r.stderr, r.stderr


# --- doctor and the second folder; no nag on a moved-away PC or when hosted ------------------------------------------
def _said(settings, monkeypatch, timer="no-systemd"):
    monkeypatch.setattr(doctor, "_timer_state", lambda: timer)
    said = []
    doctor._backup_checks(settings, lambda mark, text, fix="": said.append((mark, text, fix)))
    return said


def test_doctor_on_the_second_backup_folder(tmp_path, other_disk, monkeypatch):
    settings = Settings(data_dir=tmp_path, backup_to=str(other_disk))
    said = _said(settings, monkeypatch)
    assert said[1][0] == doctor.NOTE and said[1][1].startswith("the second backup folder isn't there: ")
    assert "NEXTBOX_BACKUP_TO" in said[1][1] and "plug in" in said[1][2]
    other_disk.mkdir(parents=True)
    said = _said(settings, monkeypatch)
    assert said[1][1] == f"no copy in the second backup folder yet ({other_disk})"
    (other_disk / "nextbox-20261201-033000.db").write_bytes(b"copy")
    said = _said(settings, monkeypatch)
    assert said[1][0] == doctor.OK and said[1][1].startswith("last copy in the second backup folder: today (")
    assert len(said) == 2  # without systemd: nothing about the timer

    unit = tmp_path / "nextbox-backup.service"
    monkeypatch.setattr(doctor, "_backup_unit", lambda: unit)
    unit.write_text("[Service]\nReadWritePaths=%h/.local/share/nextbox\n\n")  # written before the setting was there
    said = _said(settings, monkeypatch, "disabled")
    assert "the nightly backup isn't allowed to write in the second backup folder yet" in [t for _, t, _ in said]
    unit.write_text(f"[Service]\nReadWritePaths=%h/.local/share/nextbox\n{dbtools.backup_unit_line(str(other_disk))}\n")
    said = _said(settings, monkeypatch, "disabled")
    assert not any("isn't allowed" in t for _, t, _ in said) and said[-1][1] == "daily backups are off"
    # doctor's own voice, like its other lines: starts lower case, no full stop at the end
    assert all(t[0].islower() and not t.endswith(".") for _, t, _ in said)


def test_doctor_never_mentions_backups_when_hosted_even_with_a_second_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(doctor, "_timer_state",
                        lambda: (_ for _ in ()).throw(AssertionError("hosted never asks systemd")))
    said = []
    settings = Settings(data_dir=tmp_path, hosted=True, server_key="", backup_to=str(tmp_path / "x"))
    doctor._checks(settings, Accounts(tmp_path), lambda mark, text, fix="": said.append(text + fix))
    assert not any("backup" in t.lower() for t in said)


def test_doctor_on_a_moved_away_pc_never_nags_about_backups(monkeypatch, tmp_path):
    from nextbox import move
    move.set_marker(tmp_path, off=["service"])
    monkeypatch.setattr(doctor, "_timer_state", lambda: "disabled")
    said = []
    doctor._checks(Settings(data_dir=tmp_path, backup_to=str(tmp_path / "gone")), None,
                   lambda mark, text, fix="": said.append(text + fix))
    assert said[1].startswith(doctor.MOVED_AWAY) and not any("backup" in t.lower() for t in said)


def test_install_allows_the_second_folder_and_docs_name_the_setting():
    install = (PROJECT_DIR / "scripts" / "install.sh").read_text()
    assert "backup_unit_line(s.backup_to, s.data_dir)" in install
    unit = install[install.index('cat > "$UNIT_DIR/nextbox-backup.service"'):]
    unit = unit[:unit.index("\nEOF")]
    assert "ReadWritePaths=%h/.local/share/nextbox\n$BACKUP_RW" in unit and "--to" not in unit  # .env, read by the CLI
    assert "# NEXTBOX_BACKUP_TO=" in (PROJECT_DIR / ".env.example").read_text()
    readme = (PROJECT_DIR / "README.md").read_text()
    assert "--to" in readme and "NEXTBOX_BACKUP_TO" in readme
    for doc in ("SPEC.md", "DATABASE.md"):
        assert "NEXTBOX_BACKUP_TO" in (PROJECT_DIR / doc).read_text(), doc
    deploy = (PROJECT_DIR / "DEPLOY.md").read_text()
    step7 = deploy[deploy.index("## 7."):deploy.index("## 8.")]
    assert "db backup --to" in step7 and "--forget" in step7
