"""Print Helper v2: the print queue on a hosted Next Box (nextbox/print_queue.py, server.py /helper/*).

What's pinned here: pairing shows a token once and keeps only its hash; a real print goes into the queue only when
the person confirmed it, on a hosted Next Box, with a helper paired; a helper sees only its household's jobs; a claim
is atomic; a stuck job goes back to waiting on the next claim; and nothing here prints (no_real_printer fails any
test that reaches the printer)."""
import base64
import dataclasses
import hashlib
import io
import threading
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from nextbox import print_queue
from nextbox.auth import Accounts
from nextbox.config import Settings
from nextbox.jobs import Context
from nextbox.server import create_app
from nextbox.store import Store

from conftest import dump, rows
from test_hosted import hosted  # noqa: F401  (the hosted Next Box fixture: boss, mike, kim, a paired-later Home)


def _png(width=696, height=40):
    buf = io.BytesIO()
    Image.new("L", (width, height), 255).save(buf, "PNG")
    return buf.getvalue()


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _pair(people):
    r = people["boss"].post("/helper/pair")
    assert r.status_code == 200
    return r.json()["token"]


def _print_text(people, who="boss", text="Buy milk", **extra):
    body = {"text": text, "title": "NOTE", "dry_run": False, **extra}
    return people[who].post("/print/text", json=body)


# --- pairing -----------------------------------------------------------------------------

def test_pairing_shows_the_token_once_and_keeps_only_its_hash(hosted):
    ctx, _a, client, people, _app = hosted
    token = _pair(people)
    assert len(token) >= 40
    stored = rows(ctx.settings.data_dir, "helper_tokens")
    assert [r["token_hash"] for r in stored] == [hashlib.sha256(token.encode()).hexdigest()]
    assert stored[0]["household_id"] == "home"
    # the token itself is nowhere: not in the table dump, not in the audit log
    assert token not in dump(ctx.settings.data_dir)
    audit = [e for e in rows(ctx.settings.data_dir, "events") if e["action"] == "helper_pair"]
    assert audit and token not in str(audit)
    # a second pairing gives a different token; the first still works until revoked
    assert _pair(people) != token


def test_only_a_household_admin_or_staff_can_pair_and_plain_users_cannot(hosted):
    _ctx, _a, client, people, _app = hosted
    assert people["mike"].post("/helper/pair").status_code == 403
    assert people["kim"].post("/helper/pair").status_code == 200  # kim is an admin in her own household


def test_pair_and_revoke_refuse_a_home_next_box(ctx, tmp_path, monkeypatch):
    Accounts(tmp_path).set_password("boss", "boss password", create=True)
    app = create_app(ctx)
    c = TestClient(app, base_url="https://testserver")
    assert c.post("/auth/login", json={"username": "boss", "password": "boss password"}).status_code == 200
    assert c.post("/helper/pair").status_code == 403
    assert c.post("/helper/revoke").status_code == 403
    assert c.get("/helper/jobs").status_code == 403


# --- enqueue -----------------------------------------------------------------------------

def test_a_confirmed_print_is_queued_only_once_a_helper_is_paired(hosted):
    ctx, _a, _client, people, _app = hosted
    # no helper yet: hosted keeps the dry run it always had, and nothing is queued
    r = _print_text(people, confirm=True)
    assert r.status_code == 200 and r.json()["status"] == "dry_run"
    assert rows(ctx.settings.data_dir, "print_jobs") == []
    _pair(people)
    # no confirm: never queued, even with a helper paired
    r = _print_text(people)
    assert r.json()["status"] == "dry_run"
    assert rows(ctx.settings.data_dir, "print_jobs") == []
    # a preview (dry_run true) with confirm: never queued
    r = _print_text(people, confirm=True, dry_run=True)
    assert r.json()["status"] == "dry_run"
    assert rows(ctx.settings.data_dir, "print_jobs") == []
    # confirmed real print with a helper: queued, the person's ticket says so
    r = _print_text(people, confirm=True)
    body = r.json()
    assert body["status"] == "queued" and body["queued"] is True and body["dry_run"] is True
    jobs = rows(ctx.settings.data_dir, "print_jobs")
    assert len(jobs) == 1 and jobs[0]["status"] == "waiting" and jobs[0]["label_kind"] == "text"
    assert jobs[0]["household_id"] == "home"
    assert jobs[0]["ticket_id"] == body["id"] and jobs[0]["parts"]


