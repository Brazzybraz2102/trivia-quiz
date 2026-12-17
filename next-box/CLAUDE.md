# Working on Next Box

Read SPEC.md first. Its §1 rules override everything:

- Each task lives in one list: the built-in list (`tasks` table, `nextbox/mylist.py`, SPEC §17) or a linked app.
  Never copy, cache or sync a linked app's tasks into the database.
  New apps go in `nextbox/providers/` behind `TaskProvider`; calendars behind `CalendarSource` (read-only, never stored).
  Never let one person reach another's tasks, calendars or tickets.
- Any address a person types (CalDAV, .ics links) goes through `providers.http.check_public_url` before Next Box fetches it,
  and the fetch connects to the address that check found (`guard_session` pins the CalDAV session, `calendars._pinned` the
  .ics fetch), never to a second lookup of the name.
- The branch this copy follows lives in one place, the one-line file `RELEASE` (`config.release_branch`, update.sh,
  move-out.sh). Never write a branch name into scripts/ or nextbox/ (a test checks); README's install lines name it.
- Never send a real print unless Mike says "print it". Use `nextbox --dry-run ...` or `NEXTBOX_DRY_RUN=1`.
- Never add an automatic print, cron or retry. The only automatic print is HA's `source="auto"`, guarded by `Store.claim_auto`.
  The one timer is the nightly database backup (`nextbox-backup.timer`, SPEC §16): install.sh writes it OFF and only
  Mike turns it on. Never enable it from code or a script, and never add another timer.
