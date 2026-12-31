"""The web server: sign-in, people, and the one place team data is read and written."""
from __future__ import annotations

import io
import json
import os
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlparse

import segno
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import auth, db, rules

ROOT = Path(__file__).resolve().parents[2]  # the folder that holds js/ and css/
COOKIE = "touchline"
SESSION = 30 * 86400
LEVELS = ("local", "club", "college", "d1")
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
MOST = 4 * 1024 * 1024  # the largest request
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
       "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
SCREEN = re.compile(r"^[a-z-]{1,24}$")


class Problem(Exception):
    def __init__(self, status: int, say: str, **more):
        self.status, self.body = status, {"error": say, **more}


class Site:
    def __init__(self, data: Path, public: str = ""):
        self.path = data / "touchline.db"
        self.public = public.rstrip("/")
        self.by_ip, self.by_pair, self.by_email = auth.Limiter(30, 900), auth.Limiter(8, 900), auth.Limiter(60, 900)
        db.prepare(self.path)

    # Who is asking

    def person(self, con, req, ready=True):
        """The signed-in person, or 401. ready: two-step sign-in must be finished where it's required."""
        tok = req["cookie"]
        row = con.execute("SELECT u.*, s.token AS session, s.seen AS s_seen FROM sessions s JOIN users u ON u.id=s.user WHERE s.token=?",
                          (auth.fingerprint(tok),)).fetchone() if tok else None
        if not row or row["off"] or row["s_seen"] < time.time() - SESSION:
            raise Problem(401, "Please sign in.")
        if row["s_seen"] < time.time() - 600 and not con.in_transaction:
            con.execute("UPDATE sessions SET seen=? WHERE token=?", (time.time(), row["session"]))
        if ready and not row["totp"] and self.needs_code(con, row):
            raise Problem(403, "Set up two-step sign-in first.", need="two-step")
        return row

    def needs_code(self, con, user) -> bool:
        return bool(user["super"]) or con.execute("SELECT 1 FROM members WHERE user=? AND role='admin' AND stopped=0", (user["id"],)).fetchone() is not None

    def ctx(self, con, user, team) -> dict:
        """What this person is on this team. 404 when nothing, so nobody learns which teams exist."""
        t = con.execute("SELECT * FROM teams WHERE id=?", (team if isinstance(team, int) and not isinstance(team, bool) else -1,)).fetchone()
        m = con.execute("SELECT * FROM members WHERE user=? AND team=? AND stopped=0", (user["id"], team)).fetchone() if t else None
        if not t or not (m or user["super"]):
            raise Problem(404, "There is no such team, or you don't have access to it.")
        role = "superadmin" if user["super"] else m["role"]
        pids = []
        if role == "player" and m["pid"]:
            pids = [m["pid"]]
        elif role == "parent":
            pids = [r["pid"] for r in con.execute("SELECT pid FROM family WHERE user=? AND team=? AND ok IS NOT NULL", (user["id"], team))]
        # Off the roster (deleted, or left before a new season) means out, without anyone having to remember it.
        here = [p for p in pids if con.execute("SELECT 1 FROM records WHERE season=? AND k='players' AND id=? AND d IS NOT NULL", (t["season"], p)).fetchone()]
        if role == "player" and not here:
            raise Problem(404, "You're not on this team's roster right now. Ask your coach.")
        pids = here
        return {"role": role, "uid": user["id"], "pids": pids, "off": json.loads(m["off"]) if m else [], "team": t, "name": user["name"]}

    def head(self, con, user, team) -> dict:
        c = self.ctx(con, user, team)
        if rules.rank(c["role"]) < rules.rank("admin"):
            raise Problem(403, "Only the head coach can do this.")
        return c

    def boss(self, con, req):
        u = self.person(con, req)
        if not u["super"]:
            raise Problem(403, "Only the superadmin can do this.")
        return u

    # Signing in

    def slow(self, ip, email):
        if self.by_ip.blocked(ip) or self.by_pair.blocked(f"{ip} {email}") or self.by_email.blocked(email):
            raise Problem(429, "Too many tries. Wait 15 minutes, then try again.")

    def missed(self, ip, email):
        self.by_ip.missed(ip)
        self.by_pair.missed(f"{ip} {email}")
        self.by_email.missed(email)

    def login(self, req, b):
        email, ip = text(b, "email", 254).lower(), req["ip"]
        self.slow(ip, email)
        with db.opened(self.path) as con:
            u = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        good = auth.check_password(str(b.get("password") or "")[:200], u) and not u["off"]
        if not good:
            self.missed(ip, email)
            raise Problem(401, "That email and password don't match.")
        with db.change(self.path) as con:
            u = con.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
            if u["totp"]:
                code = str(b.get("code") or "")
                if not code:
                    raise Problem(401, "Type the six digits from your authenticator app.", need="code")
                step = auth.check_code(u["totp"], code, u["totp_step"])
                left = None if step else auth.spend_recovery(u["codes"], code)
                if not step and left is None:
                    self.missed(ip, email)
                    raise Problem(401, "That code didn't work. Wait for the next one and try again.", need="code")
                if step:
                    con.execute("UPDATE users SET totp_step=? WHERE id=?", (step, u["id"]))
                else:
                    con.execute("UPDATE users SET codes=? WHERE id=?", (left, u["id"]))
                    db.note(con, u["id"], None, "Signed in with a recovery code")
            db.note(con, u["id"], None, "Signed in")
            tok = self.session(con, u["id"], req)
        self.by_pair.clear(f"{ip} {email}")
        return {"ok": True}, tok

    def session(self, con, user, req) -> str:
        tok, now = auth.token(), time.time()
        con.execute("DELETE FROM sessions WHERE seen<?", (now - SESSION,))
        con.execute("INSERT INTO sessions VALUES(?,?,?,?,?)", (auth.fingerprint(tok), user, now, now, device(req["agent"])))
        return tok

    def logout(self, req, b):
        with db.change(self.path) as con:
            con.execute("DELETE FROM sessions WHERE token=?", (auth.fingerprint(req["cookie"] or ""),))
        return {"ok": True}, ""

    def me(self, req, q):
        with db.opened(self.path) as con:
            u = self.person(con, req, ready=False)
            need = "two-step" if not u["totp"] and self.needs_code(con, u) else None
            teams = []
            rows = con.execute("SELECT * FROM teams ORDER BY id") if u["super"] else con.execute(
                "SELECT t.* FROM teams t JOIN members m ON m.team=t.id WHERE m.user=? AND m.stopped=0 ORDER BY t.id", (u["id"],))
            for t in [] if need else rows.fetchall():
                try:
                    c = self.ctx(con, u, t["id"])
                except Problem:
                    continue
                item = {"id": t["id"], "name": t["name"], "level": t["level"], "role": c["role"], "season": t["season"], "off": c["off"], "pids": c["pids"]}
                if rules.staff(c["role"]):
                    item["seasons"] = [dict(r) for r in con.execute("SELECT id, name FROM seasons WHERE team=? ORDER BY id DESC", (t["id"],))]
                if c["role"] == "player" and c["pids"]:
                    item["family"] = [dict(r) for r in con.execute(
                        "SELECT f.user, u.name, f.ok IS NOT NULL AS ok FROM family f JOIN users u ON u.id=f.user JOIN members m ON m.user=f.user AND m.team=f.team "
                        "WHERE f.team=? AND f.pid=? AND m.stopped=0", (t["id"], c["pids"][0]))]
                teams.append(item)
            devices = [{"id": r["token"][:12], "device": r["device"], "seen": r["seen"], "here": r["token"] == u["session"]}
                       for r in con.execute("SELECT * FROM sessions WHERE user=? ORDER BY seen DESC", (u["id"],))]
            return {"id": u["id"], "name": u["name"], "email": u["email"], "super": bool(u["super"]), "twoStep": bool(u["totp"]), "need": need,
                    "teams": teams, "devices": devices, "codesLeft": len(json.loads(u["codes"]))}

    def password(self, req, b):
        with db.opened(self.path) as con:
            u = self.person(con, req, ready=False)
        self.reauth(u, req, b)
        bad = auth.password_problem(b.get("new"), u["email"])
        if bad:
            raise Problem(400, bad)
        salt, h = auth.hash_password(b["new"])
        with db.change(self.path) as con:
            con.execute("UPDATE users SET salt=?, hash=? WHERE id=?", (salt, h, u["id"]))
            con.execute("DELETE FROM sessions WHERE user=? AND token<>?", (u["id"], u["session"]))
            db.note(con, u["id"], None, "Changed their password")
        return {"ok": True}

    def reauth(self, u, req, b):
        self.slow(req["ip"], u["email"].lower())
        if not auth.check_password(str(b.get("password") or "")[:200], u):
            self.missed(req["ip"], u["email"].lower())
            raise Problem(400, "That isn't your current password.")

    def devices_out(self, req, b):
        with db.change(self.path) as con:
            u = self.person(con, req, ready=False)
            con.execute("DELETE FROM sessions WHERE user=? AND token<>?", (u["id"], u["session"]))
        return {"ok": True}

    def two_step_start(self, req, b):
        with db.opened(self.path) as con:
            u = self.person(con, req, ready=False)
        if u["totp"]:
            self.reauth(u, req, b)
        key = auth.new_key()
        with db.change(self.path) as con:
            con.execute("UPDATE users SET totp_new=? WHERE id=?", (key, u["id"]))
        uri, pic = auth.key_uri(key, u["email"]), io.BytesIO()
        segno.make(uri, error="m").save(pic, kind="png", scale=6, border=3)
        import base64
        return {"key": key, "uri": uri, "qr": "data:image/png;base64," + base64.b64encode(pic.getvalue()).decode()}

    def two_step_confirm(self, req, b):
        with db.change(self.path) as con:
            u = self.person(con, req, ready=False)
            step = auth.check_code(u["totp_new"], text(b, "code", 12), 0) if u["totp_new"] else 0
            if not step:
                raise Problem(400, "That code didn't match. Check the time on your phone is set automatically, then try the next code.")
            codes, stored = auth.recovery_codes()
            con.execute("UPDATE users SET totp=totp_new, totp_new=NULL, totp_step=?, codes=? WHERE id=?", (step, stored, u["id"]))
            db.note(con, u["id"], None, "Turned on two-step sign-in")
        return {"codes": codes}

    # Invitations and password links

    def link_row(self, con, tok):
        r = con.execute("SELECT l.*, t.name AS team_name FROM links l LEFT JOIN teams t ON t.id=l.team WHERE l.token=?", (auth.fingerprint(str(tok)[:200]),)).fetchone()
        if not r or r["used"] or r["expires"] < time.time():
            raise Problem(404, "This link has expired or was already used. Ask for a new one.")
        return r

    def link_look(self, req, b):
        with db.opened(self.path) as con:
            r = self.link_row(con, b.get("token"))
            has = con.execute("SELECT 1 FROM users WHERE email=?", (r["email"],)).fetchone() is not None
            return {"kind": r["kind"], "name": r["name"], "email": r["email"], "team": r["team_name"], "role": r["role"], "hasAccount": has}

    def link_use(self, req, b):
        if self.by_ip.blocked(req["ip"]):
            raise Problem(429, "Too many tries. Wait 15 minutes, then try again.")
        pw = b.get("password")
        with db.change(self.path) as con:
            r = self.link_row(con, b.get("token"))
            u = con.execute("SELECT * FROM users WHERE email=?", (r["email"],)).fetchone()
            now = time.time()
            if r["kind"] == "reset" or not u:
                bad = auth.password_problem(pw, r["email"])
                if bad:
                    raise Problem(400, bad)
                salt, h = auth.hash_password(pw)
            if r["kind"] == "reset":
                if not u:
                    raise Problem(404, "That account no longer exists.")
                con.execute("UPDATE users SET salt=?, hash=?, totp=NULL, totp_new=NULL, codes='[]' WHERE id=?", (salt, h, u["id"]))
                con.execute("DELETE FROM sessions WHERE user=?", (u["id"],))
                uid, said = u["id"], "Set a new password with a link"
            else:
                if u:
                    self.slow(req["ip"], u["email"].lower())
                    if u["off"] or not auth.check_password(str(pw or "")[:200], u):
                        self.missed(req["ip"], u["email"].lower())
                        raise Problem(400, "You already have an account with this email. Type its password.")
                    if u["totp"] and not self.second(con, u, b):
                        self.missed(req["ip"], u["email"].lower()) if b.get("code") else None
                        raise Problem(401, "Type the six digits from your authenticator app.", need="code")
                    uid = u["id"]
                else:
                    name = text(b, "name", 80) or r["name"]
                    uid = con.execute("INSERT INTO users(email,name,salt,hash,created) VALUES(?,?,?,?,?)", (r["email"], name, salt, h, now)).lastrowid
                if r["kind"] == "owner":
                    con.execute("UPDATE users SET super=1 WHERE id=?", (uid,))
                else:
                    pids = json.loads(r["pids"])
                    con.execute("INSERT INTO members(user,team,role,pid,created) VALUES(?,?,?,?,?) ON CONFLICT(user,team) DO UPDATE SET role=excluded.role, pid=excluded.pid, off='[]', stopped=0",
                                (uid, r["team"], r["role"], pids[0] if r["role"] == "player" and pids else None, now))
                    con.execute("DELETE FROM family WHERE user=? AND team=?", (uid, r["team"]))
                    if r["role"] == "parent":
                        con.executemany("INSERT INTO family(user,team,pid) VALUES(?,?,?)", [(uid, r["team"], p) for p in pids])
                said = "Joined"
            con.execute("UPDATE links SET used=? WHERE id=?", (now, r["id"]))
            db.note(con, uid, r["team"], said)
            tok = self.session(con, uid, req) if r["kind"] != "reset" else None
        return ({"ok": True, "team": r["team"]}, tok) if tok else {"ok": True}

    def second(self, con, u, b) -> bool:
        step = auth.check_code(u["totp"], str(b.get("code") or ""), u["totp_step"])
        if step:
            con.execute("UPDATE users SET totp_step=? WHERE id=?", (step, u["id"]))
        return bool(step)

    def make_link(self, con, kind, email, name, team=None, role=None, pids=(), by=None, days=7) -> str:
        tok = auth.token()
        con.execute("UPDATE links SET used=? WHERE email=? AND kind=? AND team IS ? AND used IS NULL", (time.time(), email, kind, team))
        con.execute("INSERT INTO links(token,kind,email,name,team,role,pids,by,expires) VALUES(?,?,?,?,?,?,?,?,?)",
                    (auth.fingerprint(tok), kind, email, name, team, role, json.dumps(list(pids)), by, time.time() + days * 86400))
        return tok

    def invite(self, req, b):
        email, name, role = text(b, "email", 254).lower(), text(b, "name", 80), b.get("role")
        with db.change(self.path) as con:
            u = self.person(con, req)
            c = self.head(con, u, b.get("team"))
            if not EMAIL.match(email) or not name:
                raise Problem(400, "Add a name and a full email address.")
            if role not in rules.ROLES[:4]:
                raise Problem(400, "Choose what they can open.")
            if rules.rank(role) >= rules.rank(c["role"]):
                raise Problem(403, "You can only add people below your own level.")
            t = c["team"]
            here = con.execute("SELECT m.role, m.stopped, u.super FROM members m JOIN users u ON u.id=m.user WHERE u.email=? AND m.team=?", (email, t["id"])).fetchone()
            if here and not here["stopped"]:
                raise Problem(400, "That person is already on this team. Change their access in the list.")
            if here and rules.rank(here["role"]) >= rules.rank(c["role"]):
                raise Problem(403, "You can only add people below your own level.")
            pids = self.roster_ids(con, t, b.get("pids"), role)
            tok = self.make_link(con, "invite", email, name, t["id"], role, pids, u["id"])
            db.note(con, u["id"], t["id"], f"Invited {name} as {role}")
        return {"path": f"/#join={tok}"}

    def roster_ids(self, con, team, pids, role) -> list[str]:
        if role not in ("player", "parent"):
            return []
        have = {r["id"] for r in con.execute("SELECT id FROM records WHERE season=? AND k='players' AND d IS NOT NULL", (team["season"],))}
        pids = [p for p in pids if isinstance(p, str)] if isinstance(pids, list) else []
        if not pids or not set(pids) <= have or (role == "player" and len(pids) != 1):
            raise Problem(400, "Pick who they are on the roster." if role == "player" else "Pick at least one player on the roster.")
        return pids[:10]

    def invite_cancel(self, req, b):
        with db.change(self.path) as con:
            u = self.person(con, req)
            c = self.head(con, u, b.get("team"))
            r = con.execute("SELECT * FROM links WHERE id=? AND team=? AND used IS NULL", (b.get("id"), c["team"]["id"])).fetchone()
            if not r:
                raise Problem(404, "That invitation was already used or cancelled.")
            con.execute("UPDATE links SET used=? WHERE id=?", (time.time(), r["id"]))
            db.note(con, u["id"], c["team"]["id"], f"Cancelled the invitation for {r['name']}")
        return {"ok": True}

    # People

    def people(self, req, q):
        with db.opened(self.path) as con:
            u = self.person(con, req)
            t = self.head(con, u, number(q, "team"))["team"]
            fam = con.execute("SELECT * FROM family WHERE team=?", (t["id"],)).fetchall()
            out = [{"id": r["user"], "name": r["name"], "email": r["email"], "role": r["role"], "pid": r["pid"], "off": json.loads(r["off"]), "stopped": bool(r["stopped"]),
                    "twoStep": bool(r["totp"]), "super": bool(r["super"]), "seen": r["seen"], "family": [{"pid": f["pid"], "ok": f["ok"] is not None} for f in fam if f["user"] == r["user"]]}
                   for r in con.execute("SELECT m.*, u.name, u.email, u.totp, u.super, (SELECT MAX(seen) FROM sessions s WHERE s.user=u.id) AS seen "
                                        "FROM members m JOIN users u ON u.id=m.user WHERE m.team=? ORDER BY u.name", (t["id"],))]
            waiting = [{"id": r["id"], "name": r["name"], "email": r["email"], "role": r["role"], "expires": r["expires"]}
                       for r in con.execute("SELECT * FROM links WHERE team=? AND kind='invite' AND used IS NULL AND expires>? ORDER BY id DESC", (t["id"], time.time()))]
            return {"people": out, "waiting": waiting}

    def under(self, con, req, b):
        """The team, the person asking, and someone below them on it."""
        u = self.person(con, req)
        c = self.head(con, u, b.get("team"))
        m = con.execute("SELECT m.*, u.name, u.email, u.super FROM members m JOIN users u ON u.id=m.user WHERE m.team=? AND m.user=?", (c["team"]["id"], b.get("user"))).fetchone()
        if not m:
            raise Problem(404, "That person isn't on this team.")
        if m["user"] == u["id"] or m["super"] or rules.rank(m["role"]) >= rules.rank(c["role"]):
            raise Problem(403, "You can only change people below your own level.")
        return u, c, m

    def person_change(self, req, b):
        with db.change(self.path) as con:
            u, c, m = self.under(con, req, b)
            t, said = c["team"], []
            if "role" in b:
                role = b["role"]
                if role not in rules.ROLES[:4] or rules.rank(role) >= rules.rank(c["role"]):
                    raise Problem(403, "You can only give access below your own level.")
                pids = self.roster_ids(con, t, b.get("pids"), role)
                kept = {r["pid"]: r["ok"] for r in con.execute("SELECT pid, ok FROM family WHERE user=? AND team=?", (m["user"], t["id"]))} if m["role"] == role else {}
                con.execute("DELETE FROM family WHERE user=? AND team=?", (m["user"], t["id"]))
                con.execute("UPDATE members SET role=?, pid=?, off='[]' WHERE user=? AND team=?", (role, pids[0] if role == "player" else None, m["user"], t["id"]))
                if role == "parent":
                    con.executemany("INSERT INTO family(user,team,pid,ok) VALUES(?,?,?,?)", [(m["user"], t["id"], p, kept.get(p)) for p in pids])
                if role != m["role"]:
                    said.append(f"Changed {m['name']} from {m['role']} to {role}")
            if "off" in b:
                now = b.get("role", m["role"])
                off = [a for a in b["off"] if a in rules.AREAS] if isinstance(b["off"], list) and now == "assistant" else []
                con.execute("UPDATE members SET off=? WHERE user=? AND team=?", (json.dumps(off), m["user"], t["id"]))
                said.append(f"Changed what {m['name']} can open")
            if "stopped" in b:
                stop = b["stopped"] is True
                con.execute("UPDATE members SET stopped=? WHERE user=? AND team=?", (int(stop), m["user"], t["id"]))
                if stop:
                    con.execute("DELETE FROM sessions WHERE user=?", (m["user"],))
                said.append(f"Turned {'off' if stop else 'on'} access for {m['name']}")
            self.drop_links(con, m, t)
            for line in said:
                db.note(con, u["id"], t["id"], line)
        return {"ok": True}

    def drop_links(self, con, m, team):
        """Links this person made, or could still use to come back to this team, stop working."""
        con.execute("UPDATE links SET used=? WHERE used IS NULL AND (by=? OR (email=? AND team=?))", (time.time(), m["user"], m["email"], team["id"]))

    def person_remove(self, req, b):
        with db.change(self.path) as con:
            u, c, m = self.under(con, req, b)
            for table in ("members", "family"):
                con.execute(f"DELETE FROM {table} WHERE user=? AND team=?", (m["user"], c["team"]["id"]))
            con.execute("DELETE FROM sessions WHERE user=?", (m["user"],))
            self.drop_links(con, m, c["team"])
            db.note(con, u["id"], c["team"]["id"], f"Removed {m['name']}")
        return {"ok": True}

    def person_reset(self, req, b):
        """A one-time link to set a new password. A head coach can't use it to reach into another team."""
        with db.change(self.path) as con:
            u, c, m = self.under(con, req, b)
            if not u["super"] and con.execute("SELECT 1 FROM members WHERE user=? AND team<>?", (m["user"], c["team"]["id"])).fetchone():
                raise Problem(403, "This person is on another team too, so only the superadmin can reset their password.")
            tok = self.make_link(con, "reset", m["email"], m["name"], by=u["id"], days=1)
            db.note(con, u["id"], c["team"]["id"], f"Made a password link for {m['name']}")
        return {"path": f"/#join={tok}"}

    def family(self, req, b):
        """A player says which parents may follow them, and can end it any time."""
        with db.change(self.path) as con:
            u = self.person(con, req)
            c = self.ctx(con, u, b.get("team"))
            if c["role"] != "player" or not c["pids"]:
                raise Problem(403, "Only the player decides this.")
            key = (b.get("user"), c["team"]["id"], c["pids"][0])
            who = con.execute("SELECT u.name FROM family f JOIN users u ON u.id=f.user WHERE f.user=? AND f.team=? AND f.pid=?", key).fetchone()
            if not who:
                raise Problem(404, "That request is no longer there.")
            yes = b.get("ok") is True
            con.execute("UPDATE family SET ok=? WHERE user=? AND team=? AND pid=?", (time.time() if yes else None, *key))
            db.note(con, u["id"], c["team"]["id"], f"{'Allowed' if yes else 'Ended'} parent access for {who['name']}")
        return {"ok": True}

    # Team data

    def state(self, req, q):
        team = number(q, "team")
        with db.opened(self.path) as con:
            u = self.person(con, req)
            c = self.ctx(con, u, team)
            t, season = c["team"], number(q, "season") or c["team"]["season"]
            if season != t["season"] and not (rules.staff(c["role"]) and con.execute("SELECT 1 FROM seasons WHERE id=? AND team=?", (season, team)).fetchone()):
                raise Problem(404, "There is no such season.")
            if q.get("as"):
                if rules.rank(c["role"]) < rules.rank("admin") or q["as"] not in ("player", "parent"):
                    raise Problem(403, "Only the head coach can preview.")
                c = {**c, "role": q["as"], "pids": [q.get("pid", "")], "uid": -1}
            fam = con.execute("SELECT user, ok IS NOT NULL FROM family WHERE team=? AND pid=? ORDER BY user", (team, c["pids"][0])).fetchall() if c["role"] == "player" and c["pids"] else []
            who = json.dumps([c["role"], c["pids"], c["off"], t["level"], t["season"], [list(f) for f in fam]])
            if q.get("since") == str(t["seq"]):
                return {"same": True, "who": who}
            if c["role"] == "superadmin" and not q.get("since"):
                day = time.time() - 43200
                if not con.execute("SELECT 1 FROM log WHERE team=? AND user=? AND what='Opened the team\u2019s records' AND at>?", (team, u["id"], day)).fetchone():
                    db.note(con, u["id"], team, "Opened the team\u2019s records")
            return {"seq": t["seq"], "who": who, "season": season, "readonly": season != t["season"], "records": rules.view(db.records(con, season), c)}

    def sync(self, req, b):
        """Save changes one record at a time. A record someone else changed first is refused, never overwritten."""
        ops = b.get("ops")
        if not isinstance(ops, list) or len(ops) > 2000:
            raise Problem(400, "Too many changes at once.")
        done, gone = [], []
        with db.change(self.path) as con:
            u = self.person(con, req)
            c = self.ctx(con, u, b.get("team"))
            t = c["team"]
            if b.get("season") != t["season"]:
                raise Problem(409, "That season is finished, so it can't be changed.")
            count = con.execute("SELECT COUNT(*) FROM records WHERE season=?", (t["season"],)).fetchone()[0]
            before = t["seq"]
            for op in ops:
                try:
                    k, rid = op["k"], op["id"]
                    if not isinstance(k, str) or not isinstance(rid, str) or not rules.SAFE.match(rid):
                        raise ValueError("bad id")
                    row = con.execute("SELECT * FROM records WHERE season=? AND k=? AND id=?", (t["season"], k, rid)).fetchone()
                    old = json.loads(row["d"]) if row and row["d"] is not None else None
                    d = op.get("d")
                    if d is not None and len(json.dumps(d)) > 300_000:
                        raise ValueError("That is too large to save.")
                    d = rules.write(c, k, rid, old, d, row["by"] if row else None)
                    if (row["v"] if old is not None else 0) != op.get("v", 0):
                        done.append({"k": k, "id": rid, "no": "changed"})
                        continue
                    if old is None:
                        count += 1
                        if d is None:
                            done.append({"k": k, "id": rid, "v": 0})
                            continue
                        if count > 20000:
                            raise ValueError("This season is full.")
                        if k in ("feedback", "posts"):
                            d = {**d, "by": u["name"], "at": time.strftime("%Y-%m-%d")}
                    elif d is None and k != "feedback":
                        gone.append(d_name(old))
                    elif k == "posts":
                        d = {**d, **{x: old[x] for x in ("by", "at") if x in old}}
                    v = db.put(con, t["season"], k, rid, d, u["id"])
                    done.append({"k": k, "id": rid, "v": v if d is not None else 0})
                except rules.Denied as e:
                    done.append({"k": op.get("k"), "id": op.get("id"), "no": "denied", "say": str(e)})
                except (ValueError, KeyError, TypeError, AttributeError) as e:
                    done.append({"k": op.get("k") if isinstance(op, dict) else None, "id": op.get("id") if isinstance(op, dict) else None, "no": "bad", "say": str(e)[:120]})
            saved = any("v" in d for d in done)
            if saved:
                con.execute("UPDATE teams SET seq=seq+1 WHERE id=?", (t["id"],))
                for x in done:
                    if x.get("k") == "one" and x.get("id") == "team" and "v" in x:
                        name = json.loads(con.execute("SELECT d FROM records WHERE season=? AND k='one' AND id='team'", (t["season"],)).fetchone()["d"] or '""')
                        con.execute("UPDATE teams SET name=? WHERE id=?", (str(name)[:80] or t["name"], t["id"]))
            if gone:
                db.note(con, u["id"], t["id"], f"Deleted {', '.join(gone[:5])}{f' and {len(gone) - 5} more' if len(gone) > 5 else ''}")
            if b.get("why") == "import" and saved and rules.rank(c["role"]) >= rules.rank("admin"):
                db.note(con, u["id"], t["id"], f"Imported {sum('v' in d for d in done)} records")
        return {"before": before, "seq": before + (1 if saved else 0), "done": done}

    def export(self, req, q):
        with db.change(self.path) as con:
            u = self.person(con, req)
            c = self.head(con, u, number(q, "team"))
            t = c["team"]
            seasons = [{"name": s["name"], "current": s["id"] == t["season"], "records": [{"k": r["k"], "id": r["id"], "d": r["d"]} for r in db.records(con, s["id"])]}
                       for s in con.execute("SELECT * FROM seasons WHERE team=? ORDER BY id", (t["id"],)).fetchall()]
            db.note(con, u["id"], t["id"], "Exported everything")
            return {"format": "touchline-export", "version": 1, "team": t["name"], "made": time.strftime("%Y-%m-%d"), "seasons": seasons}

    def season_new(self, req, b):
        name, recs = text(b, "name", 40), b.get("records")
        if not name or not isinstance(recs, list) or len(recs) > 5000:
            raise Problem(400, "Give the new season a name.")
        with db.change(self.path) as con:
            u = self.person(con, req)
            c = self.head(con, u, b.get("team"))
            t = c["team"]
            if con.execute("SELECT 1 FROM seasons WHERE team=? AND name=?", (t["id"], name)).fetchone():
                raise Problem(400, "There is already a season with that name.")
            if b.get("season") != t["season"]:
                raise Problem(409, "Someone already started a new season. Reload the page.")
            sid = con.execute("INSERT INTO seasons(team,name,created) VALUES(?,?,?)", (t["id"], name, time.time())).lastrowid
            try:
                for r in recs:
                    if not rules.SAFE.match(r["id"]):
                        raise ValueError("bad id")
                    db.put(con, sid, r["k"], r["id"], rules.write(c, r["k"], r["id"], None, r["d"], None), u["id"])
            except (ValueError, KeyError, TypeError) as e:
                raise Problem(400, "Something in the season couldn't be copied, so nothing was changed.") from e
            con.execute("UPDATE teams SET season=?, seq=seq+1 WHERE id=?", (sid, t["id"]))
            db.note(con, u["id"], t["id"], f"Started the season {name}")
        return {"season": sid}

    def season_delete(self, req, b):
        with db.change(self.path) as con:
            u = self.person(con, req)
            c = self.head(con, u, b.get("team"))
            s = con.execute("SELECT * FROM seasons WHERE id=? AND team=?", (b.get("season"), c["team"]["id"])).fetchone()
            if not s or s["id"] == c["team"]["season"]:
                raise Problem(400, "Only a finished season can be deleted.")
            con.execute("DELETE FROM seasons WHERE id=?", (s["id"],))
            db.note(con, u["id"], c["team"]["id"], f"Deleted the season {s['name']}")
        return {"ok": True}

    # The superadmin's own screens

    def team_new(self, req, b):
        name, season = text(b, "name", 80), text(b, "season", 40)
        if not name or not season:
            raise Problem(400, "Add the team's name and its season.")
        with db.change(self.path) as con:
            u = self.boss(con, req)
            level = b.get("level") if b.get("level") in LEVELS else "college"
            tid = con.execute("INSERT INTO teams(name,level,created) VALUES(?,?,?)", (name, level, time.time())).lastrowid
            sid = con.execute("INSERT INTO seasons(team,name,created) VALUES(?,?,?)", (tid, season, time.time())).lastrowid
            con.execute("UPDATE teams SET season=? WHERE id=?", (sid, tid))
            db.put(con, sid, "one", "team", name, u["id"])
            db.note(con, u["id"], tid, f"Made the team {name}")
        return {"team": tid, "season": sid}

    def team_level(self, req, b):
        with db.change(self.path) as con:
            u = self.boss(con, req)
            c = self.ctx(con, u, b.get("team"))
            if b.get("level") not in LEVELS:
                raise Problem(400, "Choose a level.")
            con.execute("UPDATE teams SET level=? WHERE id=?", (b["level"], c["team"]["id"]))
            db.note(con, u["id"], c["team"]["id"], f"Changed the level to {b['level']}")
        return {"ok": True}

    def team_delete(self, req, b):
        with db.change(self.path) as con:
            u = self.boss(con, req)
            c = self.ctx(con, u, b.get("team"))
            if text(b, "name", 80) != c["team"]["name"]:
                raise Problem(400, "Type the team's name exactly to delete it.")
            con.execute("DELETE FROM teams WHERE id=?", (c["team"]["id"],))
            db.note(con, u["id"], None, f"Deleted the team {c['team']['name']}")
        return {"ok": True}

    def log(self, req, q):
        with db.opened(self.path) as con:
            u = self.person(con, req)
            t = self.head(con, u, number(q, "team"))["team"]
            rows = con.execute("SELECT * FROM log WHERE team=? OR (team IS NULL AND (?=1 OR user IN (SELECT user FROM members WHERE team=?) AND what LIKE 'Signed in%')) ORDER BY id DESC LIMIT 300",
                               (t["id"], int(u["super"]), t["id"]))
            return {"log": [{"at": r["at"], "who": r["who"], "what": r["what"]} for r in rows]}

    def seen(self, req, b):
        screen = text(b, "screen", 24)
        with db.change(self.path) as con:
            u = self.person(con, req)
            c = self.ctx(con, u, b.get("team"))
            if SCREEN.match(screen):
                con.execute("INSERT INTO usage VALUES(?,?,?,1) ON CONFLICT(week,role,screen) DO UPDATE SET n=n+1", (time.strftime("%G-W%V"), c["role"], screen))
        return {"ok": True}

    def usage(self, req, q):
        with db.opened(self.path) as con:
            self.boss(con, req)
            return {"usage": [dict(r) for r in con.execute("SELECT * FROM usage ORDER BY week DESC, n DESC LIMIT 2000")]}


