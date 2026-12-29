# Learning databases with Next Box

Next Box keeps everything in a **database**: one file on your computer, using SQLite. This guide
walks you through it with real commands, from your first query to backups. Each lesson ends with
exercises, and the answers are hidden under "Show answer" so you can try first.

You'll practice on a **separate practice database** full of realistic fake data, so nothing you
do can break your real one.

## 0. Setup (2 minutes)

```bash
cd ~/Desktop/"custom projects"/next-box
.venv/bin/nextbox db demo        # builds the practice database
.venv/bin/nextbox db where       # shows where both databases are
```

Three ways to look inside. Use whichever you like:

| Tool | How | Good for |
|---|---|---|
| `nextbox db` | `nextbox db sql --practice "SELECT ..."` | quick queries, safe by default |
| `sqlite3` | `sudo apt install sqlite3`, then `sqlite3 practice/nextbox.db` | the classic command line |
| DB Browser for SQLite | free app from sqlitebrowser.org; open the `.db` file | clicking around, seeing tables as a spreadsheet |

**Safety rules**

- `nextbox db sql` is **read-only** on your real database. Changes are only allowed with
  `--practice --write`. Without `--write` it runs one statement at a time: `SELECT 1; SELECT 2` is
  refused (on PostgreSQL too, before any of it runs, even behind PgBouncer).
- Password hashes, salts and session hashes (and journal notes and photos, and what friends' notes say:
  `friend_notes` body, image and reaction) always show as `•••• (hidden)`.
  On PostgreSQL, a query that would read them any other way (an alias, a WHERE, a function) is refused.
  To-do app secrets are encrypted, and their key isn't in the database at all.
- If you ever open the real database in another tool, run `nextbox db backup` first, and don't
  change anything while the server is running.

## 1. Tables, rows and columns

A database is a set of **tables**. A table is like a spreadsheet: each **row** is one thing (one
person, one ticket) and each **column** is one fact about it.

```bash
nextbox db tables --practice     # every table, how many rows, what it's for
nextbox db diagram               # how they connect
nextbox db schema users --practice
```

The **primary key** is the column that makes each row unique, like `users.username`. Columns like
`users.household_id` point at another table's primary key (`households.id`). That's how tables
**relate**.

## 2. Your first query: SELECT

```sql
SELECT username, role, email FROM users;
```

Run it:

```bash
nextbox db sql --practice "SELECT username, role, email FROM users"
```

- `SELECT` picks the columns.
- `FROM` picks the table.
- `*` means every column: `SELECT * FROM households`.

**Exercises**
1. List every household's name.
2. Show each printer's `id` and `household_id`.

<details><summary>Show answer</summary>

```sql
SELECT name FROM households;
```
```sql
SELECT id, household_id FROM printers;
```
</details>

## 3. Filtering and sorting: WHERE, ORDER BY, LIMIT

```sql
SELECT username, role FROM users WHERE role = 'admin' ORDER BY username;
```

- `WHERE` keeps only matching rows. You can use `=`, `!=`, `<`, `>`, `LIKE 'a%'` (starts with
  "a") and `IN ('a', 'b')`, and combine with `AND` / `OR`.
- `ORDER BY` sorts the results. Add `DESC` for biggest first.
- `LIMIT 5` returns only the first 5 rows.

**Exercises**
1. Everyone who's a beta tester.
2. The 5 most recent tickets: id and when.
3. Everyone whose name starts with "s".

<details><summary>Show answer</summary>

```sql
SELECT username FROM users WHERE beta = 1;
```
```sql
SELECT id, created_at FROM tickets ORDER BY created_at DESC LIMIT 5;
```
```sql
SELECT username FROM users WHERE username LIKE 's%';
```
</details>

## 4. Counting and grouping: COUNT, GROUP BY

```sql
SELECT by, COUNT(*) AS tickets FROM tickets GROUP BY by ORDER BY tickets DESC;
```

