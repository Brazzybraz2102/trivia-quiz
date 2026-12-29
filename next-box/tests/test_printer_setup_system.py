"""Set up a printer → "A printer this computer can already print to" (SPEC §14, System printers), and Print from this
device (SPEC §21): the screens on top of the system-printer engine (nextbox/sysprint.py).

GET /admin/printers/system lists the Next Box computer's CUPS queues with what each printer said it has, and the
printers CUPS can see with no queue yet (with the one-time command, for the person to run). It only asks CUPS: it
never runs lpadmin or lp, and it's for staff and Home admins only, never hosted (like discovery). Nothing here
reaches the real CUPS: test_sysprint.FakeCups answers (real-looking Ubuntu output), and conftest's
no_real_print_commands and no_real_printer fail any test that starts lp/lpstat/... or reaches the printer."""
from __future__ import annotations

import dataclasses
import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nextbox import jobs, printer, sysprint
from nextbox.auth import Accounts
from nextbox.printers import Printers
from nextbox.server import create_app

from conftest import rows
from test_friends import befriend, make_site, send_note
from test_sysprint import FakeCups, media_box, mm_pt

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
SENDS_OR_CHANGES = ("lp", "lpr", "lpadmin", "cupsaccept", "cupsenable")


@pytest.fixture
def cups(monkeypatch):
    fake = FakeCups()
    monkeypatch.setattr(sysprint, "_run", fake)
    return fake


@pytest.fixture
def site(ctx, monkeypatch):
    """boss (staff) and ann (an admin) and mike (a plain user) in Home; kim with her own household (its admin)."""
    monkeypatch.setattr(printer, "is_reachable", lambda *a, **k: False)  # /status never knocks on a printer
    ctx = dataclasses.replace(ctx, tasks_factory=None, today=date.today)
    ctx.settings.todoist_token = ""
    a = Accounts(ctx.settings.data_dir)
    a.set_password("boss", "boss password", create=True)
    a.create("ann", "ann password", role="admin")
    a.create("mike", "mike password")
    app = create_app(ctx)

    def login(name):
        c = TestClient(app, base_url="http://testserver")
        assert c.post("/auth/login", json={"username": name, "password": f"{name} password"}).status_code == 200
        return c

    boss = login("boss")
    own = boss.post("/admin/invites", json={"own_household": True}).json()["code"]
    assert TestClient(app, base_url="http://testserver").post(
        "/auth/signup", json={"username": "kim", "password": "kim password", "invite": own, "agree": True}).status_code == 200
    return ctx, {"boss": boss, "ann": login("ann"), "mike": login("mike"), "kim": login("kim")}


def never_sent_or_changed(cups):
    assert not any(c[0] in SENDS_OR_CHANGES for c in cups.calls), cups.calls


# --- the list ----------------------------------------------------------------------------------------
def test_the_list_has_each_printer_with_what_it_said_and_the_ones_that_can_be_added(site, cups):
    ctx, p = site
    r = p["ann"].get("/admin/printers/system")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["why"] == ""
    queues = {q["name"]: q for q in out["queues"]}
    assert list(queues) == ["Brother_QL_1110NWB", "HP_OfficeJet_Pro_9010", "Epson_TM_T20III"]
    brother = queues["Brother_QL_1110NWB"]
    assert (brother["kind"], brother["accepting"], brother["enabled"], brother["why"]) == ("dnssd", True, True, "")
    caps = brother["caps"]
    assert [m["name"] for m in caps["media"]] == ["oe_62x100mm", "oe_29x90mm", "oe_62x29mm", "roll_max_62x1000mm"]
    assert {m["name"]: m["layout"] for m in caps["media"]}["roll_max_62x1000mm"] == "roll"
    assert caps["color"] is False and caps["suggested_media"] == "oe_62x100mm"  # its own default: what's in it
    assert caps["suggested_style"] == "thermal"                                  # black only, labels: black dots
    office = queues["HP_OfficeJet_Pro_9010"]
    assert office["default"] and office["caps"]["suggested_media"] == "Letter"
    assert office["caps"]["suggested_style"] == "color"
    assert "hunter2" not in r.text and "token=abc" not in r.text  # a device address never carries a password
    assert queues["Epson_TM_T20III"]["accepting"] is False        # listed, and the screen says it isn't taking jobs
    # The Canon CUPS can see but has no queue for: the one-time command, for the person to run.
    assert [a["model"] for a in out["can_be_added"]] == ["Canon TS6300 series"]
    assert out["can_be_added"][0]["command"].startswith("lpadmin -p Canon_TS6300_series -E -v ipps://")
    never_sent_or_changed(cups)
    logged = [e for e in rows(ctx.settings.data_dir, "events") if e["action"] == "printer_system"]
    assert [(e["user"], e["kind"], e["detail"]) for e in logged] == [("ann", "audit", {"queues": 3, "addable": 1})]


