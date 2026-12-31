"""python -m touchline: serve, owner, reset, backup, restore, doctor."""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
from pathlib import Path

from . import auth, db
from .app import EMAIL, Site, build, data_dir


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="touchline")
    sub = p.add_subparsers(dest="do", required=True)
    s = sub.add_parser("serve", help="run the server (this computer only; the tunnel carries it further)")
    s.add_argument("--port", type=int, default=int(os.environ.get("TOUCHLINE_PORT") or 8790))
    o = sub.add_parser("owner", help="make a link that creates a superadmin")
    o.add_argument("email")
    o.add_argument("--name", default="Owner")
    r = sub.add_parser("reset", help="make a link that sets a new password")
    r.add_argument("email")
    b = sub.add_parser("backup", help="make a checked copy of the database")
    b.add_argument("--to", type=Path)
    b.add_argument("--keep", type=int, default=14)
    v = sub.add_parser("restore", help="put a backup in place (stop Touchline first)")
    v.add_argument("file", type=Path)
    sub.add_parser("doctor", help="check that everything is in order")
    a = p.parse_args(argv)
    os.umask(0o077)
    data, public = data_dir(), os.environ.get("TOUCHLINE_URL", "")
    path = data / "touchline.db"
    base = public or f"http://localhost:{os.environ.get('TOUCHLINE_PORT') or 8790}"
    if a.do == "serve":
        import uvicorn
        uvicorn.run(build(data, public), host="127.0.0.1", port=a.port, server_header=False, access_log=False, proxy_headers=False)
    elif a.do in ("owner", "reset"):
        if not EMAIL.match(a.email):
            print("That doesn't look like an email address.")
            return 1
        site = Site(data, public)
        with db.change(path) as con:
            u = con.execute("SELECT * FROM users WHERE email=?", (a.email,)).fetchone()
            if a.do == "reset" and not u:
                print("Nobody has an account with that email.")
                return 1
            tok = site.make_link(con, a.do, a.email.lower(), u["name"] if u else a.name, days=1)
            db.note(con, None, None, f"Made {'an owner' if a.do == 'owner' else 'a password'} link on this computer")
        print("Open this link within a day. It works once, so don't share it:\n")
        print(f"  {base}/#join={tok}\n")
    elif a.do == "backup":
        if not path.exists():
            print("There is no database yet.")
            return 1
        print("Backed up to", db.backup(path, a.to or data / "backups", max(1, a.keep)))
    elif a.do == "restore":
        try:
            aside = db.restore(path, a.file)
        except (ValueError, sqlite3.Error, OSError) as e:
            print("Nothing was changed.", e)
            return 1
        print("Restored." + (f" What was there before is kept in {aside}" if aside else ""))
    elif a.do == "doctor":
        return doctor(data, path, base)
    return 0


def doctor(data: Path, path: Path, base: str) -> int:
    bad = 0

    def say(ok, line):
        nonlocal bad
        bad += not ok
        print(("ok      " if ok else "FIX     ") + line)
    if not path.exists():
        say(False, "No database yet. Start Touchline once.")
        return 1
    with db.opened(path) as con:
        try:
            db.check(con)
            say(True, "The database is sound")
        except ValueError as e:
            say(False, str(e))
        n = con.execute("SELECT COUNT(*) FROM users WHERE super=1 AND off=0").fetchone()[0]
        say(n > 0, f"Superadmins: {n}")
    say(path.stat().st_mode & 0o077 == 0, "Only you can read the database file")
    last = sorted((data / "backups").glob("touchline-*.db"))
    fresh = last and time.time() - last[-1].stat().st_mtime < 3 * 86400
    say(bool(fresh), f"Newest backup: {last[-1].name if last else 'none yet'}")
    print("Address:", base)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
