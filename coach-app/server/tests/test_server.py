"""Every level, everything it may do, and what it must be refused."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from touchline import auth, db, rules
from touchline.__main__ import main
from touchline.app import ROOT, build

PW = "green field lamps"
ROSTER = [{"id": "p1", "name": "Ada Moss", "num": 1, "pos": "GK", "year": "Sr", "status": "Out", "back": "", "note": "COACHNOTE", "private": "HEADONLY", "aid": 40},
          {"id": "p2", "name": "Bea Lund", "num": 2, "pos": "DEF", "year": "Fr", "status": "Limited", "note": "OTHERNOTE", "private": "", "aid": 10}]
RECS = [("players", p) for p in ROSTER] + [
    ("events", {"id": "e1", "type": "Match", "title": "vs Hill", "date": "2026-09-01", "note": "EVENTNOTE", "att": {"p1": "Present", "p2": "Absent"}}),
    ("events", {"id": "e2", "type": "Practice", "title": "Press", "date": "2026-09-02"}),
    ("plans", {"id": "s1", "title": "Shared", "shared": True, "blocks": [{"play": "b1", "min": 5}]}), ("plans", {"id": "s2", "title": "HIDDENPLAN", "blocks": []}),
    ("boards", {"id": "b1", "name": "In a shared session", "gear": [], "extra": [], "frames": []}), ("boards", {"id": "b2", "name": "HIDDENBOARD", "gear": [], "extra": [], "frames": []}),
    ("gear", {"id": "g1", "item": "Vest", "holder": "p1", "cond": "Worn"}), ("gear", {"id": "g2", "item": "OTHERVEST", "holder": "p2"}),
    ("recruits", {"id": "r1", "name": "RECRUIT", "stage": "Watching", "log": []}), ("opps", {"id": "o1", "name": "HIDDENOPP"}), ("opps", {"id": "o2", "name": "Hill", "shared": True}),
    ("staff", {"id": "t1", "name": "STAFFER"}), ("trips", {"id": "x1", "title": "Away", "party": ["p1"], "budget": 900}), ("trips", {"id": "x2", "title": "OTHERTRIP", "party": ["p2"]}),
    ("posts", {"id": "n1", "to": "players", "title": "FORPLAYERS"}), ("posts", {"id": "n2", "to": "parents", "title": "FORPARENTS"}), ("posts", {"id": "n3", "to": "staff", "title": "FORSTAFF"})]
ONES = {"lineup": {"shape": "4-1-3-2", "primary": "4-1-3-2", "slots": {"4-1-3-2": [["p1", ""]]}}, "aidBudget": 77777, "profile": {"name": "HEADNAME", "conference": "Hill", "source": "SOURCE"}}


class Someone:
    """A browser of their own."""

    def __init__(self, app, tok=None, email=None, code=False):
        self.c = TestClient(app, base_url="http://localhost", headers={"x-touchline": "1"})
        self.email, self.key = email, None
        if tok:
            self.ok("link_use", token=tok, name=email.split("@")[0], password=PW)
        if code:
            self.two_step()

    def post(self, name, /, **b):
        return self.c.post(f"/api/{name}", json=b)

    def ok(self, name, /, **b):
        r = self.post(name, **b)
        assert r.status_code == 200, (name, r.status_code, r.text)
        return r.json()

    def get(self, name, /, **q):
        return self.c.get(f"/api/{name}", params=q)

    def two_step(self):
        self.key = self.ok("two_step_start", password=PW)["key"]
        return self.ok("two_step_confirm", code=auth.code_at(self.key, int(time.time() // 30)))["codes"]

    def records(self, team, **q):
        r = self.get("state", team=team, **q)
        assert r.status_code == 200, r.text
        return {(x["k"], x["id"]): x for x in r.json()["records"]}

    def save(self, w, *ops):
        r = self.ok("sync", team=w.team, season=w.season, ops=[{"k": k, "id": i, "v": v, "d": d} for k, i, v, d in ops])
        return [d.get("no") or "ok" for d in r["done"]]


class World:
    def __init__(self, tmp):
        self.app = build(tmp)
        self.site, self.path = self.app.state.site, tmp / "touchline.db"
        self.owner = Someone(self.app, self.link("owner", "owner@x.test"), "owner@x.test", code=True)
        t = self.owner.ok("team_new", name="Hawks", season="2026")
        self.team, self.season = t["team"], t["season"]
        self.head = self.join("head@x.test", "admin", self.owner, code=True)
        got = self.head.save(self, *[(k, d["id"], 0, d) for k, d in RECS], *[("one", k, 0, d) for k, d in ONES.items()])
        assert set(got) == {"ok"}, got
        self.coach = self.join("coach@x.test", "assistant", self.head)
        self.player = self.join("ada@x.test", "player", self.head, ["p1"])
        self.parent = self.join("mum@x.test", "parent", self.head, ["p1"])

    def link(self, kind, email, **k):
        with db.change(self.path) as con:
            return self.site.make_link(con, kind, email, "X", **k)

    def join(self, email, role, by, pids=(), code=False):
        path = by.ok("invite", team=self.team, email=email, name=email, role=role, pids=list(pids))["path"]
        return Someone(self.app, path.split("=")[1], email, code)

    def id(self, who):
        return who.get("me").json()["id"]

    def approve(self):
        self.player.ok("family", team=self.team, user=self.id(self.parent), ok=True)


@pytest.fixture(scope="module")
def fast():
    auth.SCRYPT["n"], old = 2**4, auth.SCRYPT["n"]
    auth._NOBODY = auth.hash_password("nobody")
    yield
    auth.SCRYPT["n"] = old


@pytest.fixture
def w(tmp_path, fast):
    return World(tmp_path)


def test_each_level_is_sent_only_its_own_things(w):
    w.approve()
    text = lambda who: json.dumps(list(who.records(w.team).values()))
    head, coach, player, parent = map(text, (w.head, w.coach, w.player, w.parent))
    for secret in ("COACHNOTE", "HEADONLY", "77777", "RECRUIT", "HIDDENOPP", "STAFFER", "HIDDENPLAN", "FORSTAFF"):
        assert secret in head
        assert secret not in player and secret not in parent, secret
    assert "HEADONLY" not in coach and "77777" not in coach and '"aid"' not in coach and "COACHNOTE" in coach
    for secret in ("OTHERNOTE", "OTHERVEST", "OTHERTRIP", "HIDDENBOARD", "EVENTNOTE", "Limited", "Absent", "HEADNAME", "SOURCE", "FORPARENTS", "900", "Worn"):
        assert secret not in player, secret
    for shown in ("Vest", "Shared", "In a shared session", "FORPLAYERS", "Present", '"Out"', "Hill"):
        assert shown in player, shown
    for secret in ("Vest", "Shared", "session", "FORPLAYERS", "Present", '"Out"', "Practice", "slots"):
        assert secret not in parent, secret
    assert "FORPARENTS" in parent and "vs Hill" in parent and "Ada Moss" in parent
    assert ("one", "lineup") not in w.player.records(w.team)


def test_a_parent_sees_nothing_until_the_player_agrees(w):
    assert set(w.parent.records(w.team)) == {("one", "team")}
    assert w.head.post("family", team=w.team, user=w.id(w.parent), ok=True).status_code == 403
    assert w.parent.post("family", team=w.team, user=w.id(w.parent), ok=True).status_code == 403
    w.approve()
    assert ("events", "e1") in w.parent.records(w.team)
    w.player.ok("family", team=w.team, user=w.id(w.parent), ok=False)
    assert set(w.parent.records(w.team)) == {("one", "team")}


def test_players_and_parents_cannot_change_anything(w):
    w.approve()
    for who in (w.player, w.parent):
        for k, d in RECS:
            assert who.save(w, (k, d["id"], 1, d), (k, d["id"], 1, None), (k, "new1", 0, {**d, "id": "new1"})) == ["denied"] * 3, k
        assert who.save(w, *[("one", k, 1, d) for k, d in ONES.items()]) == ["denied"] * 3
        assert who.save(w, ("feedback", "f" + str(w.id(who)), 0, {"id": "f" + str(w.id(who)), "text": "hi"})) == ["ok"]
    assert len([k for k in w.player.records(w.team) if k[0] == "feedback"]) == 1


def test_an_assistant_runs_the_team_but_not_the_head_coachs_things(w):
    p = {**ROSTER[0], "note": "new", "aid": 99, "private": "x"}
    assert w.coach.save(w, ("players", "p1", 1, p), ("events", "e2", 1, None), ("one", "lineup", 1, ONES["lineup"])) == ["ok"] * 3
    now = w.head.records(w.team)[("players", "p1")]["d"]
    assert (now["note"], now["aid"], now["private"]) == ("new", 40, "HEADONLY")
    r = {"id": "r1", "name": "RECRUIT", "stage": "Watching", "log": []}
    assert w.coach.save(w, ("recruits", "r1", 1, {**r, "stage": "Committed"}), ("recruits", "r1", 1, None), ("recruits", "r9", 0, {**r, "id": "r9"}), ("staff", "t1", 1, None),
                        ("one", "aidBudget", 1, 5), ("one", "profile", 1, {}), ("one", "team", 1, "Mine")) == ["denied"] * 7
    assert w.coach.save(w, ("recruits", "r1", 1, {**r, "log": [{"how": "Call"}]})) == ["ok"]
    assert w.coach.save(w, ("recruits", "r1", 2, r)) == ["denied"], "a logged contact can't be taken out"
    for name in ("people", "log", "export"):
        assert w.coach.get(name, team=w.team).status_code == 403


def test_the_head_coach_can_switch_areas_off(w):
    w.head.ok("person_change", team=w.team, user=w.id(w.coach), off=["recruiting", "practice", "nonsense"])
    kinds = {k for k, _ in w.coach.records(w.team)}
    assert not kinds & {"recruits", "plans", "boards"} and "opps" in kinds
    assert w.coach.save(w, ("plans", "s2", 1, None)) == ["denied"]


def test_nobody_reaches_another_team(w):
    other = w.owner.ok("team_new", name="Owls", season="2026")
    for who in (w.head, w.coach, w.player, w.parent):
        assert who.get("state", team=other["team"]).status_code == 404
        assert who.post("sync", team=other["team"], season=other["season"], ops=[]).status_code == 404
    assert w.head.get("people", team=other["team"]).status_code == 404
    assert w.head.get("state", team=w.team, season=other["season"]).status_code == 404
    assert w.head.post("invite", team=other["team"], email="a@b.test", name="A", role="assistant").status_code == 404
    assert w.head.post("person_change", team=w.team, user=w.id(w.owner), stopped=True).status_code == 404


def test_no_one_gives_or_changes_access_at_their_own_level_or_above(w):
    two = w.join("two@x.test", "admin", w.owner, code=True)
    invite = lambda who, role: who.post("invite", team=w.team, email="n@x.test", name="N", role=role, pids=["p1"]).status_code
    assert invite(w.head, "admin") == 403 and invite(w.head, "superadmin") == 400 and invite(w.owner, "superadmin") == 400
    for who in (w.coach, w.player, w.parent):
        assert invite(who, "parent") == 403
    for name, more in (("person_change", {"stopped": True}), ("person_change", {"role": "player", "pids": ["p1"]}), ("person_remove", {}), ("person_reset", {})):
        assert w.head.post(name, team=w.team, user=w.id(two), **more).status_code == 403, name
        assert w.head.post(name, team=w.team, user=w.id(w.head), **more).status_code == 403, name
        assert w.coach.post(name, team=w.team, user=w.id(w.player), **more).status_code == 403, name
    assert w.head.post("person_change", team=w.team, user=w.id(w.coach), role="admin").status_code == 403
    for name in ("team_new", "team_level", "team_delete"):
        assert w.head.post(name, team=w.team, name="Hawks", season="1", level="d1").status_code == 403
    assert w.head.get("usage").status_code == 403


def test_turning_someone_off_or_removing_them_works_at_once(w):
    w.head.ok("person_change", team=w.team, user=w.id(w.coach), stopped=True)
    assert w.coach.get("me").status_code == 401
    w.coach.ok("login", email=w.coach.email, password=PW)
    assert w.coach.get("me").json()["teams"] == [] and w.coach.get("state", team=w.team).status_code == 404
    w.head.ok("person_remove", team=w.team, user=w.id(w.player))
    assert w.player.get("state", team=w.team).status_code == 401


def test_links_from_someone_who_lost_access_stop_working(w):
    path = w.head.ok("invite", team=w.team, email="late@x.test", name="L", role="assistant")["path"]
    w.owner.ok("person_remove", team=w.team, user=w.id(w.head))
    assert Someone(w.app).post("link_look", token=path.split("=")[1]).status_code == 404


def test_invitations_work_once_and_can_be_cancelled(w):
    tok = w.head.ok("invite", team=w.team, email="n@x.test", name="N", role="assistant")["path"].split("=")[1]
    s = Someone(w.app)
    assert s.ok("link_look", token=tok)["role"] == "assistant"
    assert s.post("link_use", token=tok, name="N", password="short").status_code == 400
    s.ok("link_use", token=tok, name="N", password=PW)
    assert s.post("link_use", token=tok, name="N", password=PW).status_code == 404
    tok = w.head.ok("invite", team=w.team, email="m@x.test", name="M", role="assistant")["path"].split("=")[1]
    w.head.ok("invite_cancel", team=w.team, id=w.head.get("people", team=w.team).json()["waiting"][0]["id"])
    assert s.post("link_look", token=tok).status_code == 404
    old = w.link("owner", "z@x.test", days=-1)
    assert s.post("link_look", token=old).status_code == 404
    assert w.head.post("invite", team=w.team, email="q@x.test", name="Q", role="player", pids=["nope"]).status_code == 400


def test_an_invitation_never_replaces_an_existing_password(w):
    team = w.owner.ok("team_new", name="Owls", season="2026")["team"]
    tok = w.owner.ok("invite", team=team, email=w.coach.email, name="C", role="assistant")["path"].split("=")[1]
    s = Someone(w.app)
    assert s.post("link_use", token=tok, password="a different password").status_code == 400
    s.ok("link_use", token=tok, password=PW)
    assert len(s.get("me").json()["teams"]) == 2
    assert w.head.post("person_reset", team=w.team, user=w.id(w.coach)).status_code == 403, "would reach into another team"


def test_password_links(w):
    tok = w.head.ok("person_reset", team=w.team, user=w.id(w.player))["path"].split("=")[1]
    s = Someone(w.app)
    s.ok("link_use", token=tok, password="brand new words")
    assert w.player.get("me").status_code == 401 and s.get("me").status_code == 401
    assert s.post("login", email=w.player.email, password=PW).status_code == 401
    s.ok("login", email=w.player.email, password="brand new words")


def test_two_step_is_required_for_whoever_manages_people(w):
    tok = w.owner.ok("invite", team=w.team, email="new@x.test", name="N", role="admin")["path"].split("=")[1]
    s = Someone(w.app, tok, "new@x.test")
    me = s.get("me").json()
    assert me["need"] == "two-step" and me["teams"] == []
    assert s.get("state", team=w.team).status_code == 403
    codes = s.two_step()
    assert s.get("state", team=w.team).status_code == 200
    out = Someone(w.app)
    r = out.post("login", email="new@x.test", password=PW)
    assert r.status_code == 401 and r.json()["need"] == "code"
    now = auth.code_at(s.key, int(time.time() // 30))
    assert out.post("login", email="new@x.test", password=PW, code=now).status_code == 401, "a code works once"
    out.ok("login", email="new@x.test", password=PW, code=codes[0])
    assert out.post("login", email="new@x.test", password=PW, code=codes[0]).status_code == 401


def test_guessing_is_slowed_without_locking_the_real_person_out(w):
    bad = Someone(w.app)
    bad.c.headers["cf-connecting-ip"] = "203.0.113.9"
    got = [bad.post("login", email=w.coach.email, password="wrong password").status_code for _ in range(9)]
    assert got == [401] * 8 + [429]
    assert bad.post("login", email=w.coach.email, password=PW).status_code == 429
    Someone(w.app).ok("login", email=w.coach.email, password=PW)


def test_two_people_cannot_overwrite_each_other(w):
    e = RECS[2][1]
    assert w.head.save(w, ("events", "e1", 1, {**e, "title": "A"})) == ["ok"]
    assert w.coach.save(w, ("events", "e1", 1, {**e, "title": "B"})) == ["changed"]
    assert w.head.records(w.team)[("events", "e1")]["d"]["title"] == "A"


def test_undoing_a_delete_puts_it_back_in_place(w):
    e = RECS[2][1]
    assert w.head.save(w, ("events", "e1", 1, None)) == ["ok"] and ("events", "e1") not in w.head.records(w.team)
    assert w.head.save(w, ("events", "e1", 0, e)) == ["ok"]
    assert [i for k, i in w.head.records(w.team) if k == "events"] == ["e1", "e2"]


def test_only_well_formed_records_are_kept(w):
    bad = {"id": "b9", "gear": [], "extra": [], "frames": [{"pos": {"h1\"><script>": [1, 2]}}]}
    assert w.head.save(w, ("boards", "b9", 0, bad), ("boards", "b9", 0, {**bad, "frames": [{"pos": {"h1": ["<", 2]}}]}), ("boards", "b9", 0, {**bad, "frames": [], "extra": [{"id": "a b", "side": "h"}]}),
                       ("nonsense", "a", 0, {"id": "a"}), ("players", "../x", 0, {"id": "../x"}), ("players", "a", 0, {"id": "b"}), ("one", "team", 1, {}), (["x"], "a", 0, {})) == ["bad"] * 8
    for odd in (b"[]", b"{", b'{"team":NaN}', b'{"team":' + b"9" * 40 + b"}"):
        assert w.head.c.post("/api/sync", content=odd).status_code in (400, 404)
    assert w.head.get("state", team="x").status_code == 404


def test_every_sample_drawing_passes(w):
    js = "import('./js/seed.js').then(async m => { const { demoState, exampleSet } = await import('./js/importer.js'); const { flatten } = await import('./js/sync.js'); const x = exampleSet(); console.log(JSON.stringify([...flatten(demoState()), ...x.boards.map(d => ({k:'boards',id:d.id,d})), ...x.plans.map(d => ({k:'plans',id:d.id,d}))])); })"
    recs = json.loads(subprocess.run(["node", "--input-type=module", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    t = w.owner.ok("team_new", name="Demo", season="Now", level="d1")
    done = w.owner.ok("sync", team=t["team"], season=t["season"], ops=[{**r, "v": 1 if r["id"] == "team" else 0} for r in recs if r.get("d") is not None])["done"]
    assert len(done) > 80 and [d for d in done if "no" in d] == []


def test_seasons_are_kept_and_finished_ones_are_read_only(w):
    r = w.head.ok("season_new", team=w.team, season=w.season, name="2027", records=[{"k": "players", "id": "p2", "d": ROSTER[1]}])
    assert set(w.head.records(w.team)) == {("players", "p2")}
    assert ("events", "e1") in w.head.records(w.team, season=w.season)
    assert w.head.post("sync", team=w.team, season=w.season, ops=[]).status_code == 409
    assert w.player.get("state", team=w.team).status_code == 404, "left the roster, so no access"
    assert w.head.post("season_delete", team=w.team, season=r["season"]).status_code == 400
    assert w.coach.post("season_delete", team=w.team, season=w.season).status_code == 403
    w.head.ok("season_delete", team=w.team, season=w.season)
    with db.opened(w.path) as con:
        assert con.execute("SELECT COUNT(*) FROM records WHERE season=?", (w.season,)).fetchone()[0] == 0


def test_the_preview_is_the_same_as_the_real_thing(w):
    w.approve()
    for role, who in (("player", w.player), ("parent", w.parent)):
        assert w.head.records(w.team, **{"as": role, "pid": "p1"}) == who.records(w.team)
    assert w.coach.get("state", team=w.team, **{"as": "player", "pid": "p2"}).status_code == 403


def test_the_door_is_shut_to_strangers_and_other_sites(w):
    s = Someone(w.app)
    for name in ("me", "state", "people", "export", "log", "usage"):
        assert s.get(name, team=w.team).status_code == 401
    assert w.head.c.post("/api/sync", json={}, headers={"x-touchline": ""}).status_code == 403
    assert w.head.c.post("/api/sync", json={}, headers={"origin": "https://evil.test"}).status_code == 403
    assert w.head.c.get("/healthz", headers={"host": "evil.test"}).status_code == 400
    for path in ("/private/program.js", "/js/../private/program.js", "/js/%2e%2e/private/program.js", "/server/touchline/app.py", "/touchline.db", "/api/person", "/api/__init__", "/api/ctx"):
        assert w.head.c.get(path).status_code == 404, path
    r = s.c.post("/api/login", json={"email": w.player.email, "password": PW}, headers={"x-forwarded-proto": "https"})
    c = r.headers["set-cookie"].lower()
    assert "httponly" in c and "secure" in c and "samesite=strict" in c and r.headers["cache-control"] == "no-store"
    assert "script-src 'self';" in s.c.get("/").headers["content-security-policy"]
    assert s.c.post("/api/login", content=b" " * (5 * 1024 * 1024)).status_code == 413


def test_the_log_and_export(w):
    w.head.save(w, ("players", "p2", 1, None))
    out = w.head.get("export", team=w.team).json()
    assert out["seasons"][0]["current"] and any(r["id"] == "p1" for r in out["seasons"][0]["records"])
    lines = [x["what"] for x in w.head.get("log", team=w.team).json()["log"]]
    assert "Deleted Bea Lund" in lines and "Exported everything" in lines and any(x.startswith("Invited") for x in lines)
    w.owner.records(w.team)
    assert any(x["what"].startswith("Opened the team") for x in w.head.get("log", team=w.team).json()["log"])


def test_nothing_secret_is_readable_in_the_database(w):
    raw = b"".join(p.read_bytes() for p in w.path.parent.glob("touchline.db*"))
    assert PW.encode() not in raw and w.head.c.cookies["touchline"].encode() not in raw
    assert w.path.stat().st_mode & 0o077 == 0


def test_backup_and_restore(w, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TOUCHLINE_DATA", str(tmp_path))
    assert main(["backup"]) == 0
    copy = next((tmp_path / "backups").glob("*.db"))
    assert copy.stat().st_mode & 0o077 == 0
    w.head.save(w, ("events", "e1", 1, None))
    assert main(["doctor"]) == 0
    assert main(["restore", str(copy)]) == 0
    assert ("events", "e1") in w.head.records(w.team)
    junk = tmp_path / "junk.db"
    junk.write_text("not a database at all, sorry")
    assert main(["restore", str(junk)]) == 1 and ("events", "e1") in w.head.records(w.team)
    assert main(["reset", "nobody@x.test"]) == 1
    capsys.readouterr()
    assert main(["owner", "second@x.test"]) == 0 and "/#join=" in capsys.readouterr().out


def test_codes_match_the_published_example():
    key = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # RFC 6238, appendix B
    assert [auth.code_at(key, t // 30) for t in (59, 1111111109, 2000000000)] == ["287082", "081804", "279037"]
