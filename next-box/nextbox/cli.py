"""`nextbox` command line. Run `nextbox --help`."""
from __future__ import annotations

import argparse
import dataclasses
import functools
import getpass
import json
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

from sqlalchemy.exc import OperationalError

from . import coach as coaching
from . import jobs, printer, scan
from .auth import Accounts, AuthError, default_prefs
from .config import PROJECT_DIR, app_version, load_settings
from .connections import Connections
from .marks import PRESETS
from .jobs import Context
from .mylist import LocalTasks, Tags, parse_dump
from .printers import Printers
from .providers import READY
from .store import Store
from .vault import Vault

def database_down(hosted: bool) -> str:
    """One plain sentence for a PostgreSQL that is down or unreachable, instead of a traceback (never the URL)."""
    if hosted:
        return ("Can't reach the database (DATABASE_URL in the host's environment settings). Is it running? "
                "Check with: nextbox doctor")
    return ("Can't reach the database (DATABASE_URL in .env). Is PostgreSQL running? "
            "Check with: ~/.local/share/nextbox/app/.venv/bin/nextbox doctor")


def _notify(title: str, body: str) -> None:
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", "Next Box", title, body], check=False)


def _show(result: dict, store: Store | None = None) -> None:
    status = result.get("status", "")
    if status == "skipped":
        print(f"skipped: {result['reason']}")
        return
    print(f"{status}: {result.get('kind')} #{result.get('id')} ({len(result.get('manifest', []))} rows)")
    if result.get("note"):
        print(result["note"])
    if store is not None and result.get("id"):
        print(f"png: {store.png_path(result['id'])}")


def _user(accounts: Accounts, action: str, username: str | None, role: str | None = None,
          data_dir=None) -> int:
    """The desktop is the recovery path: it works even if every web admin is locked out."""
    if action == "list":
        users = accounts.all_users()
        protected, owner = accounts.protected(), accounts.owner()
        for u in users:
            flags = " ".join(f for f, on in (("disabled", u["disabled"]), ("beta", u["beta"]),
                                             ("debug", u["debug"]), ("protected", u["username"] == protected),
                                             ("prints-for-home-assistant", u["username"] == owner)) if on)
            print(f"{u['username']:<20} {u['role']:<11} {flags}")
        if not users:
            print("(no accounts)")
        return 0
    if action == "unprotect":
        accounts.set_protected(None)
        print("no account is protected now")
        return 0
    if not username:
        print("username required", file=sys.stderr)
        return 2
    try:
        if action == "protect":
            accounts.set_protected(username)
            print(f"{username} is the protected admin: it always stays a superadmin and can't be removed "
                  "from the web app. Undo only here: nextbox user unprotect")
            return 0
        if action == "owner":
            accounts.set_print_owner(username)
            print(f"Home Assistant and `nextbox today` now print {username}'s tasks")
            return 0
        if action == "remove":
            from .events import Events
            from .feedback import Feedback
            from .upkeep import purge_user
            root = data_dir if data_dir is not None else load_settings().data_dir
            # Everything they had goes too, so a new account with the same name starts empty.
            purge_user(accounts, Store(root), Events(root), Feedback(root), username)
            print(f"removed {username} and everything Next Box kept for them; their sessions are signed out")
            return 0
        if action in {"role", "enable", "disable"}:
            if action == "role":
                if not role:
                    print("usage: nextbox user role <name> user|admin|superadmin", file=sys.stderr)
                    return 2
                accounts.update(username, role=role)
            else:
                accounts.update(username, disabled=action == "disable")
            u = accounts.get(username)
            print(f"{u['username']}: role={u['role']} disabled={u['disabled']}")
            return 0
        pw = getpass.getpass(f"password for {username}: ")
        if pw != getpass.getpass("again: "):
            print("passwords don't match", file=sys.stderr)
            return 1
        if action == "add":
            if role:
                accounts.create(username, pw, role=role)
            else:
                accounts.set_password(username, pw, create=True)  # first account -> superadmin
            print(f"created {username} ({accounts.get(username)['role']})")
        else:
            accounts.set_password(username, pw)
            print(f"updated {username}; their other devices are signed out")
        return 0
    except AuthError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _connect(conns: Connections, username: str, provider: str) -> int:
    if not conns.accounts.get(username):
        print(f"no user {username}", file=sys.stderr)
        return 1
    fields = {}
    for f in READY[provider]["fields"]:
        if f.get("help"):
            print(f"  {f['label']}: {f['help']}")
        prompt = f"{f['label']}{' (optional)' if f.get('optional') else ''}: "
        fields[f["name"]] = getpass.getpass(prompt) if f.get("secret") else input(prompt)
    try:
        status = conns.connect(username, provider, fields)
    except Exception as exc:
        print(f"couldn't connect: {exc}", file=sys.stderr)
        return 1
    print(f"{username}: connected to {status['name']} as {status.get('account')}")
    return 0


def _copy_to(data_dir, args) -> int:
    """`nextbox db copy-to [--check] URL|-`: everything into an empty database, PostgreSQL at home
    (scripts/setup-postgres.sh) or at a hosting company (scripts/cloud-migrate.sh, DEPLOY.md). The address holds its
    password, so it's read from stdin with "-" and never printed, not even inside an error."""
    from . import db, dbtools
    raw = sys.stdin.read() if args.url == "-" else args.url  # "-": read it from stdin
    try:
        target = dbtools.cloud_url(raw)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    source = args.source or db.url_for(data_dir)  # the database Next Box uses here: DATABASE_URL, else its file
    if args.check:
        report = dbtools.check_target(target)
        for line in dbtools.describe_check(report):
            print(line)
        return 0 if report["reachable"] and report["empty"] else 1
    try:
        counts = dbtools.copy_database(source, target)
    except RuntimeError as exc:  # not empty, or the copy didn't check out: plain words, already safe
        print(f"error: {dbtools.mask_secret(exc, target)}", file=sys.stderr)
        return 1
    except Exception as exc:
        print("error: couldn't copy into that database. It said: " + dbtools.mask_secret(exc, target),
              file=sys.stderr)
        print("Nothing was copied (a copy is all or nothing). Run it again; if it says the same, send Claude "
              "these lines: they never hold the address.", file=sys.stderr)
        return 1
    print("Copied, table by table:")
    for name, n in counts.items():
        if n:
            print(f"  {name:<20} {n:>7}")
    if empty := [name for name, n in counts.items() if not n]:
        print("  (nothing in: " + ", ".join(empty) + ")")
    print(f"  {'total':<20} {sum(counts.values()):>7}")
    print("Checked: the new database has the same rows as this one, table by table.")
    if dbtools.is_postgres(target) and "sslmode" not in target:  # a PostgreSQL on this computer
        print("Now set DATABASE_URL in .env to the new database and restart Next Box.")
    return 0


