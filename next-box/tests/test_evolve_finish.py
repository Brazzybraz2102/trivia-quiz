"""Evolve, round 1, finished: what the last review found.

1. A PostgreSQL that accepts the connection but never answers: /health is a quick 503, never a pile of waiting threads.
2. The CLI and the nightly backup say one sentence, not a traceback, when PostgreSQL is down; doctor checks it itself.
3. move-out.sh --undo and --forget work with a broken RELEASE file (only making a move file needs the branch).
4. The backup: the Saved lines before the error, NEXTBOX_BACKUP_TO left alone when hosted, no control character in
   the folder name or the unit, no link followed in a shared folder, pg_dump keeps the URL's sslmode.
5. The CalDAV pin: IPv6 forms that carry a private IPv4 address are refused; the docs say what the pin covers.
6. RELEASE is read the same way by the server and the scripts.

Nothing here reaches the network: the "database" that never answers is a socket on 127.0.0.1 nobody reads.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from nextbox import cli, db, dbtools
from nextbox.auth import Accounts
from nextbox.config import PROJECT_DIR, load_settings, release_branch
from nextbox.providers import http as provider_http
from nextbox.providers.base import ProviderError
from nextbox.server import create_app

ON_POSTGRES = bool(os.environ.get("DATABASE_URL"))


# ================================================================ 1. a database that accepts and never answers
@pytest.fixture
def silent_database():
    """A TCP port on this computer that takes connections (the kernel completes them) and never says a word."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    s.listen(64)
    try:
        yield f"postgresql+psycopg://nobody:not-a-password@127.0.0.1:{s.getsockname()[1]}/nextbox"
    finally:
        s.close()


def test_the_postgres_engine_has_time_limits(monkeypatch):
    seen = []
    monkeypatch.setattr(db, "create_engine", lambda url, **kw: seen.append((url, kw)))
    db.postgres_engine("postgresql+psycopg://u:p@db.example.com/x")
    db.postgres_engine("postgresql+psycopg://u:p@db.example.com/x?connect_timeout=20")
    (_, first), (_, second) = seen
    assert first["connect_args"] == {"connect_timeout": db.PG_CONNECT_TIMEOUT} == {"connect_timeout": 5}
    assert first["pool_timeout"] == db.PG_POOL_TIMEOUT == 10 and first["pool_pre_ping"] is True
    assert second["connect_args"] == {}  # the URL's own setting is kept


def test_health_is_a_quick_503_when_the_database_never_answers(ctx, silent_database, monkeypatch):
    monkeypatch.setattr(db, "PG_CONNECT_TIMEOUT", 2)  # libpq's smallest; the real one is 5
    a = Accounts(ctx.settings.data_dir)
    c = TestClient(create_app(ctx, accounts=a))
    assert c.get("/health").json() == {"ok": True}
    good, silent = a.db, db.postgres_engine(silent_database)
    a.db = silent
    try:
        t0 = time.monotonic()
        r = c.get("/health")
        assert r.status_code == 503 and r.json() == {"ok": False}
        assert time.monotonic() - t0 < 8, "/health waited on a database that never answers"
        assert "not-a-password" not in r.text and "nobody" not in r.text

        # Many at once: one asks the database, the rest get its last answer at once, so nothing piles up.
        answers, t0 = [], time.monotonic()

        def ask():
            answers.append(c.get("/health").status_code)
        threads = [threading.Thread(target=ask) for _ in range(20)]
        for t in threads:
            t.start()
        assert c.get("/version").status_code == 200  # the rest of the app still answers meanwhile
        for t in threads:
            t.join(30)
        assert answers == [503] * 20 and time.monotonic() - t0 < 10
    finally:
        a.db = good
        silent.dispose()
    assert c.get("/health").json() == {"ok": True}


# ===================================================================== 2. the CLI when PostgreSQL is down
def test_the_cli_says_one_sentence_when_the_database_is_down(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))
    monkeypatch.setenv("DATABASE_URL", "postgresql://nextbox:wrong-password@127.0.0.1:1/nextbox")  # nothing on port 1
    for args in (["status"], ["db", "backup", "--keep", "14"]):
        assert cli.main(args) == 1
        cap = capsys.readouterr()
        assert cap.err.strip() == cli.database_down(False), args
        assert "Traceback" not in cap.err and "wrong-password" not in cap.err + cap.out
    assert "DATABASE_URL in .env" in cli.database_down(False) and ".env" not in cli.database_down(True)
    # Plain doctor opens the database itself, so it's one of its answers, with no traceback.
    assert cli.main(["doctor"]) == 1
    cap = capsys.readouterr()
    assert "can't open the" in cap.out and "Traceback" not in cap.err and "wrong-password" not in cap.out + cap.err


def test_plain_doctor_never_needs_the_cli_to_open_the_database_first(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))

    def down(*a, **k):
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))
    monkeypatch.setattr(cli, "Accounts", down)
    cli.main(["doctor"])
    assert "Traceback" not in capsys.readouterr().err
    assert cli.main(["status"]) == 1 and "Can't reach the database" in capsys.readouterr().err


