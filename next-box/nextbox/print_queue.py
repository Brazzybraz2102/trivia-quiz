"""Print Helper v2: the print queue on a hosted Next Box, and the helper tokens that let a home PC claim jobs.

For a person: when Next Box runs online, a label they tap Print on and confirm goes into this queue for their
household. The Print Helper on the PC next to the printer claims each waiting job once, prints it, and reports
done or failed. Nothing here prints, retries on a timer or runs by itself: the helper only asks when it is started.

Rules this module keeps:
- A helper token is shown once (at pairing). Only its SHA-256 hash is stored; the token is never logged.
- Every job and token is scoped to one household. A token never sees another household's jobs.
- A claim is one conditional UPDATE (status waiting -> printing), so two helpers can't take the same job.
- A claim is recorded against the helper token that made it (`claimed_by`, its hash): only that token can report
  the job done or failed, so a late report from an earlier helper can't finish a job another helper is printing.
- A job stuck in "printing" for over STUCK_SECONDS goes back to waiting when the next claim happens (plain SQL).
- The stored label images are cleared as soon as a job is done or failed.
"""
from __future__ import annotations

import base64
import hashlib
import io
import secrets
import time
import uuid
import zipfile
from collections.abc import Callable

from sqlalchemy import and_, delete, insert, select, update

from . import db