`GROUP BY` puts rows into piles, one pile per person here, and `COUNT(*)` counts each pile. Other
ways to summarize a pile: `SUM`, `AVG`, `MIN`, `MAX`. `AS` gives the result column a name.

To filter the piles themselves, use `HAVING`, which works like `WHERE` but runs after grouping:

```sql
SELECT by, COUNT(*) AS tickets FROM tickets GROUP BY by HAVING COUNT(*) >= 15;
```

**Exercises**
1. How many people are in each household? (Group `users` by `household_id`.)
2. How many events of each `kind` are there?
3. Which actions failed most often? (`events` where `ok` is false.)

<details><summary>Show answer</summary>

```sql
SELECT household_id, COUNT(*) AS people FROM users GROUP BY household_id;
```
```sql
SELECT kind, COUNT(*) FROM events GROUP BY kind;
```
```sql
SELECT action, COUNT(*) AS failures FROM events WHERE ok = 0 GROUP BY action ORDER BY failures DESC;
```
</details>

## 5. Joining tables: JOIN

The `users` table only has a `household_id` like `3f9a07c2b1e4`. To see the household's *name*,
**join** it to `households`:

```sql
SELECT u.username, h.name AS household
FROM users u
JOIN households h ON h.id = u.household_id
ORDER BY h.name, u.username;
```

- `u` and `h` are short nicknames for the tables.
- `ON` says which columns match up.
- `JOIN` keeps only rows that match. `LEFT JOIN` keeps every row from the left table, even with
  no match: for example, people who never printed anything.

```sql
SELECT u.username, COUNT(t.id) AS tickets
FROM users u
LEFT JOIN tickets t ON t.by = u.username
GROUP BY u.username
ORDER BY tickets;
```

**Exercises**
1. Each household's name and how many tickets it printed.
2. Each household's name and how many printers it has.

<details><summary>Show answer</summary>

```sql
SELECT h.name, COUNT(t.id) AS tickets FROM households h JOIN tickets t ON t.household_id = h.id GROUP BY h.name;
```
```sql
SELECT h.name, COUNT(p.id) AS printers FROM households h LEFT JOIN printers p ON p.household_id = h.id GROUP BY h.name;
```
</details>

## 6. Dates and time

Ticket times are text like `2026-10-07T09:15:00`, so they sort correctly and you can cut them up:

```sql
SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS tickets
FROM tickets GROUP BY day ORDER BY day DESC LIMIT 7;
```

Events use a number instead: seconds since 1970 (a "Unix timestamp"). SQLite can turn it into a
date:

```sql
SELECT datetime(ts, 'unixepoch', 'localtime') AS at, user, action
FROM events ORDER BY ts DESC LIMIT 5;
```

**Exercise:** how many tickets were printed in the last 7 days?

<details><summary>Show answer</summary>

```sql
SELECT COUNT(*) FROM tickets WHERE created_at >= date('now', '-7 days');
```
</details>

## 7. JSON inside a column

Some columns hold a whole bundle of details as **JSON**: `tickets.record`, `users.prefs`,
`printers.config`. Reach inside with `json_extract`:

```sql
SELECT id, json_extract(record, '$.reason') AS reason, json_extract(record, '$.source') AS source
FROM tickets LIMIT 5;
```

```sql
SELECT json_extract(record, '$.reason') AS reason, COUNT(*) AS tickets
FROM tickets GROUP BY reason ORDER BY tickets DESC;
```

`json_array_length` counts a list. Here's how many tasks were on each ticket:

```sql
SELECT id, json_array_length(json_extract(record, '$.manifest')) AS tasks FROM tickets LIMIT 5;
```

(PostgreSQL writes this as `record->>'reason'`. Same idea, different spelling.)

**Exercise:** which label color is loaded in each printer? (`printers.config`, key `stock_color`)

<details><summary>Show answer</summary>

```sql
SELECT id, json_extract(config, '$.name') AS name, json_extract(config, '$.stock_color') AS color FROM printers;
```
</details>