def service_active() -> bool | None:
    """Is the Next Box service running on this computer (systemctl --user is-active nextbox)? True: yes. False: it
    said inactive (3) or that there's no such service (4). None: no answer (no systemctl in a container or at a
    host, no user bus over sudo or ssh, an error, a timeout), so don't take it as "not running"."""
    if not shutil.which("systemctl"):
        return None
    try:
        r = subprocess.run(["systemctl", "--user", "is-active", "--quiet", "nextbox"], capture_output=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return True if r.returncode == 0 else False if r.returncode in (3, 4) else None


def web_app_answers(port: int) -> bool:
    """A Next Box answers on this computer's port (`nextbox serve` started by hand, a container): doctor's check."""
    from .doctor import _page_answers
    return _page_answers(port)


def _amount(tables: int, rows: int) -> str:
    return f"{tables} {'table' if tables == 1 else 'tables'}, {rows:,} {'row' if rows == 1 else 'rows'}"


def _restore(data_dir, args, port: int = 8787) -> int:
    """`nextbox db restore BACKUP_FILE [--yes]`: put a backup back in place of the database (SPEC §16). Plain words,
    never the database's address or password. Checks first, asks before, a safety copy, counts after."""
    from . import db, dbtools
    path = Path(args.file).expanduser()
    running = service_active()
    if running:
        print("Next Box is running, so nothing was restored (it would keep writing to the database meanwhile).\n"
              "Stop it first with: systemctl --user stop nextbox\nthen run this again, and afterwards start it with: "
              "systemctl --user start nextbox", file=sys.stderr)
        return 1
    if web_app_answers(port):
        print(f"A Next Box answers on this computer (port {port}), so nothing was restored (it would keep writing to "
              "the database meanwhile).\nStop it first (systemctl --user stop nextbox, or Ctrl+C where `nextbox "
              "serve` runs), then run this again.", file=sys.stderr)
        return 1
    if running is None:
        print("Note: couldn't ask systemd whether Next Box is running, and nothing answers on port "
              f"{port}. Make sure no Next Box uses this database now (`nextbox serve`, a container, a hosted copy "
              "sharing it): what it writes during the restore would be lost.", file=sys.stderr)
    try:
        source = dbtools.check_restore(path)
    except ValueError as exc:
        print(f"error: {exc}. Nothing was changed.", file=sys.stderr)
        return 1
    url = db.url_for(data_dir)
    postgres = dbtools.is_postgres(url)
    if source.kind != ("postgresql" if postgres else "sqlite"):
        here = "PostgreSQL (DATABASE_URL in .env)" if postgres else "a SQLite file (no DATABASE_URL in .env)"
        print(f"error: that's a {'SQLite' if source.kind == 'sqlite' else 'PostgreSQL'} backup, but Next Box here "
              f"uses {here}. Restore a backup of the same kind. Nothing was changed.", file=sys.stderr)
        return 1
    if postgres and not shutil.which("psql"):
        print(f"error: {dbtools.NO_PSQL}. Nothing was changed.", file=sys.stderr)
        return 1
    try:
        now = dbtools.database_counts(data_dir)
    except Exception as exc:
        print("error: " + (database_down(False) if postgres else f"can't read the database ({type(exc).__name__})")
              + " Nothing was changed.", file=sys.stderr)
        return 1
    kind = "PostgreSQL" if postgres else "SQLite"
    print(f"Current database ({kind}): " + ("none yet" if now is None else _amount(len(now), sum(now.values()))))
    print(f"Backup {source.path}: {_amount(source.tables, source.total)} (checked)")
    if missing := source.missing():
        print(f"  It's from an older Next Box: it has no {', '.join(missing)}. Next Box makes "
              f"{'that table' if len(missing) == 1 else 'those tables'}, empty, when it starts.")
    print("Restoring replaces everything in the current database with what's in the backup.")
    if now is not None:
        print("A safety copy of the current database is made first, so this can be undone.")
    if not args.yes:
        try:
            answer = input("Type RESTORE to go ahead: ")
        except (EOFError, KeyboardInterrupt):
            print()
            answer = ""
        if answer.strip() != "RESTORE":
            print("Nothing was changed.")
            return 1
    try:
        done = dbtools.restore(data_dir, source)
    except RuntimeError as exc:
        print(f"error: {dbtools.mask_secret(exc, url)}", file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt) as exc:
        why = "stopped (Ctrl+C) after the backup was put in place" if isinstance(exc, KeyboardInterrupt) else \
            dbtools.mask_secret(exc, url)
        print("error: the restore stopped: " + why, file=sys.stderr)
        print(f"Check the database with: nextbox doctor. A safety copy, if one was made, is the newest "
              f"{dbtools.SAFETY_NAME}-* in {Path(data_dir) / 'backups'}", file=sys.stderr)
        return 1
    if done.safety is not None:
        size = _amount(done.safety.tables, done.safety.rows)
        print(f"Safety copy of the database as it was: {done.safety.path} ({size})")
        print(f"  To undo this restore: nextbox db restore {done.safety.path}")
    differs = done.differences()
    if differs:
        print("Restored, but it doesn't match the backup: " + "; ".join(differs) + ".", file=sys.stderr)
        if done.safety is not None:
            print(f"Put the database back as it was with: nextbox db restore {done.safety.path}", file=sys.stderr)
        return 1
    print(f"Restored {source.path}: {_amount(len(done.rows), sum(done.rows.values()))}, the same as the backup.")
    if done.owners:
        print("Note: these tables belong to another database user than the one in DATABASE_URL, so Next Box may "
              "not be able to change them: " + ", ".join(done.owners), file=sys.stderr)
        return 1
    print("Start Next Box again with: systemctl --user start nextbox")
    return 0


def _db(data_dir, args, settings=None) -> int:
    from . import dbtools
    practice = getattr(args, "practice", False)
    try:
        if args.db_cmd == "copy-to":
            return _copy_to(data_dir, args)
        if args.db_cmd == "where":
            loc = dbtools.describe_location(data_dir)
            practice_loc = dbtools.describe_location(dbtools.practice_url(data_dir))
            print(f"Real database:     {loc}")
            print(f"Practice database: {practice_loc}  (build it: nextbox db demo)")
            if loc.endswith(".db"):
                print("\nOpen it with:  sqlite3 -readonly '" + loc + "'   or the free app DB Browser for SQLite")
            else:
                print("\nThis is PostgreSQL. Open it with:  psql -h 127.0.0.1 -U nextbox nextbox")
                print("  (password: the one in DATABASE_URL in .env), or the free apps pgAdmin or DBeaver.")
            return 0
        if practice and not dbtools.practice_exists(data_dir):
            print("No practice database yet. Build it with: nextbox db demo", file=sys.stderr)
            return 1
        if args.db_cmd == "tables":
            for name, count, note in dbtools.tables(data_dir, practice):
                print(f"{name:<20} {count:>6} rows   {note}")
        elif args.db_cmd == "diagram":
            print(dbtools.DIAGRAM)
        elif args.db_cmd == "schema":
            print(dbtools.schema(data_dir, args.table, practice))
        elif args.db_cmd == "sql":
            cols, rows, note = dbtools.run_sql(data_dir, args.query, practice=practice, write=args.write)
            if cols:
                print(dbtools.format_table(cols, rows))
            print(f"\n({note})")
        elif args.db_cmd == "demo":
            counts = dbtools.build_practice(data_dir)
            print("Practice database ready:", dbtools.describe_location(dbtools.practice_url(data_dir)))
            print("  " + ", ".join(f"{k} {v}" for k, v in counts.items() if v))
            print('Try:  nextbox db sql --practice "SELECT username, role, household_id FROM users"')
        elif args.db_cmd == "backup":
            # --to wins; otherwise NEXTBOX_BACKUP_TO in .env (how the nightly backup gets one, SPEC §16)
            # Hosted, NEXTBOX_BACKUP_TO means nothing (no .env, no USB stick there: HOSTED_NOTE says where backups
            # are), so it's left alone; a typed --to still works.
            from_env = args.to is None
            hosted = bool(settings and settings.hosted)
            to = settings.backup_to if from_env and settings and not hosted else args.to
            report = dbtools.backup(data_dir, keep=args.keep, to=to or None, to_later=from_env, hosted=hosted)
            for line in report.words():
                print(line)
            if report.copy_error:
                sys.stdout.flush()  # the Saved lines first, also in the nightly service's journal (not a terminal)
                where = " (the second folder, NEXTBOX_BACKUP_TO in .env)" if from_env else ""
                print(f"error: no second copy{where}: {report.copy_error}", file=sys.stderr)
                return 1
        return 0
    except PermissionError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # show SQL mistakes plainly; that's how you learn
        msg = str(getattr(exc, "orig", exc))
        if "readonly" in msg or "read-only" in msg:
            msg = ("that query changes data, and this is read-only. To practice changes use the practice "
                   "database: nextbox db sql --practice --write \"...\"")
        print(f"error: {msg}", file=sys.stderr)
        return 1


def _move(settings, args) -> int:
    """`nextbox move ...`: never opens this PC's database before it's needed, never prints a .env value."""
    from . import move
    try:
        if args.move_cmd == "pack":
            packed = move.pack(settings, args.out, while_running=args.while_running)
            if args.path_file:  # scripts/move-out.sh reads where it went
                Path(args.path_file).write_text(f"{packed.path}\n")
            extra = {move.KEY: "secret.key", move.ENV: "your settings (.env)"}
            print(f"Saved the move file: {packed.path} ({move.size_text(packed.size)})")
            print(f"  In it: {move.what_moved(packed.manifest['counts'])}"
                  + "".join(f", {extra[f]}" for f in extra if f in packed.manifest["files"]) + ".")
            print("  It's locked with your passphrase. Don't keep the passphrase next to the file.")
            return 0
        if args.move_cmd == "info":
            about = move.info(args.file)  # every text in it was checked, so a made-up file can't hide codes here
            print(f"Next Box move file: {args.file} ({move.size_text(about['size'])})")
            print(f"  Made by Next Box {about['app_version']} on {about['made_on']}, "
                  f"on the PC called {about['from_host']}" + (f" (time zone {about['tz']})." if about["tz"] else "."))
            if about["newer"]:
                print(f"  This copy is Next Box {app_version()}, which is older. {move.UPDATE_FIRST}")
                return move.NewerFile.code
            print(f"  This copy (Next Box {app_version()}) can open it.")
            return 0
        if args.move_cmd == "unpack":
            if args.port is not None and not 1 <= args.port <= 65535:
                print("--port takes a number from 1 to 65535, e.g. --port 8788", file=sys.stderr)
                return 2
            result = move.unpack(settings, args.file, replace=args.replace, replace_newer=args.replace_newer,
                                 port=args.port)
            print()
            for line in move.summary(result, with_next_steps=not args.no_next_steps):
                print(line)
            return 0
        if args.move_cmd == "address":  # scripts: this PC's address on the home network, and Next Box's port
            print(f"{move.lan_ip()} {settings.port}")
            return 0
        if args.move_cmd == "status":  # where the move stands on this PC: one plain report, safe to paste
            from . import movecheck as mc
            query = None
            if os.environ.get("DATABASE_URL"):  # PostgreSQL here: read with an engine of its own (no tables made)
                def query(sql: str) -> list:
                    from sqlalchemy import create_engine, text

                    from . import db
                    engine = create_engine(db._engine_url(settings.data_dir))
                    try:
                        with engine.connect() as conn:
                            return conn.execute(text(sql)).fetchall()
                    finally:
                        engine.dispose()
            for line in mc.status_report(PROJECT_DIR, query=query):
                print(line)
            return 0
        if args.move_cmd == "next-steps":
            ha, public = move.facts_here(settings)
            here = os.environ.get("NEXTBOX_PUBLIC_URL", "").strip() if args.tunnel_here else None
            for line in move.next_steps(settings.port, ha, public, tunnel_here=here):
                print(line)
            return 0
        # marker (scripts/move-out.sh and install.sh)
        if args.marker_cmd == "set":
            move.set_marker(settings.data_dir, file=args.file, off=args.off)
            return 0
        if args.marker_cmd == "clear":
            move.clear_marker(settings.data_dir)
            return 0
        marker = move.read_marker(settings.data_dir)
        if marker is None:
            return 1
        if args.date:
            print(marker["moved_at"][:10])
        elif args.name:
            print(marker["file"])
        elif args.turned_off:
            print(" ".join(marker["turned_off"]))
        else:
            print(json.dumps(marker))
        return 0
    except move.MoveError as exc:
        print(exc, file=sys.stderr)
        return exc.code  # scripts/move-in.sh says what to do for each kind (movecheck's exit codes)
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    except OSError as exc:  # a full disk, a folder that can't be written: say which, plainly
        where = f" ({exc.filename})" if getattr(exc, "filename", None) else ""
        print(f"Couldn't finish: {exc.strerror or type(exc).__name__}{where}", file=sys.stderr)
        return 1
    except Exception as exc:  # its kind only: a database error's words could quote stored data
        if type(exc).__module__.split(".")[0] in ("sqlalchemy", "psycopg", "sqlite3"):
            print(move.UNREADABLE, file=sys.stderr)
        else:
            print(f"Couldn't finish ({type(exc).__name__}).", file=sys.stderr)
        return 1


SNAP_TRY_HOSTED = ("nextbox snap try is for a Next Box at home: on a hosted one, try Snap in the web app "
                   "instead.")


def snap_problem(settings) -> str | None:
    """Why this computer can't read a photo with the AI Snap uses (NEXTBOX_AI), in one sentence, or None."""
    from . import local_ai
    if local_ai.chosen(settings) != local_ai.CLOUD:
        return local_ai.setup_problem(settings)
    return None if settings.anthropic_api_key else coaching.NO_KEY_OWNER


MARK_WORDS = {"done": "done", "tomorrow": "move to tomorrow", "drop": "drop", "note": "note", "none": "no mark"}
WITH_CLOUD_NO_KEY = ("--with-cloud reads the photo with Anthropic's AI too, which needs ANTHROPIC_API_KEY in .env: "
                     "add it, or leave out --with-cloud.")
WITH_CLOUD_SENDS = "--with-cloud: this photo is also sent to Anthropic's AI in the cloud ({model}), as a baseline."
NOTHING_CHANGED = "Nothing was changed: no task, journal page or read-back was saved."


def _failed_words(exc: Exception) -> str:
    """Why reading the photo failed, in one sentence: a ReadBackFailed's own words (never the reply), else the
    error's kind only (the cloud's words could quote the reply)."""
    if isinstance(exc, scan.ReadBackFailed):
        why = str(exc)
        return why if why.endswith((".", "?")) else f"Reading the photo didn't work ({why})."
    return f"Reading the photo didn't work ({type(exc).__name__})."


def _row_lines(read: scan.ReadBack, tasks: list[str] | None, marks: list[dict], which_marks: str,
               indent: str = "") -> list[str]:
    """One line per row: "Row N: <task words, when the way of reading has them> — <mark>, NN% sure"."""
    if not read.rows:
        return [f"{indent}Rows: none read"]
    out = []
    for i, r in enumerate(read.rows):
        own = marks[r.which - 1] if 0 < r.which <= len(marks) else None
        mark = MARK_WORDS.get(r.mark, r.mark) + (f" (your mark {own.get('symbol') or 'a line through'})" if own
                                                 and which_marks != "simple" else "")
        odd = f", looks {r.note}" if r.note else ""
        words = (tasks[i] if tasks and i < len(tasks) else "") or ""
        task = f"{words or '(no words read)'} — " if tasks is not None else ""
        out.append(f"{indent}Row {r.row}: {task}{mark}, {round(r.confidence * 100)}% sure{odd}")
    return out


def _raw_lines(raw: list[str] | None, indent: str = "") -> list[str]:
    """--raw: each reply the local AI gave, as it came (the owner's own screen only: never logged or kept)."""
    if raw is None:
        return []
    if not raw:
        return [f"{indent}Raw reply: none came back"]
    out = []
    for n, text in enumerate(raw, start=1):
        out.append(f"{indent}Raw reply{f' {n} of {len(raw)}' if len(raw) > 1 else ''}:")
        out += [f"{indent}  | {line}" for line in text.splitlines()] or [f"{indent}  | "]
    return out


def snap_try(settings, photo: Path, which_marks: str, prefs: dict, vision: scan.VisionFn | None = None, *,
             compare: bool = False, with_cloud: bool = False, show_raw: bool = False) -> int:
    """`nextbox snap try PHOTO`: read one photo with the AI Snap uses and print, in plain words, what it read. For
    the owner's own terminal: it changes nothing (no task, journal page, read-back or event) and nothing it read is
    written anywhere but this screen. Every problem is one sentence and exit 1, never a traceback.

    With the local AI it reads the way NEXTBOX_LOCAL_READ says and, for "list", "rows" and "two-step", shows each
    row's task words too. --compare reads it every way the local AI can (local_ai.STRATEGIES), one after the other;
    --with-cloud adds Anthropic's read-back as a baseline (only with a key, and it says so first). --raw prints each
    local reply as it came, after what was read (or after why it couldn't be used), so the owner can paste it."""
    import time

    from . import local_ai
    from .marks import effective
    if settings.hosted:
        print(SNAP_TRY_HOSTED, file=sys.stderr)
        return 1
    if with_cloud and not compare:
        print("--with-cloud goes with --compare: nextbox snap try PHOTO --compare --with-cloud", file=sys.stderr)
        return 1
    if compare:
        local_settings = dataclasses.replace(settings, ai=local_ai.LOCAL)  # whatever NEXTBOX_AI says
        problem = local_ai.setup_problem(local_settings, strategy_too=False)
        if not problem and with_cloud and not settings.anthropic_api_key:
            problem = WITH_CLOUD_NO_KEY
    else:
        local_settings = settings
        problem = None if vision else snap_problem(settings)
    if problem:
        print(problem, file=sys.stderr)
        return 1
    try:
        raw = photo.read_bytes()
    except OSError:
        print(f"Can't open that photo: {photo}", file=sys.stderr)
        return 1
    try:
        data, media = scan.prepare_photo(raw)
    except scan.PhotoError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    marks = effective(prefs) if which_marks == "mine" else effective({"mark_style": which_marks})
    if compare:
        return _snap_compare(settings, local_settings, data, media, marks, which_marks, with_cloud, show_raw)
    way = local_ai.read_strategy(settings) if vision is None and local_ai.uses_local(settings) else None
    raw: list[str] | None = [] if show_raw and way else None
    start = time.monotonic()
    tasks = None
    try:
        if way:
            read, tasks = local_ai.read(settings, marks, data, [], raw=raw)
        else:
            read = (vision or scan.vision_for(settings, marks))(data, media, [])
    except Exception as exc:
        print(_failed_words(exc), file=sys.stderr)
        for line in _raw_lines(raw):
            print(line)
        return 1
    took = time.monotonic() - start
    print(f"Read by {local_ai.describe(settings)} in {took:.1f} seconds.")
    if way:
        print(f"Way of reading: {way} (NEXTBOX_LOCAL_READ; compare them all with --compare)")
    print(f"Ticket code: {read.label_code or 'none read'}")
    for line in _row_lines(read, tasks, marks, which_marks):
        print(line)
    if read.notes.strip():
        print("Notes:")
        for line in read.notes.splitlines():
            print(f"  {line}")
    else:
        print("Notes: none")
    print(f"Win: {read.win.strip() or 'none'}")
    for line in _raw_lines(raw):
        print(line)
    print(NOTHING_CHANGED)
    return 0


def _snap_compare(settings, local_settings, data: bytes, media: str, marks: list[dict], which_marks: str,
                  with_cloud: bool, show_raw: bool = False) -> int:
    """`snap try --compare`: the photo read every way the local AI can, then (--with-cloud) by Anthropic's AI.
    Each: its name, seconds, the code and its rows; a way that fails says why in one sentence and the next goes
    on. Notes and the win aren't shown here (`snap try` alone shows them). --raw: each local way's replies too."""
    import time

    from . import local_ai
    if with_cloud:  # first, before anything is read
        print(WITH_CLOUD_SENDS.format(model=settings.vision_model))
    print(f"Reading the photo {len(local_ai.STRATEGIES)} ways with {local_ai.describe(local_settings)}: "
          f"{', '.join(local_ai.STRATEGIES)}. NEXTBOX_LOCAL_READ is {local_ai.read_strategy(settings)}.")
    ways: list[tuple[str, object, list[str] | None]] = []
    for way in local_ai.STRATEGIES:
        raw: list[str] | None = [] if show_raw else None
        ways.append((way, functools.partial(local_ai.read, local_settings, marks, data, [], strategy=way, raw=raw),
                     raw))
    if with_cloud:
        cloud = scan.claude_vision(dataclasses.replace(settings, ai=local_ai.CLOUD), marks)
        ways.append((f"cloud ({settings.vision_model})",
                     lambda: local_ai.Reading(cloud(data, media, []), None), None))
    worked = 0
    for name, go, raw in ways:
        print()
        start = time.monotonic()
        try:
            read, tasks = go()
        except Exception as exc:
            print(f"{name}: {_failed_words(exc)}")
            for line in _raw_lines(raw, indent="  "):
                print(line)
            continue
        worked += 1
        print(f"{name}: {time.monotonic() - start:.1f} seconds")
        print(f"  Ticket code: {read.label_code or 'none read'}")
        for line in _row_lines(read, tasks, marks, which_marks, indent="  "):
            print(line)
        for line in _raw_lines(raw, indent="  "):
            print(line)
    print()
    print(NOTHING_CHANGED)
    return 0 if worked else 1


# Still allowed once Next Box has moved to another PC: none of them serves, prints or changes anything.
WHEN_MOVED_AWAY = {"move", "doctor", "db", "status", "printed"}


def _system_printers(caps_queue: str | None, as_json: bool = False) -> int:
    """`nextbox printers system [--caps QUEUE]`: the CUPS queues on this computer with their sizes, and printers
    CUPS can see with no queue yet (with the one command that adds one, for the person to run). Read only."""
    from . import sysprint
    try:
        if caps_queue:
            caps = sysprint.capabilities(caps_queue)
            if as_json:
                print(json.dumps(caps.public(), indent=2))
                return 0
            print(f"{caps.queue}")
            print(f"  color: {'yes' if caps.color else 'no (black/gray only)'}"
                  + (f"  ({', '.join(caps.color_models)})" if caps.color_models else ""))
            if caps.resolutions:
                print(f"  resolution: {', '.join(f'{r} dpi' for r in caps.resolutions)}"
                      + (f" (default {caps.default_resolution} dpi)" if caps.default_resolution else ""))
            print(f"  any size (custom / roll lengths): {'yes' if caps.custom else 'no'}")
            print("  media:")
            for m in caps.media:
                print(f"    {'*' if m.default else ' '} {m.name:<28} {m.label}")
            for name in caps.other_media:
                print(f"      {name:<28} (size not given)")
            if caps.media_types:
                print(f"  media types: {', '.join(caps.media_types)}")
            return 0
        queues = sysprint.list_queues()
        found = sysprint.addable(queues)
    except sysprint.SysPrintError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if as_json:
        print(json.dumps({"queues": [q.public() for q in queues], "can_be_added": [a.public() for a in found]},
                         indent=2))
        return 0
    if not queues:
        print("No printers are set up on this computer yet.")
    for q in queues:
        state = "taking jobs" if q.accepting and q.enabled else "NOT taking jobs"
        print(f"{q.name}{' (default)' if q.default else ''}: {q.kind}, {state}")
        try:
            sizes = [m.label for m in sysprint.capabilities(q.name).media]
        except sysprint.SysPrintError:
            sizes = []
        if sizes:
            print(f"  sizes: {'; '.join(sizes[:8])}{' …' if len(sizes) > 8 else ''}")
    if found:
        print("\nCan be added (it's on the network; add it once in Ubuntu Settings → Printers, or run):")
        for a in found:
            print(f"  {a.model}\n    {a.command}")
    print("\nThen pick it in Next Box under Admin → Printers. Nothing was printed or changed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="nextbox", description="Your to-do list on label printers and paper")
    ap.add_argument("--version", action="version", version=f"Next Box {app_version()}")
    ap.add_argument("--dry-run", action="store_true", help="render the PNG only; never touch the printer")
    ap.add_argument("--user", help="whose to-do app and tickets (default: the owner, i.e. first superadmin)")
    ap.add_argument("--json", action="store_true", help="print raw JSON results")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="config + printer reachability")
    t = sub.add_parser("today", help="print today + overdue")
    t.add_argument("--auto", action="store_true", help="the once-a-day guarded print (Home Assistant)")
    lst = sub.add_parser("list", help="print a Todoist filter ('#Groceries', 'p1') or a CalDAV list name")
    lst.add_argument("query")
    lst.add_argument("--title")
    tk = sub.add_parser("task", help="print one task by id")
    tk.add_argument("task_id")
    tx = sub.add_parser("text", help="print a free-text note")
    tx.add_argument("text", nargs="+")
    tx.add_argument("--title", default="NOTE")
    tx.add_argument("--todo", action="store_true", help="also add it to your to-do app")
    c = sub.add_parser("clip", help="print the clipboard (bind this to a hotkey)")
    c.add_argument("--todo", action="store_true", help="add clipboard to your to-do app, then print its ticket")
    pr = sub.add_parser("printed", help="recent print history")
    pr.add_argument("-n", type=int, default=10)
    sc = sub.add_parser("scan", help="read back a photo of a marked-up label")
    sc.add_argument("photo", type=Path)
    sc.add_argument("--label", help="label code (#abc123) if the photo cuts it off")
    sn = sub.add_parser("snap", help="Snap's read-back, tried on your own photos (changes nothing)")
    sns = sn.add_subparsers(dest="snap_cmd", required=True)
    st = sns.add_parser("try", help="read one photo with the AI Snap uses and print what it read; changes nothing")
    st.add_argument("photo", type=Path)
    st.add_argument("--marks", default="mine", choices=["mine", *PRESETS],
                    help="whose marks to read: yours (from Settings, the default) or a preset like simple")
    st.add_argument("--compare", action="store_true",
                    help="read it every way the local AI can (list, direct, rows, two-step, think) and print each")
    st.add_argument("--raw", action="store_true",
                    help="also print the local AI's replies as they came (on this screen only), to paste when "
                         "something goes wrong")
    st.add_argument("--with-cloud", action="store_true",
                    help="with --compare: also read it with Anthropic's AI as a baseline (sends the photo there)")
    cf = sub.add_parser("confirm", help="review a scan's pending items one by one")
    cf.add_argument("scan_id")
    sub.add_parser("serve", help="run the HTTP server")
    hp = sub.add_parser("helper", help="Print Helper: find the label printer on this network, then print one test label")
    hps = hp.add_subparsers(dest="helper_cmd", required=True)
    hps.add_parser("find", help="list the label printers found on this network (model and address)")
    ht = hps.add_parser("test", help="print ONE test label to an address, after you type 'print it'")
    ht.add_argument("--address", required=True, help="the printer's address, e.g. 192.168.1.50")
    ht.add_argument("--model", required=True, help="the printer's model, e.g. QL-1110NWB (or the driver brother_ql)")
    ht.add_argument("--yes-print-it", action="store_true", help="skip the typed 'print it' question")
    hr = hps.add_parser("run", help="Print Helper: print the labels people confirm on your hosted Next Box")
    hr.add_argument("--server", required=True, help="your Next Box address, e.g. https://nextbox.example.com")
    hr.add_argument("--address", required=True, help="this computer's label printer address, e.g. 192.168.1.50")
    hr.add_argument("--model", required=True, help="the label printer's model, e.g. QL-1110NWB (or brother_ql)")
    hr.add_argument("--token-file", help="a file holding the helper token (or set NEXTBOX_HELPER_TOKEN)")
    hr.add_argument("--once", action="store_true", help="check for labels once, then stop")
    pp = sub.add_parser("printers", help="the printers set up on this computer (read only: nothing prints)")
    pps = pp.add_subparsers(dest="printers_cmd", required=True)
    psy = pps.add_parser("system", help="this computer's printers (CUPS), and the ones it can see that can be added")
    psy.add_argument("--caps", metavar="QUEUE", help="what one of them says it can do: sizes, color, resolution")
    dr = sub.add_parser("doctor", help="check the setup step by step and say what to fix")
    dr.add_argument("--json", action="store_true", dest="doctor_json",
                    help="the same checks as one JSON object (for the top-bar status icon)")
    ad = sub.add_parser("add", help="add tasks to your list (one per line; #tag ! tomorrow 3pm ~15m)")
    ad.add_argument("text", nargs="+")
    for name, helptext in (("stickers", "one sticker per task (today's, or a filter like #errand)"),
                           ("strips", "one label of tear-off strips (today's, or a filter)")):
        x = sub.add_parser(name, help=helptext)
        x.add_argument("query", nargs="?", default=None)
    fo = sub.add_parser("focus", help="print Just one thing: the next task, big, with its tiny steps")
    fo.add_argument("task_id", nargs="?", default=None)
    cn = sub.add_parser("connect", help="connect someone's to-do app (prompts for the token/password)")
    cn.add_argument("username")
    cn.add_argument("provider", choices=sorted(READY))
    dc = sub.add_parser("disconnect", help="forget someone's to-do app connection")
    dc.add_argument("username")
    dbp = sub.add_parser("db", help="look inside the database and practice SQL (see DATABASE.md)")
    dbs = dbp.add_subparsers(dest="db_cmd", required=True)
    dbs.add_parser("where", help="where the database is and how to open it")
    for name, helptext in (("tables", "every table, its row count and what it's for"),
                           ("diagram", "how the tables connect")):
        x = dbs.add_parser(name, help=helptext)
        x.add_argument("--practice", action="store_true", help="the practice database instead of the real one")
    sch = dbs.add_parser("schema", help="the columns of one table")
    sch.add_argument("table")
    sch.add_argument("--practice", action="store_true")
    q = dbs.add_parser("sql", help="run a SQL query (read-only on the real database)")
    q.add_argument("query")
    q.add_argument("--practice", action="store_true", help="query the practice database")
    q.add_argument("--write", action="store_true", help="allow INSERT/UPDATE/DELETE (practice database only)")
    dbs.add_parser("demo", help="(re)build the practice database with realistic fake data")
    bk = dbs.add_parser("backup", help="save a checked copy of the real database in the data folder's backups/")
    bk.add_argument("--keep", type=int, default=None, metavar="N",
                    help="afterwards keep only the newest N copies there (the nightly timer uses 14)")
    bk.add_argument("--to", default=None, metavar="DIR",
                    help="also put a checked copy in DIR, on another disk, a USB stick or a synced folder "
                         "(--keep applies there too). Without it: NEXTBOX_BACKUP_TO in .env, if set")
    rs = dbs.add_parser("restore", help="put a backup back in place of the database (stop Next Box first; a safety "
                                         "copy of the current database is made)")
    rs.add_argument("file", metavar="BACKUP_FILE",
                    help="a copy `nextbox db backup` made (backups/nextbox-....db or .sql)")
    rs.add_argument("--yes", action="store_true", help="don't ask: go ahead without typing RESTORE")
    cp = dbs.add_parser("copy-to", help="copy everything into another, empty database: PostgreSQL at home or at a "
                                        "hosting company (scripts/cloud-migrate.sh, DEPLOY.md)")
    cp.add_argument("url", help="postgresql://user:password@host/nextbox, or - to read it from stdin (it holds "
                                "the password; sslmode=require is added for a server on another computer)")
    cp.add_argument("--source", help="copy from this URL instead of the database Next Box uses here")
    cp.add_argument("--check", action="store_true",
                    help="only connect and report (reachable? encrypted? empty?); copy nothing")
    iv = sub.add_parser("invite", help="make a one-time code so someone can create their own account")
    iv.add_argument("--days", type=int, default=7, help="how long the code works (1-90 days)")
    iv.add_argument("--own-household", action="store_true", help="they get their own household and printers")
    iv.add_argument("--beta", action="store_true", help="mark them as a beta tester")
    iv.add_argument("--note", default="", help="who it's for, e.g. 'Sam from work'")
    pn = sub.add_parser("prune", help="delete tickets and scans older than N days")
    pn.add_argument("--days", type=int, default=None)
    mv = sub.add_parser("move", help="move Next Box to another PC (README: Move Next Box to another PC)")
    mvs = mv.add_subparsers(dest="move_cmd", required=True)
    pk = mvs.add_parser("pack", help="on the old PC: make one locked file with everything (asks for a passphrase)")
    pk.add_argument("--out", type=Path, help="a folder or file name for it (default: your home folder)")
    pk.add_argument("--while-running", action="store_true",
                    help="copy while Next Box runs (consistent, but what changes later stays behind)")
    pk.add_argument("--path-file", help=argparse.SUPPRESS)
    mi = mvs.add_parser("info", help="which Next Box made a move file, when and on which PC (no passphrase)")
    mi.add_argument("file", type=Path)
    mu = mvs.add_parser("unpack", help="on the new PC: put a move file's Next Box here")
    mu.add_argument("file", type=Path)
    mu.add_argument("--replace", action="store_true",
                    help="put it in place of the Next Box already on this PC (that one is kept in backups/)")
    mu.add_argument("--replace-newer", action="store_true",
                    help="even when the Next Box on this PC has newer lists than the file (only for a test copy)")
    mu.add_argument("--port", type=int, help="run Next Box on this port here (NEXTBOX_PORT in .env)")
    mu.add_argument("--no-next-steps", action="store_true", help=argparse.SUPPRESS)
    ns = mvs.add_parser("next-steps", help="after a move: the phone address, Home Assistant's new address, the tunnel")
    ns.add_argument("--tunnel-here", action="store_true", help=argparse.SUPPRESS)  # move-in.sh turned it on again
    mvs.add_parser("address", help=argparse.SUPPRESS)  # scripts: "<this PC's IP> <port>"
    mvs.add_parser("status", help="where the move stands on this PC: one short report, safe to paste (no secrets)")
    mk = mvs.add_parser("marker", help="the MOVED-AWAY marker that keeps Next Box off here (scripts/move-out.sh)")
    mk.add_argument("marker_cmd", choices=["set", "show", "clear"])
    mk.add_argument("--file", help="set: the move file's name")
    mk.add_argument("--off", action="append", default=[], choices=["service", "tray", "cloudflared"],
                    help="set: something move-out.sh turned off (--undo turns it back on)")
    mk.add_argument("--date", action="store_true", help="show: only the day it moved")
    mk.add_argument("--name", action="store_true", help="show: only the move file's name")
    mk.add_argument("--turned-off", action="store_true", help="show: only what was turned off")
    us = sub.add_parser("user", help="manage web sign-in accounts")
    us.add_argument("action", choices=["add", "passwd", "role", "enable", "disable", "remove", "list",
                                       "protect", "unprotect", "owner"])
    us.add_argument("username", nargs="?")
    us.add_argument("role", nargs="?", choices=["user", "admin", "superadmin"],
                    help="for `role` (and optionally `add`)")

    args = ap.parse_args(argv)
    os.umask(0o077)  # files Next Box writes stay private to this desktop user
    settings = load_settings()
    if args.cmd == "move":
        return _move(settings, args)
    if args.cmd not in WHEN_MOVED_AWAY:
        from .move import MOVED_EXIT, moved_away_message, read_marker
        marker = read_marker(settings.data_dir)
        if marker is not None:  # this PC's copy is old now: nothing may serve, print or change it
            message = moved_away_message(marker, serving=args.cmd == "serve")
            print(message, file=sys.stderr)
            if args.cmd == "clip":  # the hotkey has no terminal to show it in
                _notify("Next Box", message)
            return MOVED_EXIT
    if args.cmd == "helper":  # no database: it only finds a printer and prints one test label
        from . import helper
        if args.helper_cmd == "find":
            return helper.find(settings)
        if args.helper_cmd == "run":
            return helper.run(settings, args.server, args.address, args.model, token_file=args.token_file,
                              once=args.once)
        return helper.test_label(settings, args.address, args.model, yes_print_it=args.yes_print_it,
                                 dry_run=bool(args.dry_run))
    if args.cmd == "printers":  # read only, no database: it asks CUPS, never prints or adds a printer
        return _system_printers(args.caps, as_json=bool(args.json))
    if args.cmd == "doctor":
        # Before anything opens the database: a database that's down is then one of its answers (with its
        # fix), not a traceback, and the status icon (--json) still gets one JSON object.
        from .doctor import run_doctor
        return run_doctor(settings, None, as_json=bool(args.doctor_json or args.json))
    if args.cmd == "db" and args.db_cmd == "restore":  # before anything opens (or makes) the database it replaces
        return _restore(settings.data_dir, args, settings.port)
    try:
        accounts = Accounts(settings.data_dir)
    except OperationalError:  # PostgreSQL is down or unreachable: one sentence, never a traceback (or the URL)
        print(database_down(settings.hosted), file=sys.stderr)
        return 1
    conns = Connections(settings, accounts, Vault(settings.data_dir))
    who = (args.user or accounts.owner() or "cli").lower()
    ctx = Context(settings=settings, store=Store(settings.data_dir), user=who,
                  printers=Printers(settings.data_dir, settings),
                  tasks_factory=lambda: conns.provider_for(who),
                  prefs=(accounts.get(who) or {}).get("prefs") or default_prefs(),
                  tag_colors=Tags(accounts.db, who).colors() if accounts.get(who) else {})
    dry = args.dry_run or None

    if args.cmd == "db":
        return _db(settings.data_dir, args, settings)
    if args.cmd == "invite":
        admin = accounts.protected() or accounts.owner() or "cli"
        try:
            code = accounts.create_invite(accounts.household_of(who) or "home", admin, days=args.days,
                                          beta=args.beta, note=args.note, own_household=args.own_household)
        except AuthError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Invite code: {code}  (works once, for {args.days} days)")
        print(f"They open the web app, tap 'Have an invite code?', and enter it. Link: /app/#join={code}")
        return 0
    if args.cmd == "add":
        if not accounts.get(who):
            print("Create your account first: nextbox user add <name>")
            return 1
        items = parse_dump("\n".join(args.text), date.today())
        bad = [i for i in items if i.get("problem")]
        for item in bad:  # all or nothing, like Brain dump
            print(f"line {item['line']}: {item['problem']}", file=sys.stderr)
        if bad:
            print("Nothing was added.", file=sys.stderr)
            return 1
        mine = LocalTasks(accounts.db, who, accounts.household_of(who) or "home")
        for task in mine.create_many([i for i in items if not i.get("ticked")]):
            print(f"added {task['id']}: {task['content']}")
        return 0
    if args.cmd == "connect":
        return _connect(conns, args.username.lower(), args.provider)
    if args.cmd == "disconnect":
        conns.disconnect(args.username.lower())
        print(f"{args.username}: disconnected")
        return 0
    if args.cmd == "prune":
        print(ctx.store.prune(args.days or settings.retention_days))
        return 0

    try:
        if args.cmd == "status":
            out = {"printer_reachable": printer.is_reachable(settings.printer_ip), **settings.redacted()}
            print(json.dumps(out, indent=2))
            return 0 if out["printer_reachable"] else 1
        if args.cmd == "user":
            return _user(Accounts(settings.data_dir), args.action, args.username, args.role,
                         data_dir=settings.data_dir)
        if args.cmd == "serve":
            import uvicorn

            from .server import build_default_app

            # No access log: request lines (IP + time) would let someone match people to feedback.
            # proxy_headers: behind the Cloudflare tunnel (which connects from this computer), use the
            # visitor's real address for sign-in limits and https for cookies. Only trusted from localhost,
            # unless NEXTBOX_FORWARDED_ALLOW_IPS says otherwise; hosted, the host's private network only
            # (config.HOSTED_FORWARDED_ALLOW_IPS), never "*" (the visitor writes the leftmost entry).
            # Hosted, one process (the sign-in limits are counted in memory) behind the host's proxy: keep idle
            # connections longer than the proxy does, and answer 503 to a burst instead of running out of memory.
            extra = {"timeout_keep_alive": 65, "limit_concurrency": 50} if settings.hosted else {}
            uvicorn.run(build_default_app(), host=settings.host, port=settings.port, access_log=False,
                        proxy_headers=True, forwarded_allow_ips=settings.forwarded_allow_ips, **extra)
            return 0
        if args.cmd == "printed":
            for r in ctx.store.list_printed(args.n, by=who):
                flag = " (dry)" if r["dry_run"] else ""
                print(f"#{r['id']}  {r['created_at']}  {r['kind']:<5} {r['source']:<6} {r['title'][:40]}{flag}")
            return 0
        if args.cmd == "snap":
            return snap_try(settings, args.photo, args.marks, ctx.prefs, compare=args.compare,
                            with_cloud=args.with_cloud, show_raw=args.raw)
        if args.cmd == "scan":
            problem = snap_problem(settings)
            if problem:  # reading a photo needs a key or a local AI: say so instead of failing
                print(problem, file=sys.stderr)
                return 1
            data, media = scan.prepare_photo(args.photo.read_bytes())
            from .marks import effective
            rec = scan.scan_photo(ctx, scan.vision_for(settings, effective(ctx.prefs)), data, media,
                                  (args.label or "").lstrip("#") or None)
            print(json.dumps(rec, indent=2, ensure_ascii=False))
            if rec["needs_confirmation"]:
                print(f"\n{len(rec['needs_confirmation'])} item(s) need you: nextbox confirm {rec['id']}")
            return 0
        if args.cmd == "confirm":
            rec = ctx.store.get_scan(args.scan_id)
            if not rec:
                print("no such scan", file=sys.stderr)
                return 1
            decisions = {}
            for item in rec["needs_confirmation"]:
                if item["status"] != "pending":
                    continue
                verb = {"drop": "DELETE", "done": "complete", "tomorrow": "move to tomorrow"}[item["mark"]]
                ans = input(f"row {item['row']}: {verb} '{item['content']}' "
                            f"(confidence {item['confidence']})? [y/N] ").strip().lower()
                decisions[item["row"]] = "confirm" if ans == "y" else "skip"
            rec = scan.confirm(ctx, args.scan_id, decisions)
            for item in rec["needs_confirmation"]:
                print(f"row {item['row']}: {item['status']}")
            return 0

        if args.cmd == "today":
            result = jobs.print_today(ctx, source="auto" if args.auto else "manual", dry_run=dry)
        elif args.cmd == "list":
            result = jobs.print_filter(ctx, args.query, args.title, dry_run=dry)
        elif args.cmd == "task":
            result = jobs.print_task(ctx, args.task_id, dry_run=dry)
        elif args.cmd == "text":
            text = " ".join(args.text)
            result = (jobs.add_and_print(ctx, text, dry_run=dry) if args.todo
                      else jobs.print_text(ctx, text, args.title, dry_run=dry))
        elif args.cmd == "stickers":
            result = jobs.print_stickers(ctx, query=args.query, dry_run=dry)
        elif args.cmd == "strips":
            result = jobs.print_strips(ctx, query=args.query, dry_run=dry)
        elif args.cmd == "focus":
            result = jobs.print_focus(ctx, args.task_id, dry_run=dry)
        elif args.cmd == "clip":
            text = jobs.read_clipboard().strip()[:jobs.MAX_TEXT]  # a whole email copied: the label shows the start
            if not text:
                _notify("Next Box", "Clipboard is empty")
                return 1
            result = (jobs.add_and_print(ctx, text, dry_run=dry) if args.todo
                      else jobs.print_text(ctx, text, "CLIP", dry_run=dry))
            _notify("Next Box", f"{'Added + ' if args.todo else ''}{result['status']}: {text[:60]}")
        else:  # pragma: no cover
            ap.error(args.cmd)
    except Exception as exc:
        if args.cmd == "clip":
            _notify("Next Box failed", str(exc))
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json and isinstance(result, dict) and result.get("id") and result.get("status") != "skipped":
        result = {**result, "png": str(ctx.store.png_path(result["id"]))}  # the label image, to open it
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str)) if args.json else _show(result, ctx.store)
    return 0


if __name__ == "__main__":
    sys.exit(main())