def test_only_staff_and_home_admins_may_look(site, cups):
    _, p = site
    assert p["boss"].get("/admin/printers/system").status_code == 200
    assert p["mike"].get("/admin/printers/system").status_code == 403       # a plain user: never
    assert p["mike"].get("/admin/printers/system/Brother_QL_1110NWB").status_code == 403
    r = p["kim"].get("/admin/printers/system")  # another household: this computer's printers aren't theirs
    assert r.status_code == 403 and r.json()["detail"] == jobs.PRINT_AWAY
    assert p["kim"].get("/admin/printers/system/Brother_QL_1110NWB").status_code == 403
    calls = len(cups.calls)
    p["mike"].get("/admin/printers/system")
    assert len(cups.calls) == calls  # refused before CUPS is asked


def test_hosted_answers_403_and_never_asks_cups(ctx, cups):
    ctx = dataclasses.replace(ctx, tasks_factory=None)
    ctx.settings.hosted = True
    Accounts(ctx.settings.data_dir).set_password("boss", "boss password", create=True)
    c = TestClient(create_app(ctx), base_url="https://testserver")
    assert c.post("/auth/login", json={"username": "boss", "password": "boss password"}).status_code == 200
    for url in ("/admin/printers/system", "/admin/printers/system?refresh=1", "/admin/printers/system/Brother_QL_1110NWB"):
        r = c.get(url)
        assert r.status_code == 403 and r.json()["detail"] == jobs.NO_NETWORK_HOSTED, url
    r = c.post("/admin/printers", json={"driver": "system", "name": "QL", "queue": "Brother_QL_1110NWB"})
    assert r.status_code == 403
    assert cups.calls == []


def test_check_again_reads_the_sizes_again(site, cups):
    _, p = site
    p["ann"].get("/admin/printers/system")
    asked = sum(c[0] == "lpoptions" for c in cups.calls)
    p["ann"].get("/admin/printers/system")
    assert sum(c[0] == "lpoptions" for c in cups.calls) == asked       # kept for the life of the process
    p["ann"].get("/admin/printers/system?refresh=1")
    assert sum(c[0] == "lpoptions" for c in cups.calls) == 2 * asked   # the roll may have changed


def test_without_cups_it_says_how_to_get_it(site):
    _, p = site  # conftest's no_real_cups: a computer without CUPS
    r = p["ann"].get("/admin/printers/system")
    assert r.status_code == 200 and r.json() == {"queues": [], "can_be_added": [], "why": sysprint.NO_CUPS}
    assert p["ann"].get("/admin/printers/system/Brother_QL_1110NWB").status_code == 503


def test_a_printer_that_wont_say_its_sizes_is_listed_with_why(site, cups, monkeypatch):
    _, p = site
    real = cups.__call__

    def quiet(argv, timeout, data=None):
        if argv[:3] == ["lpoptions", "-p", "Epson_TM_T20III"]:
            return real(["lpoptions", "-p", "Nope", "-l"], timeout)
        return real(argv, timeout, data)
    monkeypatch.setattr(sysprint, "_run", quiet)
    epson = {q["name"]: q for q in p["ann"].get("/admin/printers/system").json()["queues"]}["Epson_TM_T20III"]
    assert epson["caps"] is None and "no printer named Epson_TM_T20III" in epson["why"]


# --- one printer, read again (Edit) ------------------------------------------------------------------
@pytest.mark.parametrize("queue", ["-hevil", ".hidden", "a b", "Brother;rm", "x" * 128, "a'b", "%2e%2e"])
def test_one_printer_validates_its_name_first(site, cups, queue):
    _, p = site
    r = p["ann"].get(f"/admin/printers/system/{queue}")
    assert r.status_code in (400, 404), (queue, r.status_code)
    if r.status_code == 400:
        assert r.json()["detail"] == sysprint.BAD_QUEUE
    assert not any(c[0] == "lpoptions" for c in cups.calls)  # never handed to lpoptions
    never_sent_or_changed(cups)


def test_one_printer_is_read_again_or_404(site, cups):
    _, p = site
    r = p["ann"].get("/admin/printers/system/Brother_QL_1110NWB")
    assert r.status_code == 200 and r.json()["name"] == "Brother_QL_1110NWB"
    assert r.json()["caps"]["suggested_media"] == "oe_62x100mm"
    asked = sum(c[0] == "lpoptions" for c in cups.calls)
    p["ann"].get("/admin/printers/system/Brother_QL_1110NWB")
    assert sum(c[0] == "lpoptions" for c in cups.calls) == asked + 1  # always read again
    r = p["ann"].get("/admin/printers/system/Kitchen_Label")
    assert r.status_code == 404 and "Settings → Printers" in r.json()["detail"]