def test_a_household_without_a_helper_is_not_queued_even_when_another_has_one(hosted):
    ctx, _a, _client, people, _app = hosted
    _pair(people)  # Home has a helper; kim's household does not
    r = people["kim"].post("/print/text", json={"text": "Kim's note", "title": "NOTE", "dry_run": False,
                                                "confirm": True})
    assert r.json()["status"] == "dry_run"
    assert rows(ctx.settings.data_dir, "print_jobs") == []


def test_home_never_queues_and_prints_as_before(ctx, tmp_path):
    """A home Next Box with no printer: a confirmed real print is a dry run, and no queue exists."""
    Accounts(tmp_path).set_password("boss", "boss password", create=True)
    ctx = dataclasses.replace(ctx, settings=dataclasses.replace(ctx.settings, dry_run=False, printer_ip=""))
    app = create_app(ctx)
    c = TestClient(app, base_url="https://testserver")
    assert c.post("/auth/login", json={"username": "boss", "password": "boss password"}).status_code == 200
    r = c.post("/print/text", json={"text": "Home note", "title": "NOTE", "dry_run": False, "confirm": True})
    assert r.status_code == 200 and r.json()["status"] == "dry_run"
    assert rows(ctx.settings.data_dir, "print_jobs") == []


# --- helper endpoints --------------------------------------------------------------------

def test_helper_endpoints_refuse_wrong_revoked_and_other_household_tokens(hosted):
    ctx, _a, client, people, _app = hosted
    token = _pair(people)
    _print_text(people, confirm=True)
    h = client()  # a fresh client: the helper never has a session cookie
    assert h.get("/helper/jobs").status_code == 401                       # no token
    assert h.get("/helper/jobs", headers=_bearer("not-a-token")).status_code == 401
    kim_token = people["kim"].post("/helper/pair").json()["token"]
    assert h.get("/helper/jobs", headers=_bearer(kim_token)).json() == {"jobs": []}  # kim sees none of Home's
    # a signed-in session is not a helper token
    assert people["boss"].get("/helper/jobs").status_code == 401
    jobs = h.get("/helper/jobs", headers=_bearer(token)).json()["jobs"]
    assert len(jobs) == 1
    # revoke: the token stops working, and the waiting label is failed (no helper will take it)
    assert people["boss"].post("/helper/revoke").json()["revoked"] == 1  # Home's one token (kim's is her own)
    assert h.get("/helper/jobs", headers=_bearer(token)).status_code == 401
    assert h.post(f"/helper/jobs/{jobs[0]['id']}/done", headers=_bearer(token)).status_code == 401
    assert [j["reason"] for j in rows(ctx.settings.data_dir, "print_jobs")] == ["revoked"]