- Deleting a task always needs the person's explicit confirmation.
- Never print, echo or log `.env` values. `Settings.redacted()` is the only thing that's safe to show.
- Two deployments, nothing in between (SPEC §35): a home PC behind a Cloudflare Tunnel (`from_internet` = the cf-*
  headers; the shared `NEXTBOX_KEY` works on the home network only), or hosted with `NEXTBOX_HOSTED=1`
  (`Settings.hosted`), where every request is from the internet, the shared key never works and nothing prints
  at the host. People sign in with local accounts (`nextbox/auth.py`). New accounts need an invite code; never add
  open sign-up or a cloud login. The protected admin (`Accounts.protected()`) must always stay an active superadmin.
  - Hosted: `jobs.prints_here` is false for everyone and every print is a dry run with `jobs.PRINT_AWAY_HOSTED`;
    discovery, media and adding printers answer 403; doctor skips systemd, firewall and printer checks; nothing
    there prints, scans a network or calls AI on its own. `NEXTBOX_FIRST_ADMIN` makes the first superadmin only
    on an empty database (`upkeep.first_admin`), and never logs the password.
  - Hosted is the "LAN only" rule's other half: every address a person types must be public
    (`NEXTBOX_ALLOW_PRIVATE_URLS` is ignored), and `NEXTBOX_FORWARDED_ALLOW_IPS` is never `*` (the visitor writes
    the leftmost X-Forwarded-For; trust the host's private ranges, `config.HOSTED_FORWARDED_ALLOW_IPS`).
  - One 512 MB process: never block the event loop (decode photos and call AI in a worker thread) and keep
    picture decodes inside `picture_slots`; secrets go only into the host's settings form, never into render.yaml.
- The .env printer belongs to the Home household only (`jobs._fallback`). Other households preview until they add one.
- Thermal printers print black: a tag's color picks the roll (printer) and its print pattern (`render.PATTERNS`).
- Roles are enforced server-side in `server.py` (`require`, `can_manage`). Don't add "log in as user".
  Never put hashes, tokens or `.env` values in events, diagnostics or debug bundles. Log admin actions with `audit()`.
- Everyone accepted the data notice (server.py `DATA_NOTICE`): the superadmin may see their tickets, scans,
  settings and activity. If you make more visible, update the notice and bump `DATA_NOTICE_VERSION`.
- Printers: every real send goes through `printer._send_raster`. Validate addresses in `printers.validate`.
- Journal pages (`nextbox/journal.py`) are private to their owner: no admin view, export only to the owner,
  masked in `nextbox db sql`. `task_slides` keeps task ids and counts only, never text.
- Wins (`wins` table, `journal.Wins`) are private like journal pages: owner-scoped, no admin view, export only
  to the owner. Keep `content` only for My list tasks; a linked app's task text is never stored there.
- AI (Anthropic) is called only when the person taps: the AI helpers (`nextbox/coach.py`: Break it down,
  Look back on my week) and Snap's read-back. Never add an automatic or background AI call.
  - Send only what that one helper needs. Journal notes go only with `include_notes`; crisis words
    (`coach.CRISIS`) are never sent or logged.
  - Never log or store what was sent or what came back: events carry only `{ms, steps}` or the kind of failure.
  - Break it down never writes to a linked app (a new My list task, or steps printed on a card, instead).
  - No `ANTHROPIC_API_KEY`: say so (`coach.NO_KEY`, `coach.NO_KEY_OWNER` for a superadmin) instead of calling.
- Friends and notes (`nextbox/friends.py`, SPEC §34; the API contract is at its top) are private to the two
  friends: no admin/superadmin view, nothing in events (counts only, never a name, word or picture), audit
  or debug bundles, masked in `nextbox db sql`. A note's words and pictures live only in `friend_notes`, and a
  printed note is never saved as a ticket. Export only to the sender/recipient; deleted with the account.
  - A note prints only when its recipient taps Print and confirms (`confirm: true`): never automatically.
  - Adding by username answers the same whether or not the account exists (no enumeration): so do the
    Blocked list (`blocks.shown`) and a block (their request stays, like a quiet no).
  - Photos are re-encoded (`friends.clean_photo`: no EXIF or location), off the event loop and only after
    `Notes.ready`. Unsaved notes go after 30 days (startup upkeep, and reading the feed, count or Sent: no
    timer). Sent and its export never say when a note was seen or printed, or whether it was kept.
- Feedback is anonymous: the `feedback_identities` table is the ONLY place a person is linked to feedback.
  Never log feedback to events, never put usernames in `feedback`, and audit reveals by feedback id only.
- `nextbox db sql` stays read-only on the real database and keeps masking hashes and secrets (`dbtools.py`).

Dev loop:
```
.venv/bin/python -m pytest -q
DATABASE_URL=postgresql://... .venv/bin/python -m pytest -q   # same suite on PostgreSQL
.venv/bin/nextbox --dry-run today      # PNG path printed; open it
.venv/bin/nextbox status
systemctl --user restart nextbox       # after code changes, if the service is installed
scripts/browser-tests.sh               # the web app in a real headless Chromium (tests/browser, node Playwright), previews only
scripts/check.sh                       # every check, in CI's order: SQLite on UTC and New York time, PostgreSQL
                                       # when DATABASE_URL is set, browser at home and hosted. Run it before a commit
```
Tests never read `.env` or take NEXTBOX_* settings from the shell; a database used for tests must have "test" in
its name (or `NEXTBOX_TEST_DATABASE_OK=1` on that run, never remembered) and be empty or carry the
`nextbox_test_database` marker (SPEC §16, the test-database guard in `tests/conftest.py`). One with tables and no
marker is never used.
Browser tests (`tests/browser/*.spec.js`, run by `scripts/browser-tests.sh`): a throwaway Next Box from
`tests/browser/serve.py` (temp data folder, `NEXTBOX_DRY_RUN=1`, no printer, no AI key, a stand-in read-back for
Snap like the Python tests' `create_app(vision=...)`, its own accounts in `accounts.json`), and `helpers.js` fails
any test whose page asks for anything off that server or throws an error (a spec that throws on purpose says so
with `pageErrors.allow`). Every spec runs twice, against a Next Box at home and one at a hosting company
(`serve.py --hosted`, the `home` and `hosted` projects in `playwright.config.js`; `hosted.spec.js` is hosted-only).
They cover the screens people use every day (sign-in, My list, Print previews, Snap, Friends, Journal, Settings)
and the error net in `app.js` (`errorNet`: one sentence in the toast, the detail in the console only); a change to
a screen's ids or words in `web/index.html`/`web/app.js` must keep them green, and `server.py`/`app.js` are
restructured only behind them. `tests/test_browser_suite.py` pins their safety rules from the Python side, and
checks the GitHub Actions workflow (`.github/workflows/next-box.yml` at the repo root) runs the same steps as
`scripts/check.sh`. Never run `playwright install` in a test or script; the runner only says how.

Layout: `nextbox/render.py`. Print paths: `nextbox/jobs.py`, which the CLI and the server share.
Read-back: `nextbox/scan.py`. Connections: `nextbox/connections.py` + `nextbox/vault.py`.
Tests use `FakeTodoist`, a fake vision function (`create_app(vision=...)`), a fake coach
(`create_app(coach=...)`) and a real in-process Radicale server for CalDAV. They never reach Anthropic
(a conftest fixture hides any `ANTHROPIC_API_KEY` in your environment), and a fixture fails the test if
anything tries to reach the printer. They hash passwords at a low cost (conftest `quick_password_hashes`;
`tests/test_auth.py` pins the real one), and a test that copies into a second PostgreSQL database uses the test
database's `_practice` twin (`conftest.spare_postgres_url`), never a fixed name.