STUCK_SECONDS = 10 * 60        # a claimed job not reported in this long goes back to waiting
FAIL_REASONS = ("no_printer", "label_size", "print_error")  # the only reason codes a helper may send


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _png_parts(data: bytes) -> list[bytes]:
    """The PNG bytes of each part, straight from the stored zip (no re-encoding)."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return [z.read(name) for name in sorted(z.namelist())[:100]]


def _zip_png(parts: list[bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, png in enumerate(parts):
            z.writestr(f"{n:03d}.png", png)
    return buf.getvalue()


class PrintQueue:
    def __init__(self, url_or_root, now: Callable[[], float] = time.time):
        self.db = db.database(url_or_root)
        self.now = now

    # --- pairing (admin, hosted only: the server checks) ---------------------------------
    def pair(self, household: str) -> str:
        """A new helper token for this household. Returned once; only its hash is kept."""
        token = secrets.token_urlsafe(32)
        with self.db.begin() as conn:
            conn.execute(insert(db.helper_tokens).values(
                token_hash=_hash(token), household_id=household, created=int(self.now())))
        return token

    def revoke(self, household: str) -> int:
        """Revoke every working helper token of this household, and fail its waiting jobs (no helper will
        claim them now). Returns how many tokens were revoked."""
        at = int(self.now())
        with self.db.begin() as conn:
            count = conn.execute(update(db.helper_tokens).where(and_(
                db.helper_tokens.c.household_id == household, db.helper_tokens.c.revoked.is_(None)))
                .values(revoked=at)).rowcount
            self._fail_unfinished(conn, household, "revoked", at)
        return count

    def owner_of(self, token: str) -> str:
        """The key a claim is recorded against: the hash of a helper token (never the token itself)."""
        return _hash(token)

    def paired(self, household: str) -> bool:
        """True when this household has at least one working (unrevoked) helper token."""
        with self.db.connect() as conn:
            return conn.execute(select(db.helper_tokens.c.token_hash).where(and_(
                db.helper_tokens.c.household_id == household, db.helper_tokens.c.revoked.is_(None)))
                .limit(1)).first() is not None

    def household_for(self, token: str | None) -> str | None:
        """The household of a working helper token, or None (wrong, revoked or missing). Updates last_used."""
        if not token:
            return None
        h = _hash(token)
        with self.db.begin() as conn:
            row = conn.execute(select(db.helper_tokens.c.household_id, db.helper_tokens.c.revoked)
                               .where(db.helper_tokens.c.token_hash == h)).first()
            if row is None or row[1] is not None:
                return None
            conn.execute(update(db.helper_tokens).where(db.helper_tokens.c.token_hash == h)
                         .values(last_used=int(self.now())))
            return row[0]

    # --- enqueue (called by jobs._finish on hosted, after a person said yes) ---------------
    def add(self, household: str, *, ticket_id: str, label_kind: str, parts: list) -> str:
        """Queue a confirmed label: `parts` are the finalized PIL images (one per part). Returns the job id."""
        buf = []
        for part in parts:
            out = io.BytesIO()
            part.convert("L").save(out, "PNG")
            buf.append(out.getvalue())
        job_id = uuid.uuid4().hex
        with self.db.begin() as conn:
            conn.execute(insert(db.print_jobs).values(
                id=job_id, household_id=household, ticket_id=ticket_id, label_kind=label_kind[:16],
                status="waiting", created=int(self.now()), attempts=0, parts=_zip_png(buf)))
        return job_id

    # --- helper side ----------------------------------------------------------------------
    def claim(self, household: str, owner: str, limit: int = 1) -> list[dict]:
        """Claim up to `limit` waiting jobs, one at a time. Each claimed job is returned with its PNG parts
        as base64. A job stuck in printing is first returned to waiting (plain SQL, no timer)."""
        now = int(self.now())
        with self.db.begin() as conn:
            conn.execute(update(db.print_jobs).where(and_(
                db.print_jobs.c.household_id == household, db.print_jobs.c.status == "printing",
                db.print_jobs.c.claimed < now - STUCK_SECONDS)).values(status="waiting"))
        out = []
        for _ in range(max(1, int(limit))):
            job = self._claim_one(household, owner)
            if job is None:
                break
            out.append(job)
        return out

    def _claim_one(self, household: str, owner: str) -> dict | None:
        with self.db.connect() as conn:
            ids = [r[0] for r in conn.execute(select(db.print_jobs.c.id).where(and_(
                db.print_jobs.c.household_id == household, db.print_jobs.c.status == "waiting"))
                .order_by(db.print_jobs.c.created, db.print_jobs.c.id).limit(5))]
        for job_id in ids:
            if self._take(job_id, household, owner):
                return self._with_parts(job_id)
        return None

    def _take(self, job_id: str, household: str, owner: str) -> bool:
        """The one atomic step: waiting -> printing, recorded against `owner`. True only for the caller that changed
        the row."""
        where = [db.print_jobs.c.id == job_id, db.print_jobs.c.status == "waiting",
                 db.print_jobs.c.household_id == household]
        with self.db.begin() as conn:
            n = conn.execute(update(db.print_jobs).where(and_(*where)).values(
                status="printing", attempts=db.print_jobs.c.attempts + 1, claimed=int(self.now()),
                claimed_by=owner)).rowcount
        return n == 1

    def _with_parts(self, job_id: str) -> dict | None:
        with self.db.connect() as conn:
            row = conn.execute(select(db.print_jobs.c.id, db.print_jobs.c.label_kind, db.print_jobs.c.parts)
                               .where(db.print_jobs.c.id == job_id)).first()
        if row is None:
            return None
        pngs = _png_parts(row[2]) if row[2] else []
        return {"id": row[0], "label_kind": row[1], "parts": [base64.b64encode(p).decode() for p in pngs]}

    def done(self, household: str, owner: str, job_id: str) -> bool:
        """The helper printed every part. Returns False unless `owner` claimed this job and it is still printing."""
        return self._finish_job(household, owner, job_id, status="done", reason=None)

    def failed(self, household: str, owner: str, job_id: str, reason: str) -> bool:
        """The helper could not print it. `reason` is one of FAIL_REASONS (a code, never text)."""
        if reason not in FAIL_REASONS:
            reason = "print_error"
        return self._finish_job(household, owner, job_id, status="failed", reason=reason)

    def _finish_job(self, household: str, owner: str, job_id: str, status: str, reason: str | None) -> bool:
        at = int(self.now())
        with self.db.begin() as conn:
            row = conn.execute(select(db.print_jobs.c.ticket_id).where(and_(
                db.print_jobs.c.id == job_id, db.print_jobs.c.household_id == household,
                db.print_jobs.c.claimed_by == owner, db.print_jobs.c.status == "printing"))).first()
            if row is None:
                return False
            conn.execute(update(db.print_jobs).where(db.print_jobs.c.id == job_id).values(
                status=status, done=at, reason=reason, parts=None))
            self._note_ticket(conn, row[0], ok=status == "done", reason=reason)
        return True

    # --- ticket results ---------------------------------------------------------------------
    def _fail_unfinished(self, conn, household: str, reason: str, at: int) -> None:
        """Waiting or claimed jobs of a revoked household: no helper can report them, so they are failed now."""
        rows = conn.execute(select(db.print_jobs.c.id, db.print_jobs.c.ticket_id).where(and_(
            db.print_jobs.c.household_id == household, db.print_jobs.c.status.in_(("waiting", "printing"))))).all()
        for job_id, ticket_id in rows:
            conn.execute(update(db.print_jobs).where(db.print_jobs.c.id == job_id).values(
                status="failed", done=at, reason=reason, parts=None))
            self._note_ticket(conn, ticket_id, ok=False, reason=reason)

    def _note_ticket(self, conn, ticket_id: str | None, ok: bool, reason: str | None) -> None:
        """Show the helper's result on the person's ticket (its record only; the image is untouched)."""
        if not ticket_id:
            return
        rec = conn.execute(select(db.tickets.c.record).where(db.tickets.c.id == ticket_id)).first()
        if rec is None:
            return
        record = dict(rec[0])
        record.pop("queued", None)
        if ok:
            record.update(dry_run=False, note="Printed at your home printer.")
            record.pop("failed", None)
        else:
            record.update(dry_run=True, failed=True,
                          note="Your home printer didn't print it. Tap Print on paper instead.")
            record["failed_reason"] = reason
        conn.execute(update(db.tickets).where(db.tickets.c.id == ticket_id).values(record=record))

    # --- household removal ---------------------------------------------------------------
    def delete_for_household(self, household: str) -> None:
        with self.db.begin() as conn:
            conn.execute(delete(db.print_jobs).where(db.print_jobs.c.household_id == household))
            conn.execute(delete(db.helper_tokens).where(db.helper_tokens.c.household_id == household))