def test_a_helper_claims_the_label_and_reports_done_which_updates_the_ticket(hosted):
    ctx, _a, client, people, _app = hosted
    token = _pair(people)
    r = _print_text(people, confirm=True, text="Water the plants")
    ticket = r.json()["id"]
    h = client()
    jobs = h.get("/helper/jobs", headers=_bearer(token)).json()["jobs"]
    assert len(jobs) == 1 and jobs[0]["label_kind"] == "text"
    pngs = [base64.b64decode(p) for p in jobs[0]["parts"]]
    assert pngs and Image.open(io.BytesIO(pngs[0])).width == 696  # the finalized label, not a re-draw
    # waiting -> printing: nothing else to claim
    assert h.get("/helper/jobs", headers=_bearer(token)).json() == {"jobs": []}
    assert h.post(f"/helper/jobs/{jobs[0]['id']}/done", headers=_bearer(token)).json() == {"ok": True}
    job = rows(ctx.settings.data_dir, "print_jobs")[0]
    assert job["status"] == "done" and job["parts"] is None and job["done"]
    # a second report for the same job is refused
    assert h.post(f"/helper/jobs/{jobs[0]['id']}/done", headers=_bearer(token)).status_code == 404
    # the person's ticket now says it printed at their home
    tickets = {t["id"]: t for t in rows(ctx.settings.data_dir, "tickets")}
    assert tickets[ticket]["record"]["dry_run"] is False and "queued" not in tickets[ticket]["record"]


def test_a_failed_report_uses_a_reason_code_and_marks_the_ticket(hosted):
    ctx, _a, client, people, _app = hosted
    token = _pair(people)
    ticket = _print_text(people, confirm=True).json()["id"]
    h = client()
    job = h.get("/helper/jobs", headers=_bearer(token)).json()["jobs"][0]
    assert h.post(f"/helper/jobs/{job['id']}/failed", headers=_bearer(token),
                  json={"reason": "busy 10.0.0.9"}).json() == {"ok": True}
    stored = rows(ctx.settings.data_dir, "print_jobs")[0]
    assert stored["status"] == "failed" and stored["reason"] == "print_error"  # unknown text becomes the code
    assert "10.0.0.9" not in dump(ctx.settings.data_dir)
    # a long message is refused outright (the helper sends codes only)
    job2 = _print_text(people, confirm=True, text="second").json()["id"]
    assert job2
    again = h.get("/helper/jobs", headers=_bearer(token)).json()["jobs"][0]
    assert h.post(f"/helper/jobs/{again['id']}/failed", headers=_bearer(token),
                  json={"reason": "the printer said: 10.0.0.9 is busy"}).status_code == 422
    tickets = {t["id"]: t for t in rows(ctx.settings.data_dir, "tickets")}
    assert tickets[ticket]["record"]["failed"] is True and tickets[ticket]["record"]["dry_run"] is True


def test_a_claim_limit_is_one_to_five(hosted):
    _ctx, _a, client, people, _app = hosted
    token = _pair(people)
    assert client().get("/helper/jobs", params={"limit": 0}, headers=_bearer(token)).status_code == 422
    assert client().get("/helper/jobs", params={"limit": 9}, headers=_bearer(token)).status_code == 422


# --- the queue itself --------------------------------------------------------------------

@pytest.fixture
def queue(tmp_path):
    clock = [1_000_000.0]
    q = print_queue.PrintQueue(tmp_path, now=lambda: clock[0])
    q.clock = clock
    return q


def _job(q, household="home", kind="text"):
    img = Image.open(io.BytesIO(_png())).convert("L")
    return q.add(household, ticket_id=None, label_kind=kind, parts=[img])


def test_a_claim_is_atomic_only_one_of_two_claims_of_a_job_wins(queue):
    job_id = _job(queue)
    assert queue._take(job_id, "home", "owner-a") is True
    assert queue._take(job_id, "home", "owner-a") is False  # the second claim finds it already printing