# ======================================================================== 3. move-out.sh with a broken RELEASE
def test_move_out_undo_and_forget_work_with_a_broken_release_file(tmp_path):
    from test_move import _move_out_pc
    run, root, home, log, state = _move_out_pc(tmp_path)
    (root / "RELEASE").write_text("--upload-pack=evil\n")
    (home / "marker").touch()
    (home / "marker.off").write_text("service\n")
    r = run("--undo", answer="UNDO\n")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "RELEASE" not in r.stdout
    steps = log.read_text().splitlines()
    assert "nextbox move marker clear" in steps and "systemctl --user enable --now nextbox.service" in steps
    r = run("--forget", answer="\n")
    assert "RELEASE" not in r.stdout and "wasn't moved away from this PC" in r.stdout
    r = run()  # only making a move file needs the branch, and it's still refused there
    assert r.returncode == 1 and "RELEASE" in r.stdout and "nothing was changed" in r.stdout


# ============================================================================================== 4. the backup
def test_the_saved_lines_come_before_the_error_in_a_pipe(tmp_path):
    """The nightly service's journal isn't a terminal: stdout is flushed before the error goes to stderr."""
    Accounts(tmp_path).create("sam", "sam password")
    env = {**os.environ, "NEXTBOX_DATA_DIR": str(tmp_path), "NEXTBOX_ENV_FILE": str(tmp_path / "none.env"),
           "NEXTBOX_BACKUP_TO": str(tmp_path / "inside"), "NEXTBOX_DRY_RUN": "1"}
    env.pop("NEXTBOX_HOSTED", None)
    code = "import sys; from nextbox import cli; sys.exit(cli.main(['db', 'backup', '--keep', '2']))"
    r = subprocess.run([sys.executable, "-c", code], cwd=PROJECT_DIR, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, timeout=120)
    assert r.returncode == 1, r.stdout
    lines = r.stdout.splitlines()
    err = next(i for i, line in enumerate(lines) if line.startswith("error: no second copy"))
    assert lines[0].startswith("Saved ") and err > 1 and "inside Next Box's data folder" in lines[err]


def test_hosted_backup_leaves_the_env_folder_alone(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))
    monkeypatch.setenv("NEXTBOX_HOSTED", "1")
    monkeypatch.setenv("NEXTBOX_BACKUP_TO", "/media/x")
    Accounts(tmp_path).create("sam", "sam password")
    assert cli.main(["db", "backup"]) == 0
    cap = capsys.readouterr()
    assert cap.err == "" and ".env" not in cap.out and cap.out.rstrip().endswith(dbtools.HOSTED_NOTE)


@pytest.mark.parametrize("bad", ["\r", "\x0b", "\x1b", "\t", "\x7f", "\x0c"])
def test_no_control_character_reaches_the_unit_or_the_folder(tmp_path, monkeypatch, bad):
    env = tmp_path / ".env"
    escaped = {"\r": "\\r", "\t": "\\t"}.get(bad, bad)
    env.write_text(f'NEXTBOX_BACKUP_TO="/tmp/a{escaped}ExecStartPost=/bin/true"\n')
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(env))
    monkeypatch.delenv("NEXTBOX_BACKUP_TO", raising=False)
    raw = load_settings().backup_to
    assert bad in raw  # python-dotenv gave the real character
    assert dbtools.backup_unit_line(raw) == "" and dbtools.backup_unit_line(raw, tmp_path / "data") == ""
    with pytest.raises(ValueError) as exc:
        dbtools.check_backup_to(tmp_path / "data", raw)
    assert str(exc.value) == dbtools.BACKUP_TO_CONTROL and bad not in str(exc.value)
    assert dbtools.backup_unit_line(str(tmp_path / "fine")).startswith('ReadWritePaths="-')


def test_a_link_planted_in_the_second_folder_is_never_followed(tmp_path, tmp_path_factory, monkeypatch):
    Accounts(tmp_path).create("sam", "sam password")
    shared = tmp_path_factory.mktemp("shared folder")
    victim = tmp_path_factory.mktemp("someone else") / "important.txt"
    victim.write_text("keep me")
    # The write test's name: a link there is removed, never written through.
    probe = shared / f".nextbox-write-test-{os.getpid()}"
    probe.symlink_to(victim)
    assert dbtools.check_backup_to(tmp_path, shared) == shared.resolve()
    assert victim.read_text() == "keep me" and not os.path.lexists(probe)
    # The half-made copy's name: same.
    first = dbtools.backup(tmp_path)
    part = shared / f".{first.path.name}.partial"
    part.symlink_to(victim)
    copy, size = dbtools.copy_checked(first.path, shared)
    assert victim.read_text() == "keep me" and not copy.is_symlink() and copy.read_bytes() == first.path.read_bytes()
    assert not os.path.lexists(part)
    # A dangling link at a backup's own name in backups/ is never written through either.
    target = tmp_path_factory.mktemp("elsewhere") / "landed.db"
    stamp_name = dbtools._free_name(tmp_path / "backups", "nextbox-20990101-000000", ".db")
    stamp_name.symlink_to(target)
    assert dbtools._free_name(tmp_path / "backups", "nextbox-20990101-000000", ".db").name == \
        "nextbox-20990101-000000-2.db"
    with pytest.raises(RuntimeError):
        dbtools._new_private_file(stamp_name)
    assert not target.exists()