# --- saving what the walkthrough picked ----------------------------------------------------------------
def test_the_walkthrough_saves_the_profile_and_never_runs_lpadmin(site, cups):
    ctx, p = site
    body = {"name": "Kitchen QL", "driver": "system", "queue": "Brother_QL_1110NWB", "address": "Brother_QL_1110NWB",
            "media": "roll_max_62x1000mm", "style": "thermal", "stock_color": "white", "ink": "black"}
    r = p["ann"].post("/admin/printers", json=body)
    assert r.status_code == 200, r.text
    cfg = r.json()
    assert (cfg["driver"], cfg["queue"], cfg["address"], cfg["media"]) == ("system", "Brother_QL_1110NWB",
                                                                           "Brother_QL_1110NWB", "roll_max_62x1000mm")
    assert (cfg["media_w_mm"], cfg["media_h_mm"], cfg["media_roll"], cfg["style"], cfg["width_px"]) == (62, 0, True,
                                                                                                        "thermal", 732)
    saved = Printers(ctx.settings.data_dir, ctx.settings).get(cfg["id"], "home")
    assert saved.media == "roll_max_62x1000mm" and saved.style == "thermal"
    listed = {x["id"]: x for x in p["ann"].get("/printing-options").json()["printers"]}[cfg["id"]]
    assert listed["queue"] == "Brother_QL_1110NWB" and listed["media_roll"] is True  # what the list row shows
    # Edit (the walkthrough's PATCH): another paper, asked of the printer again
    r = p["ann"].patch(f"/admin/printers/{cfg['id']}", json={**body, "media": "oe_62x100mm"})
    assert r.status_code == 200 and r.json()["media_h_mm"] == 100
    # A name that isn't a queue name, a queue this computer doesn't have, a size the printer didn't list: refused
    for bad, words in (({"queue": "-hevil", "address": "-hevil"}, "letters, digits"),
                       ({"queue": "Kitchen_Label", "address": "Kitchen_Label"}, "no printer named Kitchen_Label"),
                       ({"media": "iso_a4_210x297mm"}, "doesn't list that media")):
        r = p["ann"].post("/admin/printers", json={**body, **bad})
        assert r.status_code == 400 and words in r.json()["detail"], (bad, r.text)
    assert p["kim"].post("/admin/printers", json=body).status_code == 400  # another household: network printers only
    never_sent_or_changed(cups)


def test_the_test_print_on_a_system_printer_is_a_preview_here_and_never_runs_lp(site, cups):
    _, p = site  # ctx is a dry run (NEXTBOX_DRY_RUN), and conftest's no_real_printer would fail a real send
    cfg = p["ann"].post("/admin/printers", json={"name": "QL", "driver": "system", "queue": "Brother_QL_1110NWB",
                                                  "media": "oe_62x100mm"}).json()
    r = p["ann"].post(f"/admin/printers/{cfg['id']}/test?dry_run=false").json()
    assert r["status"] == "dry_run" and r["dry_run"]
    never_sent_or_changed(cups)


# --- Print from this device ------------------------------------------------------------------------------
def test_a_note_from_a_friend_has_a_label_size_pdf_too(ctx):
    ctx, a, app, login = make_site(ctx, dry_run=False)
    sam, ana = login("sam"), login("ana")
    befriend(login, "sam", "ana")
    [nid] = send_note(sam, "ana")["ids"]
    r = ana.get(f"/notes/{nid}/paper.pdf?fit=label")
    assert r.status_code == 200 and r.content.startswith(b"%PDF-") and r.headers["cache-control"] == "no-store"
    assert r.headers["content-disposition"] == f'inline; filename="next-box-note-{nid}-label.pdf"'
    ((w, h),) = media_box(r.content)
    assert w == pytest.approx(mm_pt(62), abs=0.01) and h > 50  # 62 mm wide, as long as the note
    die = media_box(ana.get(f"/notes/{nid}/paper.pdf?fit=label&width_mm=62&height_mm=100").content)
    assert die and all(b == pytest.approx((mm_pt(62), mm_pt(100)), abs=0.01) for b in die)
    assert ana.get(f"/notes/{nid}/paper.pdf?fit=label&width_mm=5").status_code == 400
    assert ana.get(f"/notes/{nid}/paper.pdf?fit=poster").status_code == 400
    assert login("lee").get(f"/notes/{nid}/paper.pdf?fit=label").status_code == 404  # not lee's note
    logged = [e for e in rows(ctx.settings.data_dir, "events") if e["action"] == "note_paper"]
    assert logged[-1]["detail"] == {"paper": "label"}  # counts only: never a name, word or picture