def test_concurrent_helpers_never_take_the_same_job(queue):
    job_id = _job(queue)
    got = []
    lock = threading.Lock()

    def grab():
        taken = queue.claim("home", "owner-a", 1)
        with lock:
            got.extend(j["id"] for j in taken)
    threads = [threading.Thread(target=grab) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert got == [job_id]


def test_a_stuck_printing_job_goes_back_to_waiting_on_the_next_claim(queue):
    job_id = _job(queue)
    assert [j["id"] for j in queue.claim("home", "owner-a")] == [job_id]  # printing from now
    queue.clock[0] += print_queue.STUCK_SECONDS - 1
    assert queue.claim("home", "owner-a") == []                           # not stuck yet
    queue.clock[0] += 5
    again = queue.claim("home", "owner-a")
    assert [j["id"] for j in again] == [job_id]                # back to waiting, then claimed again
    row = rows_queue(queue, job_id)
    assert row["attempts"] == 2


def rows_queue(queue, job_id):
    from sqlalchemy import select

    from nextbox import db
    with queue.db.connect() as conn:
        return dict(conn.execute(select(db.print_jobs).where(db.print_jobs.c.id == job_id)).mappings().one())


def test_jobs_of_another_household_are_never_claimed(queue):
    _job(queue, household="home")
    assert queue.claim("kims", "owner-a") == []


def test_parts_round_trip_through_the_queue_as_png(queue):
    job_id = _job(queue)
    job = queue.claim("home", "owner-a")[0]
    assert job["id"] == job_id
    png = base64.b64decode(job["parts"][0])
    assert Image.open(io.BytesIO(png)).size == (696, 40)


def test_the_token_hash_is_masked_in_the_database_browser(tmp_path):
    from nextbox import dbtools
    assert ("helper_tokens", "token_hash") in dbtools.UNREADABLE
    assert "token_hash" in dbtools.MASKED_COLUMNS
    assert {"helper_tokens", "print_jobs"} <= set(dbtools.TABLE_NOTES)


def test_household_removal_clears_its_queue_and_tokens(queue):
    _job(queue, household="gone")
    queue.pair("gone")
    queue.delete_for_household("gone")
    assert rows_count(queue, "print_jobs") == 0 and rows_count(queue, "helper_tokens") == 0


def rows_count(queue, table):
    from sqlalchemy import func, select

    from nextbox import db
    with queue.db.connect() as conn:
        return conn.execute(select(func.count()).select_from(db.metadata.tables[table])).scalar()


def test_the_queue_module_never_imports_a_printer(monkeypatch):
    """The queue stores images and hands them out; only helper.run (on the home PC) sends anything to a printer."""
    src = (Path(print_queue.__file__)).read_text(encoding="utf-8")
    assert "print_image" not in src and "_send_raster" not in src and "is_reachable" not in src
    assert "secrets.token_urlsafe" in src and "sha256" in src
    monkeypatch.setattr("nextbox.printer.print_image", lambda *a, **k: pytest.fail("the queue printed"))


def test_only_the_helper_token_that_claimed_a_label_can_report_it(hosted):
    """Two helpers of one household: the second can't finish or fail a label the first claimed."""
    ctx, _a, client, people, _app = hosted
    first = _pair(people)
    second = _pair(people)
    _print_text(people, confirm=True)
    h = client()
    job = h.get("/helper/jobs", headers=_bearer(first)).json()["jobs"][0]
    assert h.post(f"/helper/jobs/{job['id']}/done", headers=_bearer(second)).status_code == 404
    assert h.post(f"/helper/jobs/{job['id']}/failed", headers=_bearer(second),
                  json={"reason": "print_error"}).status_code == 404
    assert rows(ctx.settings.data_dir, "print_jobs")[0]["status"] == "printing"
    assert h.post(f"/helper/jobs/{job['id']}/done", headers=_bearer(first)).status_code == 200
    assert rows(ctx.settings.data_dir, "print_jobs")[0]["status"] == "done"


def test_the_spec_says_the_helper_tables_exist_on_every_install_and_only_hosted_fills_them():
    """create_all makes these tables on a home install too (db.database), so the SPEC must not say hosted-only."""
    spec = (Path(__file__).resolve().parents[1] / "SPEC.md").read_text(encoding="utf-8")
    line = next(ln for ln in spec.splitlines() if "helper_tokens and print_jobs" in ln)
    assert "every install" in line and "only a hosted Next Box" in line