def d_name(d) -> str:
    return str((d.get("name") or d.get("title") or d.get("item") or "a record") if isinstance(d, dict) else "a setting")[:60]


def text(b, key, most) -> str:
    v = b.get(key)
    return v.strip()[:most] if isinstance(v, str) else ""


def number(q, key) -> int:
    v = q.get(key) or ""
    return int(v) if v.isdigit() and len(v) < 12 else 0


def device(agent: str) -> str:
    kind = next((n for k, n in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Mac OS", "Mac"), ("Windows", "Windows"), ("Linux", "Linux")) if k in agent), "Device")
    app = next((n for k, n in (("Edg", "Edge"), ("Firefox", "Firefox"), ("Chrome", "Chrome"), ("Safari", "Safari")) if k in agent), "browser")
    return f"{app} on {kind}"


GETS = ("me", "people", "state", "export", "log", "usage")
POSTS = ("login", "logout", "password", "devices_out", "two_step_start", "two_step_confirm", "link_look", "link_use", "invite", "invite_cancel", "person_change",
         "person_remove", "person_reset", "family", "sync", "season_new", "season_delete", "team_new", "team_level", "team_delete", "seen")


def build(data: Path, public: str = "", hosts: tuple = ()) -> Starlette:
    site = Site(data, public)
    names = ["localhost", "127.0.0.1", *hosts, *([urlparse(site.public).hostname] if site.public else [])]

    def facts(request) -> dict:
        # The server only listens on this computer, so these headers come from Cloudflare's tunnel, not from a stranger.
        return {"cookie": request.cookies.get(COOKIE), "agent": request.headers.get("user-agent", "")[:300],
                "ip": request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "")}

    async def call(request):
        name = request.path_params["name"]
        post = request.method == "POST"
        try:
            if name not in (POSTS if post else GETS):
                raise Problem(404, "Not found.")
            if post:
                origin = request.headers.get("origin")
                if request.headers.get("x-touchline") != "1" or (origin and urlparse(origin).netloc != request.headers.get("host")):
                    raise Problem(403, "That didn't come from Touchline.")
                if int(request.headers.get("content-length") or 0) > MOST:
                    raise Problem(413, "That is too large.")
                raw = b""
                async for part in request.stream():
                    raw += part
                    if len(raw) > MOST:
                        raise Problem(413, "That is too large.")
                try:
                    given = json.loads(raw or b"{}", parse_constant=lambda _: 1 / 0)
                except (ValueError, ZeroDivisionError, RecursionError):
                    raise Problem(400, "That request couldn't be read.") from None
                if not isinstance(given, dict):
                    raise Problem(400, "That request couldn't be read.")
            else:
                given = dict(request.query_params)
            try:
                out = await run_in_threadpool(getattr(site, name), facts(request), given)
            except (OverflowError, sqlite3.InterfaceError, sqlite3.ProgrammingError):
                raise Problem(400, "That request couldn't be read.") from None
        except Problem as p:
            return JSONResponse(p.body, p.status)
        body, tok = out if isinstance(out, tuple) else (out, None)
        res = JSONResponse(body)
        if tok is not None:
            secure = request.headers.get("x-forwarded-proto") == "https"
            if tok:
                res.set_cookie(COOKIE, tok, max_age=SESSION, httponly=True, secure=secure, samesite="strict", path="/")
            else:
                res.delete_cookie(COOKIE, path="/")
        return res

    async def home(request):
        return FileResponse(ROOT / "server" / "web" / "index.html")

    async def health(request):
        return JSONResponse({"app": "touchline"})

    app = Starlette(routes=[
        Route("/", home), Route("/healthz", health), Route("/api/{name}", call, methods=["GET", "POST"]),
        # Only these two folders are ever served. private/ and the database are not under them.
        Mount("/js", StaticFiles(directory=ROOT / "js")), Mount("/css", StaticFiles(directory=ROOT / "css")),
    ], middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=names, www_redirect=False), Middleware(Headers)])
    app.state.site = site
    return app


class Headers:
    """The same safety headers on every answer."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def out(message):
            if message["type"] == "http.response.start":
                store = b"no-store" if scope["path"].startswith("/api/") else b"no-cache"
                message["headers"] = [*message["headers"], (b"content-security-policy", CSP.encode()), (b"x-content-type-options", b"nosniff"),
                                      (b"referrer-policy", b"no-referrer"), (b"x-robots-tag", b"noindex, nofollow"), (b"cache-control", store),
                                      (b"strict-transport-security", b"max-age=31536000")]
            await send(message)
        await self.app(scope, receive, out)


def data_dir() -> Path:
    return Path(os.environ.get("TOUCHLINE_DATA") or Path.home() / ".local/share/touchline")