**New in 2.6.0: a system printer's profile.** A printer of the `system` kind (a printer set up on this computer,
SPEC §14) keeps eight more keys in `printers.config`: `queue` (its name on this computer), `media` (the size as
CUPS names it, like `oe_62x100mm` or `Letter`), `media_w_mm`, `media_h_mm` (0 for a continuous roll), `media_roll`,
`style` (`thermal`, `gray` or `color`), `orientation` and `margins_mm` (`[left, bottom, right, top]` the printer
can't print in, from its PPD; `[]` when it doesn't say). They live in the JSON, so the table itself didn't change:
no new column, nothing to migrate, and a row saved by an older version simply doesn't have them (Next Box fills in
the defaults when it reads it).

**Exercise:** which printers are system printers, and what size is loaded in each?

<details><summary>Show answer</summary>

```sql
SELECT json_extract(config, '$.name') AS name, json_extract(config, '$.queue') AS queue,
       json_extract(config, '$.media_w_mm') AS width_mm, json_extract(config, '$.media_h_mm') AS length_mm
FROM printers WHERE json_extract(config, '$.driver') = 'system';
```
</details>

## 8. Changing data: INSERT, UPDATE, DELETE (practice database only)

These need `--practice --write`. Try one of each:

```bash
nextbox db sql --practice --write "INSERT INTO households (id, name, created, plan) VALUES ('lab1', 'My test house', 0, 'free')"
nextbox db sql --practice --write "UPDATE households SET name = 'Renamed house' WHERE id = 'lab1'"
nextbox db sql --practice --write "DELETE FROM households WHERE id = 'lab1'"
```

- **Always write the `WHERE` first.** `UPDATE households SET name = 'x'` with no `WHERE` renames
  *every* household. Check what you'll hit before changing it:
  `SELECT * FROM households WHERE id = 'lab1'`.
- Made a mess? Run `nextbox db demo` and you have a fresh practice database.

**Exercise:** make everyone in the Chen family a beta tester.

<details><summary>Show answer</summary>

```sql
UPDATE users SET beta = 1 WHERE household_id = (SELECT id FROM households WHERE name = 'Chen family');
```
That `(SELECT ...)` inside is a **subquery**: a query whose answer is used by another query.
</details>

## 9. Transactions: all or nothing

A **transaction** groups changes so they all happen, or none do. Next Box does this whenever it
changes more than one thing. For example, when a household is deleted, its people, sign-ins and
invites go together or not at all. In `sqlite3` you can try it yourself:

```sql
BEGIN;
DELETE FROM invites;
SELECT COUNT(*) FROM invites;   -- 0 ... for now
ROLLBACK;                       -- undo everything since BEGIN
SELECT COUNT(*) FROM invites;   -- they're back
```

## 10. Indexes: why some lookups are fast

An **index** is like the index at the back of a book. Next Box has one on `tickets (by,
created_at)`, so "Sam's latest tickets" doesn't read every ticket. Ask the database how it plans
to run a query:

```sql
EXPLAIN QUERY PLAN SELECT * FROM tickets WHERE by = 'sam' ORDER BY created_at DESC;
```

Look for `USING INDEX ix_tickets_by_time`. Now try one that can't use an index:
`EXPLAIN QUERY PLAN SELECT * FROM tickets WHERE json_extract(record, '$.kind') = 'list'`. That
shows `SCAN tickets`, meaning every row is read.

## 11. Backups

```bash
nextbox db backup            # a checked copy of the real database in <data folder>/backups/, safe while running
nextbox db backup --keep 14  # the same, then keep only the newest 14 copies there
nextbox db backup --to /media/mike/USB/nextbox   # and a second checked copy on another disk
```