def test_pg_dump_keeps_the_urls_settings_and_never_reads_the_name_as_an_option(tmp_path, monkeypatch):
    url = "postgresql://nb:s%27ecret@db.example.com:6543/-x?sslmode=require&sslrootcert=/certs/my%20ca.pem"
    args, extra = dbtools.pg_dump_args(url)
    assert args[:2] == ["pg_dump", "--no-owner"] and len(args) == 3 and args[2].startswith("--dbname=")
    assert args[2] == ("--dbname=host='db.example.com' port='6543' user='nb' dbname='-x' sslmode='require' "
                       "sslrootcert='/certs/my ca.pem'")
    assert extra == {"PGPASSWORD": "s'ecret"} and "secret" not in " ".join(args)
    assert dbtools.pg_dump_args("postgresql://nb@/nextbox?host=/run/postgresql")[0][2] == \
        "--dbname=port='5432' user='nb' dbname='nextbox' host='/run/postgresql'"
    assert "'it\\'s'" in dbtools.pg_dump_args("postgresql://nb@h/it's")[0][2]
    # What pg_dump is really handed (a stand-in that writes down its arguments and the password it got).
    fake = tmp_path / "bin"
    fake.mkdir()
    seen = tmp_path / "seen"
    (fake / "pg_dump").write_text(f'#!/usr/bin/env bash\nprintf "%s\\n" "$@" "PW=$PGPASSWORD" > "{seen}"\n'
                                  'echo "pg_dump: error: no" >&2; exit 1\n')
    (fake / "pg_dump").chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ['PATH']}")
    with pytest.raises(RuntimeError, match="pg_dump failed"):
        dbtools._backup_postgres(url, tmp_path / "out.sql")
    assert seen.read_text().splitlines() == [*args[1:], "PW=s'ecret"]
    assert not (tmp_path / "out.sql").exists()


# ==================================================================================== 5. the CalDAV pin
@pytest.fixture
def outside(monkeypatch):
    monkeypatch.delenv("NEXTBOX_ALLOW_PRIVATE_URLS", raising=False)
    monkeypatch.delenv("NEXTBOX_HOSTED", raising=False)


@pytest.mark.parametrize("url", ["https://[::127.0.0.1]:8443/", "https://[64:ff9b::a00:1]/",
                                 "https://[::ffff:10.0.0.1]/", "https://[2001:0:a00:1::1]/"])
def test_ipv6_that_carries_a_private_ipv4_is_refused(outside, url):
    with pytest.raises(ProviderError, match="private network"):
        provider_http.resolve_public(url)


def test_ipv6_that_carries_a_public_ipv4_still_works(outside):
    assert provider_http.resolve_public("https://[64:ff9b::5db8:d822]/") == \
        ("https://[64:ff9b::5db8:d822]/", "64:ff9b::5db8:d822")  # NAT64 for 93.184.216.34
    assert provider_http.is_public_ip("2606:2800:220:1:248:1893:25c8:1946")


def test_revocation_lookups_are_not_pinned_and_the_docs_say_so(outside):
    import niquests
    from niquests.packages.urllib3.contrib.resolver.in_memory import InMemoryResolver
    session = niquests.Session()
    provider_http.guard_session(session)
    assert isinstance(session.get_adapter("https://")._resolver, InMemoryResolver)
    assert not isinstance(session.resolver, InMemoryResolver)  # OCSP/CRL use this one: the computer's own DNS
    spec = (PROJECT_DIR / "SPEC.md").read_text()
    doc = provider_http._pin_session.__doc__
    for text in (spec, doc):
        assert "normal DNS" in text and "not pinned" in text
    assert "are skipped" not in spec.split("**Todoist behavior:**")[0]


# ========================================================================================= 6. RELEASE
@pytest.mark.parametrize("bad", ["main\r--x", "main\x0b-x", "main\x0c-x", "main\x1c"])
def test_release_is_read_like_the_scripts_read_it(tmp_path, bad):
    f = tmp_path / "RELEASE"
    f.write_bytes(bad.encode() + b"\n")
    with pytest.raises(ValueError, match="one branch name"):
        release_branch(f)
    r = subprocess.run(["bash", "-c", 'B="$(head -n1 "$1" | sed -e "s/^[[:space:]]*//" -e "s/[[:space:]]*$//")"; '
                        '[[ -n "$B" && "$B" =~ ^[A-Za-z0-9._/-]+$ ]]', "_", str(f)], timeout=30)
    assert r.returncode != 0  # the scripts refuse it too


def test_release_with_windows_line_endings_still_works(tmp_path):
    f = tmp_path / "RELEASE"
    f.write_bytes(b"release\r\n")
    assert release_branch(f) == "release"
    f.write_bytes(b"\t feature/x \r\nmore\n")
    assert release_branch(f) == "feature/x"