# --- the engine's suggestions -----------------------------------------------------------------------------
def test_suggestions_without_a_default_prefer_what_fits_the_daily_label():
    caps = sysprint.Capabilities("Q", media=[
        sysprint.Media("Letter", 215.9, 279.4), sysprint.Media("oe_62x100mm", 62, 100),
        sysprint.Media("roll_max_62x1000mm", 62, 0, roll=True)])
    assert sysprint.suggest_media(caps) == "roll_max_62x1000mm"  # a continuous roll first
    caps.media.pop()
    assert sysprint.suggest_media(caps) == "oe_62x100mm"         # then a one-size label
    caps.media.pop()
    assert sysprint.suggest_media(caps) == "Letter" and sysprint.suggest_style(caps, "Letter") == "gray"
    caps.color = True
    assert sysprint.suggest_style(caps, "Letter") == "color"
    assert sysprint.suggest_media(sysprint.Capabilities("Q")) == ""
    assert sysprint.PAPER_MIN_MM == printer.PAPER_MIN_MM  # the walkthrough groups sizes as the printer lays them out


# --- the screens (web/app.js) -------------------------------------------------------------------------------
def fn(js, name):
    m = re.search(rf"^(?:async )?function {name}\(.*?\n}}\n", js, re.S | re.M)
    assert m, name
    return m[0]


@pytest.fixture
def js():
    return (WEB / "app.js").read_text()


def test_the_walkthrough_offers_this_computers_printers_first(js):
    kind = fn(js, "pwKind")
    assert "pwCards([PW_SYSTEM]" in kind and "if (!pwCanLook())" in kind  # not for another household
    assert '<summary>Other printers (advanced)</summary>' in kind
    assert '"A printer this computer can already print to (recommended)"' in js
    assert 'api(`/admin/printers/system${refresh ? "?refresh=1" : ""}`)' in fn(js, "pwSysLoad")
    assert "/admin/printers/system/${encodeURIComponent(queue)}" in fn(js, "pwSysReadCaps")
    assert 'if (hosted()) return toast(PRINT_AWAY_HOSTED, 6000);' in fn(js, "openPrinterSetup")  # never hosted
    show = fn(js, "pwSysShow")
    assert "Settings → Printers" in show and "a.command" in show and "Check again" in show
    assert 'data-pw="syscheck"' in fn(js, "pwSystem")
    save = fn(js, "pwSave")
    assert "queue: pwiz.queue, address: pwiz.queue, media: pwiz.media, style: pwiz.style" in save
    # It only asks and saves: the one real print is still the confirmed test print, and nothing runs lpadmin.
    wizard = js[js.index("// ---------------------------------------------------------------- Set up a printer"):
                js.index("// ---------------------------------------------------------------- usage (superadmin)")]
    assert "lpadmin" not in wizard.replace("lpadmin -p", "")  # shown in words only, from the server's command
    assert wizard.count("/test?dry_run=") == 1 and "/print/" not in wizard
    test = fn(js, "pwTest")
    assert test.index('if (!confirm("Send this to the printer?")) return;') < test.index("/test?dry_run=false")


def test_print_from_this_device_sits_with_every_print_on_paper(js):
    helper = fn(js, "deviceLink")
    assert "/printed/${q}/pdf?fit=label" in helper and "/notes/${q}/paper.pdf?fit=label" in helper
    assert ">Print from this device</a>" in helper and 'aria-label="Print from this device' in helper
    assert "api(" not in helper and "/print/" not in helper and "onclick" not in helper  # a page to open, never a print
    for name in ("paperButton", "ticketHtml", "frPaperRow"):
        assert "deviceLink(" in fn(js, name), name
    paper = fn(js, "paperButton")
    assert 'away ? deviceLink(id, "go small") : ""' in paper  # hosted: the main print button


def test_the_password_card_and_the_walkthrough_each_have_their_own_message():
    html = (WEB / "index.html").read_text()
    assert html.count('id="pwMsg"') == 1 and html.count('id="pwChangeMsg"') == 1


def test_the_browser_tests_stand_in_for_cups_and_never_print():
    serve = (ROOT / "tests" / "browser" / "serve.py").read_text()
    assert "sysprint._run = fake_cups" in serve and "printer._send_raster = refuse_to_print" in serve
    assert 'sysprint.read_ppd = lambda queue: ""' in serve  # never this computer's own PPDs either
    assert 'NEVER_RUN = ("lp", "lpr", "lpadmin", "cupsaccept", "cupsenable")' in serve
    assert "subprocess.run" not in serve and "Popen" not in serve
    spec = (ROOT / "tests" / "browser" / "setup-printer.spec.js").read_text()
    assert 'test.skip(hosted' in spec and 'test.skip(!hosted' in spec and "[data-pw-kind=system]" in spec