It says what it did: `Saved ...`, then `Checked: 21 tables, 4,812 rows, the same as the database.`
The check opens the copy, asks SQLite to verify it (`PRAGMA integrity_check`) and compares every
table's row count with the database as it was at that moment. A copy that fails is deleted and the
command says so instead. On PostgreSQL the copy is a plain `pg_dump` file (`.sql`), checked for its
"dump complete" line and every table.

`--to DIR` also copies it to DIR (made if missing) and compares the two byte for byte (size and
SHA-256) before it says `Copied to ... and checked`. `--keep` applies there too, to files named like
these copies only. `NEXTBOX_BACKUP_TO=DIR` in `.env` does the same without typing `--to`, also for the
nightly copy (run `scripts/install.sh` again after setting it). A folder inside the data folder, `/`,
one it can't write in, or an unplugged USB stick is refused in one sentence.

A nightly copy is one command away, and off until you run it (README "Backups"):
`systemctl --user enable --now nextbox-backup.timer`. `nextbox doctor` says when the last copy was made.

**Putting a backup back** (the same command for SQLite and PostgreSQL):

```bash
systemctl --user stop nextbox                                   # it refuses while Next Box runs
.venv/bin/nextbox db restore ~/.local/share/nextbox/backups/nextbox-20261216-172448.sql
systemctl --user start nextbox
```

It checks the backup first (a `.db` copy must pass SQLite's integrity check; a `.sql` copy must end with
pg_dump's "dump complete" line) and shows both sides, `Current database (PostgreSQL): 23 tables, 1,204 rows` and
`Backup ...: 21 tables, 277 rows (checked)`, then asks you to type `RESTORE` (`--yes` skips the question). Before
it changes anything it makes a safety copy of the current database in `backups/`
(`nextbox-before-restore-<time>`, which `--keep` never counts or removes) and prints the command that puts it
back, so a restore can be undone. A new, empty database has nothing to copy (`Current database: none yet`).
It refuses while Next Box runs (systemd says so, or the web app answers on this computer), and says so when it
can't ask systemd. Then:
- **SQLite:** the backup is copied next to `nextbox.db`, checked, and put in its place (the old `-wal` and
  `-shm` files go: the safety copy has what was in them).
- **PostgreSQL:** one `psql` run, all or nothing: Next Box's tables are dropped and the dump is run in one
  transaction, so if anything goes wrong nothing has changed. It signs in as `DATABASE_URL`'s user (the password
  only in `PGPASSWORD`), so the tables belong to Next Box's own user. It needs `psql`:
  `sudo apt install postgresql-client`.

Afterwards it counts every table again and says `Restored ...: 21 tables, 277 rows, the same as the backup.`, or
which tables differ. A backup from an older Next Box is fine: tables added since (2.3.0 had no `print_jobs`) are
made, empty, when Next Box starts. It never prints the database's address or password.

Also keep `secret.key`, which is next to the database. Without it, the to-do app connections
saved in the backup can't be unlocked.

Moving to another computer is different from a backup: `nextbox move pack` puts the database (as one
SQLite file, even from PostgreSQL), `secret.key` and `.env` into one file locked with a passphrase, and
`nextbox move unpack` on the new computer checks it and puts it all in place. The scripts do every step:
README "Move Next Box to another PC".

## 12. Later: PostgreSQL

SQLite is perfect for one computer. A shared cloud server would use **PostgreSQL**, a database
that runs as its own server. Next Box already supports it: set
`DATABASE_URL=postgresql://user:password@host/dbname` and the same code uses it. Every query in
this guide works there too, except the JSON functions (`record->>'reason'` instead of
`json_extract`) and the date helpers.

## 13. Your own PostgreSQL server

SQLite is a file. **PostgreSQL** is a database *server*: a program that runs all the time, has its
own logins, and lets many apps connect at once. Most real products use it, and the cloud services
you'd use later (Supabase, Neon, AWS RDS, Google Cloud SQL) all run PostgreSQL, so everything here
carries over.

**Switch Next Box to it** (one time, about 5 minutes):

```bash
cd ~/next-box
scripts/setup-postgres.sh
```

It installs PostgreSQL, creates a login called `nextbox` and two databases (`nextbox` for real,
`nextbox_practice` for practice), copies everything from your SQLite file, and puts
`DATABASE_URL` in `.env`. Your SQLite file stays where it was, as a backup.

**Three ways in:**

| Tool | How |
|---|---|
| `nextbox db` | same commands as before: `nextbox db demo`, `nextbox db sql --practice "..."` |
| `psql` | `psql -h 127.0.0.1 -U nextbox nextbox_practice` (password: the one in `DATABASE_URL` in `.env`) |
| pgAdmin or DBeaver | free apps; connect to host `127.0.0.1`, port `5432`, user `nextbox` |

**psql survival kit** (these backslash commands are psql's own, not SQL):

```text
\dt              list tables              \d users        columns and indexes of a table
\x               tall/wide output toggle  \timing         show how long each query takes
\l               list databases           \c nextbox      switch database
\q               quit                     ;               every SQL statement ends with one
```

**Same ideas, different spelling.** The lessons above use SQLite. On PostgreSQL:

| SQLite | PostgreSQL |
|---|---|
| `json_extract(record, '$.reason')` | `record->>'reason'` |
| `json_array_length(json_extract(record, '$.manifest'))` | `json_array_length(record->'manifest')` |
| `datetime(ts, 'unixepoch', 'localtime')` | `to_timestamp(ts)` |
| `date('now', '-7 days')` | `(CURRENT_DATE - 7)::text` |
| `substr(created_at, 1, 10)` | `left(created_at, 10)` (substr works too) |
| `EXPLAIN QUERY PLAN SELECT ...` | `EXPLAIN SELECT ...` (or `EXPLAIN ANALYZE` to run it and time it) |
| `beta = 1` | `beta = true` |

For example, lesson 7's "reasons" query on PostgreSQL:

```sql
SELECT record->>'reason' AS reason, COUNT(*) AS tickets
FROM tickets GROUP BY reason ORDER BY tickets DESC;
```

And something new, your built-in to-do lists (the `tasks` table):

```sql
SELECT owner, COUNT(*) FILTER (WHERE done_at IS NULL) AS open, COUNT(done_at) AS done
FROM tasks GROUP BY owner ORDER BY open DESC;
```

**Things PostgreSQL does that SQLite doesn't (try them on the practice database):**
- **Real users and permissions.** `\du` lists logins. A real product gives the app a login that
  can only touch its own database.
- **Strict types.** `SELECT '2026-13-45'::date;` is an error, not a strange string.
- **Many connections at once**, with row locking: Next Box locks a read-back while it's confirmed,
  so two taps can't both delete the same task.
- **`pg_dump`**: `nextbox db backup` now writes a `.sql` file you can open and read. Put one back with
  `nextbox db restore backups/nextbox-....sql` (Next Box stopped; see Backups above). By hand, `psql` into an
  empty database works too: `psql -h 127.0.0.1 -U nextbox nextbox_practice < backups/nextbox-....sql`.

**Going live later:** a cloud provider gives you a `postgresql://...` address. You'd run
`nextbox db copy-to <that address>` to move your data, put the address in `DATABASE_URL`, and
that's it: same tables, same queries.

## Cheat sheet

```text
SELECT cols FROM t WHERE ... GROUP BY ... HAVING ... ORDER BY ... LIMIT n
JOIN other o ON o.id = t.other_id          LEFT JOIN keeps unmatched rows
COUNT(*)  SUM(x)  AVG(x)  MIN(x)  MAX(x)    AS gives a column a name
INSERT INTO t (a, b) VALUES (1, 2)          UPDATE t SET a = 1 WHERE ...    DELETE FROM t WHERE ...
BEGIN; ... COMMIT;  (or ROLLBACK;)          EXPLAIN QUERY PLAN <query>
json_extract(col, '$.key')                  datetime(ts, 'unixepoch', 'localtime')
```
