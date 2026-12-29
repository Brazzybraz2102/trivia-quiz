# Next Box

Print your to-do list on a thermal label printer. Mark it up with a pen, snap a photo, and the
changes go back to your list. Everything runs on your desktop: on your home network, or online
through your own Cloudflare Tunnel (see [Online](#online-at-nextboxbraznarkelcom-cloudflare-tunnel)),
or at a hosting company (see [Hosted on Render](#hosted-on-render) and `DEPLOY.md`).

**Printers:**
- Brother QL / PT
- ESC/POS receipt printers: Epson, Star and most 58/80 mm models
- ZPL label printers: Zebra and compatibles
- TSPL label printers: TSC, Munbyn, iDPRT, Xprinter
- any printer installed on the computer, through CUPS: Dymo, Rollo, USB printers

Bluetooth-only phone printers like Phomemo and Niimbot can't be used: they keep how they work private.

Load different **label colors** in different printers and send each kind of ticket to its color.
The default sends overdue tasks to red labels.

Everyone gets **My list**, built in, and can link **their own** to-do app if they like:
- **Todoist**, **Notion** (a to-do database), **Asana** and **monday.com**
- **any CalDAV task list**: Nextcloud Tasks, Fastmail, Synology, Zoho, Radicale, DAVx⁵, and older
  iCloud Reminders lists
- **Google Tasks**, **Microsoft To Do** and **TickTick**, after a one-time owner setup

Apple Reminders (current lists), Things, Any.do and Google Keep don't allow other apps to connect.
The full list, and calendars: [Which apps and calendars work](#which-apps-and-calendars-work).

## Install on the desktop (about 15 minutes)

You'll need:
- your label printer switched on and on the same Wi-Fi as the computer. You don't need its address:
  Next Box finds it for you (see step 5)
- an Anthropic API key, for Snap (marks and handwriting) and the AI helpers (console.anthropic.com →
  API keys). Without it Snap and the AI helpers are off and the app says so.

Everyone connects their own to-do app later, from the web app.

### 1. Get the code
```bash
cd ~/Desktop/"custom projects"
git clone -b release https://github.com/brazzybraz2102/trivia-quiz.git next-box-src
cp -r next-box-src/next-box ./next-box && rm -rf next-box-src
cd next-box
```
The `-b claude/...` part picks the branch of the code. It's typed out here only because nothing is on the PC
yet. From then on the one-line file `RELEASE` in the Next Box folder names the branch, and `scripts/update.sh`
(and the line `move-out.sh` prints for a new PC) read it from there, so you never type it again. Once a
`release` branch exists, that file will say `release`, and so will the install lines in this README: `release`
only gets code that passed every check (the tests, and a look by Mike), so an update can't bring in
half-finished work. Until then, `RELEASE` names the branch above.

### 2. Install and fill in secrets
```bash
sudo apt install -y python3-venv wl-clipboard libnotify-bin   # Fedora: sudo dnf install python3 wl-clipboard libnotify
scripts/install.sh          # builds everything, makes your NEXTBOX_KEY, starts the service
.venv/bin/nextbox doctor    # checks it all and says what to fix
```
Next Box needs Python 3.11 or newer. Ubuntu 24.04 and Debian 12 have it. On Ubuntu 22.04 also run
`sudo apt install -y python3.11 python3.11-venv`: `install.sh` then uses that one.
Later, when you have it, put `ANTHROPIC_API_KEY` (for Snap and the AI helpers) in `.env` with
`nano .env`. When you're ready to print, delete the `NEXTBOX_DRY_RUN=1` line there and run
`systemctl --user restart nextbox`. Until then Next Box makes previews instead of printing.
Your printer is added in the web app (step 5). No label printer? Delete the `PRINTER_IP` line: everyone
can still **Print on paper**.

`install.sh` also adds iPhone (HEIC) photo support for Snap (the `heic` extra, `pillow-heif`). If
that can't be installed on your computer, it says so and carries on; people then send JPEGs
(on an iPhone: Settings app → Camera → Formats → Most Compatible).

### 3. Create your accounts
Keep running Next Box separate from using it: one admin account that always stays in charge, and
your everyday account.
```bash
.venv/bin/nextbox user add usersuperadmin superadmin   # the admin view
.venv/bin/nextbox user protect usersuperadmin          # it always stays a superadmin
.venv/bin/nextbox user add mike user                   # your everyday account
.venv/bin/nextbox user owner mike                      # Home Assistant prints Mike's list
```
Linking Todoist is optional: Settings → Linked app, or `nextbox connect mike todoist`.

### Let other people in to test
Sign in as `usersuperadmin` → **Admin → Invite people** → **Make invite**, and send them the
link or code. It works once. Tick "their own household" if they should get their own list and
printers instead of joining yours. From the computer: `.venv/bin/nextbox invite --beta --note "Sam"`.
People in other households can't print on your printer; they see previews until their household
adds its own.
For now, friends print from their own device: **Print on paper**, or **Save label image** for their label
printer's app, since this computer can't reach a printer at their home.

### Move to PostgreSQL (recommended for learning databases)
```bash
scripts/setup-postgres.sh
```
Installs the free PostgreSQL database server, copies everything over and switches Next Box to it.
See `DATABASE.md` lesson 13.

### 4. Check it without printing
```bash
.venv/bin/nextbox status                 # want "printer_reachable": true
.venv/bin/nextbox --dry-run today        # prints a PNG path; open it to see the label
xdg-open "$(.venv/bin/nextbox --dry-run --json today | python3 -c 'import sys,json;print(json.load(sys.stdin)["png"])')"
```
After a code change, `scripts/check.sh` runs every test Next Box has (about 10 minutes), previews only: nothing
prints and nothing leaves this PC. The same checks run on GitHub for every change.

### 5. Add your printer, then the first real print
Sign in to the web app as the admin, then **Settings → Add a printer and follow the steps**:
1. **What kind of printer?** Tap Brother label printer (or another kind).
2. **Find your printer.** Next Box searches your Wi-Fi by itself and picks it (for example
   "Brother QL-1110NWB · 192.168.68.110"). Not found? Type its address: print the printer's settings
   page (on a QL-1110NWB hold the Cutter button for 2 seconds; other printers have an info button for
   it), or look for a name starting with BRW in your router's list.
3. **Which labels are in it?** A Brother says which roll is loaded ("Your printer says: 102 × 152 mm
   labels (4 × 6 in). Use this?"). Tap Yes, or pick the roll from the list.
4. **Name it.** "Label printer" is filled in for you. Tap **Save printer**.
5. **Try it.** It says if anything would stop a print (Always preview only, `NEXTBOX_DRY_RUN=1`,
   printing paused) and how to fix it, then **Print a test label** asks "Send this to the printer?".
   If no label comes out, it asks what happened and takes you back to the right step.

Then, from the computer:
```bash
.venv/bin/nextbox today
```
If it comes out faint, cramped or rotated, tell Claude and it'll tune `nextbox/render.py`.

### 6. Run it as a service (starts at boot)
```bash
scripts/install.sh          # already done in step 2 if you ran it there; safe to run again
```
The install script ends by printing the web app address, `http://<desktop-ip>:8787/app`. Open
that on any phone or laptop on your Wi-Fi and sign in. You stay signed in for 30 days per device.
It also sets up a nightly backup of the database, which stays **off** until you turn it on yourself
(one command: see [Backups](#backups-a-copy-every-night-off-until-you-turn-it-on)).

The first account you create is the **superadmin**, which is you. After that, add people from
the web app (**Users → Add a person**; a household admin uses **Admin → Add someone**). They get a
one-time password and pick their own when they first sign in. Or hand out a code from
**Admin → Invite people**, and they join with it. There's no open sign-up.

| Role | Can do |
|---|---|
| user | print, read back, their own Settings, send and read anonymous feedback |
| admin | support: add people, reset passwords, turn accounts off/on, sign people out, mark beta testers, see activity |
| superadmin | debug: everything above, plus roles, per-user debug mode, diagnostics, the error log, debug bundles, pause all printing, auto-print switch, banner, and moderating the feedback board (reply, set a status, hide; the board never shows who wrote a post) |

If you're ever locked out of the web app, fix it from the desktop:
| Want | Run |
|---|---|
| Add someone | `nextbox user add <name> [user\|admin\|superadmin]` |
| Change a password (signs out their devices) | `nextbox user passwd <name>` |
| Change a role | `nextbox user role <name> admin` |
| Turn an account off/on | `nextbox user disable <name>` / `nextbox user enable <name>` |
| Remove someone | `nextbox user remove <name>` |
| See accounts | `nextbox user list` |

### Managing everyone (super admin)
The **Users** tab (superadmins only) lists every person in every household. Search, filter by
role or status, or tap a number at the top (Turned off, Beta testers, Had errors...). **Manage**
opens one person: change their email, role or household, turn them off, reset their password,
sign them out everywhere, reset their settings, unlink their to-do app, see their recent activity
and devices, or delete them (type their username to confirm). Tick several people to sign out,
turn off/on, or change beta for all of them at once. **Export CSV** downloads the list.

### Helping a beta tester
1. Admin tab: mark them **beta**. Everyone has a **Send feedback** button on every screen, guided
   or open-ended.
2. Problems show up on the **Feedback board** for everyone, without names. Set a status and reply
   publicly. If you need to know who sent a post (for example, to look at their errors), a
   superadmin taps **Who sent this?**. That's recorded in the audit log. The private details,
   including any errors the person chose to attach, live only in the `feedback_identities` table.
   **Activity** (Admin tab) shows what a person did.
3. For anything odd, a superadmin turns on **Debug** for that person, asks them to repeat it, then:
   - looks at the **Debug tab → Event log** (filter by their name)
   - or downloads their **Debug bundle** and hands it to Claude
4. To stop real prints while you investigate, use **Debug tab → Pause all printing**.

Everyone can link their own to-do app under **Settings → Linked app**. Tokens and passwords
are checked first, then stored encrypted. Each person sees and prints only their own tasks and
tickets. Home Assistant and the hotkey use the owner's app (the first superadmin, which is you).
The key that encrypts those secrets is `secret.key` in the data folder, so back up the whole
folder, not just `.env`.

### 7. Hotkey: copy text, press a key, it's a task with a ticket
```bash
scripts/hotkey.sh '<Super><Shift>t' --dry-run   # try it safely first
scripts/hotkey.sh '<Super><Shift>t'             # then for real
```

### 8. Home Assistant
1. Copy `ha/nextbox.yaml` to `<ha config>/packages/nextbox.yaml`, and make sure
   `configuration.yaml` has `homeassistant: { packages: !include_dir_named packages }`.
2. Add `nextbox_print_today_url: http://<desktop-ip>:8787/print/today` and `nextbox_key: ...` to `secrets.yaml`.
   (Moved Next Box to another PC? Only this address changes: see [Move Next Box to another PC](#move-next-box-to-another-pc).)
   After any change to `secrets.yaml`, restart Home Assistant (Settings → System → Restart): a YAML
   reload isn't enough to be sure the new address is used.
3. Replace `binary_sensor.CHANGEME_office_presence` and `input_button.CHANGEME_nextbox_button`
   with your entity IDs, then reload YAML.
4. Test that the guard works. The first call prints, the second returns `skipped`:
   ```bash
   curl -XPOST -H "X-NextBox-Key: $KEY" -H 'content-type: application/json' \
        -d '{"source":"auto","dry_run":true}' http://localhost:8787/print/today
   ```
   Run it twice. Dry-run and real auto prints are tracked separately, so this test doesn't use up
   the real print for the day.

## Printers and label colors
- **Adding printers (admins):** **Settings → Add a printer and follow the steps** (also on Get started
  and in **Admin → Printers**). Next Box searches your network for the printer (Bonjour), asks a Brother
  which roll is loaded, works out the print width itself, and ends with a test print that asks first.
  Nothing to type but a name. **Edit** on a printer runs the same steps again from "Which labels are in it?"
  (do that when you swap a roll). Searching and reading the roll only work for printers on the Next Box
  computer's own network, so they're for staff and Home's admins.
- **A printer set up on this computer (new in 2.6.0, the universal way):** add your printer to Ubuntu once,
  and Next Box prints to it through Ubuntu's own printing (CUPS), which knows AirPrint, IPP Everywhere and
  printer drivers. Open **Settings → Printers** on the Next Box computer: an AirPrint printer on your Wi-Fi
  (like a Brother QL-1110NWB) usually shows up there by itself; if not, tap **Add** and pick it. Then:
  ```bash
  .venv/bin/nextbox printers system                              # its name here, and the label sizes it has
  .venv/bin/nextbox printers system --caps Brother_QL_1110NWB    # everything it says it can do
  ```
  Both only ask; nothing prints. A printer it can see but that isn't added yet is listed with the one
  command that adds it (`lpadmin -p … -E -v … -m everywhere`), for you to run if you like. Then in Next Box,
  **Add a printer → A printer this computer can already print to (recommended)**: pick it from the list, check
  the paper and style it picked from what the printer said (a 62 mm roll, a label size or Letter/A4; black
  dots, gray or color), name it, and try the test print (it asks first). The label size comes from the printer.
  Every ticket also has **Print from this device**: the label as a PDF at its own size, for your phone's or
  computer's Print (AirPrint, Mopria) straight to the label printer; on a hosted Next Box that's the way to print. Each label goes to it as a PDF of exactly the label's size
  (62 mm × as long as the ticket on a continuous roll, 62 × 100 mm on die-cut labels, the whole page on Letter
  or A4), never scaled, and black-only label printers get sharp black dots (text crisp, photos dithered).
  `nextbox doctor` says whether Ubuntu's printing is running and if the printer stopped taking jobs.
- **Advanced (type everything yourself):** the full form is still in **Admin → Printers**, for an address
  like `/dev/usb/lp0` or a CUPS printer name, a model the steps don't list, or a print width in dots.
  Use **Test (preview)** first, then **Test print**.
- **Brother label size:** the steps read it from the printer. To check it yourself, type the printer's
  address into a browser: its own web page shows **Media Type** (for example
  `102mm x 152mm / 4.0" x 6.0"` is the 4x6 shipping-label roll, "102 × 152 mm labels").
  The sticker on the roll says it too. If the Label size doesn't match the roll, a Brother stops
  with a flashing red light and stops answering: switch it off and on, then fix the Label size.
  On die-cut labels (fixed-size labels like 4x6 or 62 × 29) a short ticket fills the top of one
  label, one a little too long is shrunk to fit, and a longer one carries on onto the next labels,
  split between lines, each label marked "1/3", "2/3", ... with the ticket's #code, so you can snap
  any of them. The preview shows the labels as they'll come out.
- **Choosing colors (everyone):** **Settings → Printers & label colors** sets which color each
  kind of ticket uses: overdue, urgent, daily list, lists, single tasks, notes, new tasks.
  **Overdue tasks on their own ticket** splits today's list, so expired tasks come out on red.
- **No printer with that color loaded?** The ticket goes to your usual printer and the app tells
  you why.
- **Printing is the default:** "Preview only" starts unticked and every real print asks "Send this to the
  printer?" first; with no printer, Settings says **No printer added** and who can add one.
- **Brother QL with a black+red roll (DK-22251):** tick "Black + red roll" and overdue tags print
  in red ink.
- **Hardware testing so far:** only the Brother QL path has been used with a real printer. The
  other drivers are built from their published command sets and tested by checking the bytes they
  produce. Do a Test print when you add one.

## What you can see as the admin
Everyone sees a notice on their first sign-in, and their "I understand" is recorded:
- **The notice says:** you can see their tickets (including the tasks on them), read-backs,
  settings and activity.
- **Your view:** **Usage** (super admin) shows per-person activity, tickets by kind, read-back
  results, settings and label colors. **View tickets** shows the actual tickets.
- **What stays private:** to-do app passwords and tokens are never visible. Feedback stays
  anonymous; only "Who sent this?" reveals a sender, and that's audited. Journals, friends and the
  notes friends send each other are never shown to you either (see "Friends and notes").

The small mark at the bottom of every page shows the version and build. Change its wording with
`NEXTBOX_CREDIT` in `.env`.

## My list, stickers and ADHD helpers
Next Box has its own to-do list, so it works without Todoist. Open the web app on your phone:
**My list** is the first screen.

- **Just one thing** at the top: the one task to do now, with its next tiny step. Tap **Done ✓**
  (or **Step done ✓**), **→ Tomorrow**, **Print just this**, **Break it down**, **⏱ Start 5 min**,
  or **Not now** to see the next one.
- **Brain dump**: type everything on your mind, one per line. Shortcuts are optional:
  `#errand` tag, `!` urgent, `tomorrow` / `fri`, `3pm`, `~15m` how long, `every day`.
- **Edit** a task to add tiny steps (the first one should take two minutes), a time, a repeat or tags.
- **Stickers**: one small label per task, to stick on the bill, the door, the car keys.
  **Tear-off strips**: one label you cut into strips. Pick tasks with the boxes on the left, or
  pick nothing to print today's.
- **Tags & colors** (Settings): each tag has a color. Stickers go to the printer loaded with that
  color of labels. On plain white labels each color prints as its own pattern (red is solid black,
  yellow is dots, blue is stripes...), so you can still tell them apart at a glance.
- The **daily label** shows 5 tasks at most, the next tiny step under each, gentle wording and
  yesterday's wins. Change any of it under Settings → Focus & ADHD helpers.
- **Break it down** (on Just one thing, a task's Edit and each slug): an AI helper suggests 3-6 tiny
  first steps. Tick the ones you want, change the words, then Save (Undo is right there). A linked
  app's task isn't changed: add the steps to My list as a new task, or print them on a Just one thing
  card. **Look back on my week** (Journal) writes a short, kind note about your week; your journal
  notes go only if you tick "Include my journal notes", and nothing is kept unless you tap Save to my
  journal. Both need `ANTHROPIC_API_KEY` in `.env` and only run when tapped (20 an hour per person).
  Without the key their buttons don't show, and Look back on my week says what's missing (to a
  superadmin: how to add the key). Turn them off under Settings → Focus → AI helpers.

Linking Todoist or a CalDAV app (Settings) is optional: its tasks show up next to yours and stay
in that app.

Colored labels for the QL-1110NWB: it prints black only, so color comes from the roll. Brother
makes 62 mm yellow film tape (DK-22606). Other colors come from third-party 62 mm DK-compatible
rolls; check the listing says it fits the QL-1100/1110. Add each loaded roll as a printer (Settings → Add a printer) with its label color.

From the command line:
```bash
.venv/bin/nextbox add "Pay water bill #urgent today ~15m" "Call dentist fri 10am"
.venv/bin/nextbox --dry-run stickers          # today's tasks, one sticker each
.venv/bin/nextbox --dry-run strips '#errand'  # tear-off strips for a tag
.venv/bin/nextbox --dry-run focus             # Just one thing
.venv/bin/nextbox doctor                      # checks the setup and says what to fix
```

## Hosted on Render
Next Box can run at a hosting company instead of on a computer at home: Render builds it from the
code (the Blueprint `render.yaml`), gives it a PostgreSQL database, and `nextbox.braznarkel.com` points
there. `DEPLOY.md` is the step-by-step guide: the Render account, the Blueprint, moving the data over
from the home server (`scripts/cloud-migrate.sh`, which copies everything into the empty hosted
database through a hidden prompt and never shows the address), the domain, testers, costs, and what to
do with the home server afterwards. On a hosted Next Box (`NEXTBOX_HOSTED=1`) there is no printer and
no home network: everyone prints from their phone with **Print on paper** or **Save label image**, and
the shared `NEXTBOX_KEY` is refused.

## Online at nextbox.braznarkel.com (Cloudflare Tunnel)
There are two ways to be online: a Cloudflare Tunnel from a computer at home (this section), or hosted
at Render (`DEPLOY.md`, above). Either way testers open `https://nextbox.braznarkel.com` on their
phones. With the tunnel, Cloudflare carries it to this computer; nothing on your router changes. The
shared `NEXTBOX_KEY` (Home Assistant) only works on the home network, the API explorer is off
(`NEXTBOX_API_DOCS=1` turns it on), and sign-in limits use each visitor's real address.

Cloudflare renames things now and then. These are the names in late 2026, with the old ones in
parentheses once: the tunnels are under **Zero Trust → Networks → Tunnels** (newer dashboards:
**Networking → Tunnels**); a tunnel's page has the tabs **Overview**, **Routes** and **Live logs**;
the install command is under **Replicas → + Add a replica**; the addresses are on the **Routes** tab
(**Published application routes**; it used to be called Public Hostname, on a page called Configure);
and the **Refresh token** box has the **Rotate token** button.

1. dash.cloudflare.com → **Zero Trust → Networks → Tunnels** → **Create a tunnel** → Cloudflared →
   name it after this PC (yours is called `Braznarkel`).
2. On the tunnel's page, under **Replicas**, click **+ Add a replica** and choose **Debian**, 64-bit.
   It shows an install command with a long token (`eyJ...`) at its end. Leave that page open. Don't
   run that command, and don't paste it anywhere else: the token is a secret, and a command pasted
   into a terminal stays in its history. It only ever goes into `go-online.sh`'s hidden prompt (step 4).
3. **Routes → Add route → Published application**: subdomain `nextbox`, domain `braznarkel.com`, type
   `HTTP`, URL `localhost:8787` → Save.
4. In a terminal on this PC:
   ```bash
   ~/.local/share/nextbox/app/scripts/go-online.sh
   ```
   It installs `cloudflared` (from pkg.cloudflare.com), asks you to paste the command from step 2
   (nothing shows while you paste; that's on purpose), installs the tunnel as a service that starts
   at boot, adds these two lines to `.env` and restarts Next Box:
   ```
   NEXTBOX_PUBLIC_URL=https://nextbox.braznarkel.com
   NEXTBOX_HOSTING=Cloudflare
   ```
   (`NEXTBOX_HOSTING` names Cloudflare on the Privacy and About pages, since it now carries everyone's
   traffic.) Then it checks from the internet that `https://nextbox.braznarkel.com` really reaches
   Next Box on this PC, and if not, says what the answer means (another PC still on the tunnel, no PC
   connected, a wrong route, no internet here) and what to do. A tunnel service already on this PC is
   handled: Next Box's own (also one left from an earlier try, or one whose token was rotated since)
   is replaced with the pasted command; a tunnel for something else is asked about, and Next Box's
   address then goes onto that one.
5. Open `https://nextbox.braznarkel.com/app/` on your phone with Wi-Fi off. In the dashboard, the
   tunnel's **Replicas** table must list only this PC.

Where the token lives: `cloudflared` keeps it in `/etc/cloudflared` (readable by root only), and
sudo's own log line holds the install command; fine on a single-user PC. Pasted the token somewhere
else by mistake (a chat, a note, a terminal)? On the tunnel's page click **Rotate token**: the old
token stops working for new connections (a tunnel that's already running keeps going until it
restarts, so turn that one off by hand: `sudo systemctl disable --now cloudflared` there). Then
**+ Add a replica** again and run `go-online.sh` again with the new command. A token that went into a
terminal is in that PC's shell history: `sed -i '/eyJ/d' ~/.bash_history; history -c` there.

`cloudflared` from apt doesn't update itself. Now and then:
`sudo apt-get update && sudo apt-get install --only-upgrade cloudflared && sudo systemctl restart cloudflared`

Later projects: add another route to the same tunnel (e.g. `next` → `localhost:9000`).

## Which apps and calendars work
| App | How people connect | Works today? |
|---|---|---|
| Next Box's own list | built in | yes |
| Todoist | paste an API token | yes |
| Notion (a to-do database) | paste an integration token + the database link | yes |
| Asana (tasks assigned to you) | paste a personal access token | yes |
| monday.com (items assigned to you, on boards with a person, a date and a status column) | paste a personal API token (optional: one board's link) | yes |
| Nextcloud, Fastmail, Synology, Zoho task lists | CalDAV address + app password | yes |
| Google Tasks | Sign in with Google | after the owner setup below |
| Microsoft To Do (Outlook tasks) | Sign in with Microsoft | after the owner setup below |
| TickTick | Sign in with TickTick | after the owner setup below |
| ClickUp, Trello | not yet: tap "Ask for it" under Settings → Linked app → Other apps | use My list |
| Apple Reminders, Things, Any.do, Google Keep | not possible: these apps don't let other apps in | use My list |

| Calendar | How | Works today? |
|---|---|---|
| Google Calendar, Outlook, iCloud, Proton, Yahoo, Fastmail... | paste the calendar's subscription (.ics) link | yes |
| iCloud, Fastmail, Nextcloud | CalDAV account (iCloud: app-specific password) | yes |
| Google Calendar, Outlook / Microsoft 365 | Sign in with Google / Microsoft | after the owner setup below |

Each person links one to-do app and up to 8 calendars (Settings). Calendars are read-only: today's
events show on My list and print in a SCHEDULE box at the top of the daily label.

### Sign-in apps: one-time owner setup
"Sign in with Google / Microsoft / TickTick" needs Next Box registered with each company (free)
and a public https address for the sign-in to return to, so do this after the Cloudflare address
works. In `.env` set `NEXTBOX_PUBLIC_URL=https://nextbox.<your domain>`, then for each one you want:

- **Google** (Tasks + Calendar): console.cloud.google.com → new project → enable *Google Tasks API*
  and *Google Calendar API* → OAuth consent screen (External, add your testers' emails as test
  users) → Credentials → OAuth client ID → Web application → Authorized redirect URI
  `https://nextbox.<your domain>/connect/google/callback`. Put the id and secret in `.env` as
  `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
- **Microsoft** (To Do + Outlook Calendar): entra.microsoft.com → App registrations → New
  registration → "Accounts in any organizational directory and personal Microsoft accounts" →
  Redirect URI (Web) `https://nextbox.<your domain>/connect/microsoft/callback` → Certificates &
  secrets → New client secret. `.env`: `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`.
- **TickTick**: developer.ticktick.com → Manage Apps → New App → OAuth redirect URL
  `https://nextbox.<your domain>/connect/ticktick/callback`. `.env`: `TICKTICK_CLIENT_ID`, `TICKTICK_CLIENT_SECRET`.

Then `systemctl --user restart nextbox` and `.venv/bin/nextbox doctor` shows which are on.

## Standard app pages
- **Privacy Policy** (`/app/privacy.html`), **Terms of Use** (`/app/terms.html`), **About and contact**
  (`/app/about.html`), **Help** (`/app/guide.html`), and a friendly "page not found". Linked from the
  sign-in page, the footer and the More menu. Plain-language drafts: have a lawyer review them before
  you charge money.
- Set who runs it and how to reach you in `.env`: `NEXTBOX_OPERATOR=Braznarkel` and
  `NEXTBOX_CONTACT=mike@braznarkel.com`.
- Joining needs "I agree to the Terms of Use and Privacy Policy" (recorded with the sign-up).
- On phones: a bottom tab bar (My list, Print, Snap, Journal, More) like other apps; an offline notice
  when the connection drops.

## Print on any printer
Every ticket, sticker set and card has a **Print on paper** button. It opens a PDF laid out on US
Letter, A4, or a journal page size, A5 or half letter (Settings → Printing), that people print the normal way from their phone or computer.
Stickers keep their real label size in a grid with cut lines, so full-sheet sticker paper (Avery
5165 / L7167 or similar) becomes a sheet of stickers. Lists and cards print 3.5 inches wide and
continue on the next page if they're long, breaking between tasks so each task stays with its box.
Next Box never sends these to a printer itself: the person prints them.
Next to it, **Save label image** downloads the label as a PNG (stickers: all of them in one tall
image) to open in a label printer's own app, like Brother iPrint&Label. It never prints anything.
Printing from a phone straight to a label printer (AirPrint on iPhone, Mopria on Android)? The same PDF at
the label's own size is `/printed/<code>/pdf?fit=label` (62 mm wide, as long as the ticket; add
`&width_mm=62&height_mm=100` for 62 × 100 mm labels), so the phone's print dialog doesn't shrink it onto a page.

## The journal (the daily routine)
Print today's label, stick it on the **left page** of a paper journal, work the list, and write
notes about the day on the **right page**. Then **Snap** both pages in one photo:
- the marks update your list, as always;
- the handwritten notes are typed out (AI vision) and saved as that day's **journal page**, with
  the photo, so a lost notebook is never a lost record;
- the **Journal** tab shows each day's pages, the week's **wins**, and **slugs**: tasks that keep
  sliding (moved 3+ times or waiting 7+ days). Slugs also print "slid 3×" on the daily label.

Journal mode (Settings → Focus, on by default) adds a "Today's win" line to the daily label and keeps
every snapped photo. With it off, a photo is kept only when it has handwriting (notes or a win), as
that day's journal page. Paper sizes include **A5** and **half letter** for printing the day's list on a
regular printer and pasting it in. Journal pages are private: admins can't read them, and `nextbox db
sql` hides their notes and photos.

Closing the loop:
- **Add lines to my list** (on a Snap result and on every journal page): the page's lines as
  checkboxes, with bullets, `[ ]` boxes and `todo:` lines ticked for you and the date, time and #tags
  Brain dump will read. Only the ticked lines are added.
- **Search your journal** (top of the Journal tab): every word, any order, accents and case ignored.
  Tap a result to open that day.
- **Move to another day** on a page (written after midnight about yesterday), with Undo.
- Each day shows **its ticket** (tap it to see it whole, or Print on paper) and what read-back
  **moved or dropped**.
- **Print my journal page** on a day makes a PDF of that day (photos, notes, wins) for any printer.
- **Download my journal** (Journal tab, Profile, or before deleting your account): a .zip with a folder
  for each day (notes.txt, the photos, wins.txt) or one printable PDF, for everything or the last
  7/30/90/365 days. Each page says when it was snapped or written, with the date when that was another
  day (a label snapped the next morning).

## Snap with a local AI (photos read at home)
Snap normally sends the photo to Anthropic's AI (Claude) to read the marks and the handwriting. If this PC has a
good graphics card, a local AI can read them instead, so journal photos are read at home and never sent to
Anthropic (a photo snapped away from home still comes to Next Box through its secure address). It only works
on a Next Box at home (not a hosted one). The AI helpers (Break it down, Look back on my week) still use
Anthropic either way.

1. Install Ollama (ollama.com) on this PC and get a model that reads pictures, for example
   `ollama pull qwen2.5vl:7b` (on a 16 GB graphics card, a 7-12B vision model is a good start).
2. Add these lines to `.env` with `nano .env`:
   ```
   NEXTBOX_AI=local
   NEXTBOX_LOCAL_VISION_MODEL=qwen2.5vl:7b
   ```
   (`NEXTBOX_LOCAL_AI_URL` is `http://127.0.0.1:11434` unless you set it; it must be this PC or an address on
   your home network.)
3. Try it on one of your own photos. This changes nothing (no task, journal page or read-back is saved), and
   shows what the AI read, how long it took and which AI read it:
   ```
   .venv/bin/nextbox snap try ~/Pictures/journal-page.jpg
   ```
   Not right? Try another model, or `--marks simple` to read with the plain ✓ → ✗ marks.
4. When you're happy: `systemctl --user restart nextbox`. `.venv/bin/nextbox doctor` then says Snap uses the
   local AI and that it answers. To go back to Claude, delete the `NEXTBOX_AI` line and restart.

A local model is slower than the cloud (Snap waits up to 2 minutes) and can read handwriting less well, so
try it with `snap try` first.

**How it reads (`NEXTBOX_LOCAL_READ`).** A small model asked for the whole answer as JSON in one go tends to
lose its place down the rows (and says it's sure anyway); asked in plain words to say each row's task and then
its mark, it does much better. So there are five ways, and you can pick one in `.env`:
- `list` (the default, since 2.5.1): one plain question with the photo, like you'd ask it in a chat: each row's
  task name and the mark in its box (check mark, X, arrow, empty or no box), then the code, the win and the
  notes. Next Box reads the answer itself, so there's no second step to get it wrong. Rows with no box (calendar
  events) are skipped. The model doesn't say how sure it is, so a clear mark shows as 80% sure and anything odd
  (an up arrow, a circle) as an unclear note that changes nothing. Your own marks work too: the question names
  each of them ("X", ">", "slash", "dot"...).
- `two-step`: it first writes a plain list (each row's task words and mark, the code, the notes, the win) from
  the photo, then a second, text-only step turns that list into Next Box's answer. About twice as slow as one
  step.
- `rows`: one step, but it writes each row's task words before its mark.
- `direct`: one step, the answer as it is (how 2.4 read).
- `think`: like `direct`, with the model's thinking on (slower; Snap waits up to 5 minutes).

The task words only keep the model on track: Next Box drops them straight away and never keeps them.
`snap try` shows them, so you can see where it was on the label. To see all five on your own photo:
```
.venv/bin/nextbox snap try ~/Pictures/journal-page.jpg --compare
```
It prints each way's seconds, code and rows ("Row 3: Dentist — done, 95% sure"), and changes nothing. Add
`--with-cloud` to read it with Anthropic's AI too, as a baseline (only with `ANTHROPIC_API_KEY`, and it says
first that the photo goes to Anthropic). Then set the best one, e.g. `NEXTBOX_LOCAL_READ=rows`, and restart.
Something read wrong? Add `--raw` (with or without `--compare`): it also prints what the local AI answered, word
for word, on your screen only (never saved or logged), so you can copy it into a bug report.

**A local AI's marks wait for you.** However sure it says it is, every mark the local AI reads waits on the Snap
screen for Confirm or Skip, like a mark Snap isn't sure of. Once you trust it, add `NEXTBOX_LOCAL_AUTO_APPLY=1`
to `.env` and restart: its sure ✓ and → then apply by themselves, as Claude's do (✗ still always asks).

## Friends and notes
Like Snapchat, but for label printers: friends send each other a note, a doodle, a photo or a heart, and
each one can come out of your printer, only when you tap **Print** and say yes.
- **Add a friend:** everyone has a friend link (copy it, share it, or show its QR code). Opening a friend's
  link asks "Add them?". You can also type someone's exact username. They have to accept; if you both
  asked, you're friends straight away. Friends can be in any household: it's the one way to reach
  someone outside yours, and only once they say yes. Only people who already have a Next Box account
  (invite only, as always) can be friends.
- **Typing a username never says whether that account exists:** the answer is always "If that name is
  right, they'll see your request.", and blocking that name shows only the name typed. Blocking someone
  who asked you looks, on their side, like a quiet no.
- **Send:** a note (up to 280 characters, on a color), a doodle in black ink, a photo with a caption, or a
  heart, to one friend or several. The send screen shows **how it prints**, in black and white.
- **Read:** notes from friends come up full screen, one at a time; swipe up for the next, like video apps
  (new ones first). The buttons on the right: ♥ react, 🖨 Print, ↩ Reply, 🔖 Keep, and ⋯ (Delete for me,
  Block). Your **Sent** list shows Delivered, Seen or Printed, unless your friend turned that off
  (Settings: "Tell friends when I've seen or printed their notes").
- **Printing:** nothing prints by itself, ever. Print goes to your own household's printer (the "Notes
  from friends" label color rule picks which) through the same path as every ticket: dry run, Always
  preview only and the pause all apply. With no printer at your house it offers **Print on paper** and
  **Save label image**. A printed note isn't kept as a ticket, so admins never see it.
- **Private and short-lived:** only the two friends see a note. There's no admin view, notes aren't in
  the activity log or debug bundles, and `nextbox db sql` hides their words and pictures. Notes you didn't
  **Keep** are deleted 30 days after they arrive. Photos lose their location and camera details when
  they're sent. Remove a friend, or **Block** someone (no requests or notes from them), any time.
- **A heart in one tap:** the ♥ next to a friend in Friends sends them one.
- **Limits:** in any 24 hours, 20 friend requests (taking one back still counts), 30 notes to one friend and
  100 in all.
- Download my data includes your friends and your sent and received notes; deleting your account deletes
  them all.

## Getting new people started
- **Quick start page:** `https://nextbox.braznarkel.com/app/guide.html` explains everything in 11 short
  sections. Send it with an invite. It's also linked from the sign-in page and Settings → Help.
- **Get started checklist:** the top of My list shows 9 steps that tick themselves off: brain dump,
  home screen, link an app, add a calendar, printer, first stickers, today's label, mark it and snap
  it, and focus settings (the 5 quick questions, if they were skipped). The optional ones can be skipped. Hide it with **Hide** and bring it back in Settings → Help.
- **Home screen:** Next Box has its own icon and opens full screen when added to the home screen.

## Everyday use
| Want | Do |
|---|---|
| Today's list | web app → Print today, or `nextbox today` |
| A project or filter | `nextbox list '#Groceries'` |
| One task | `nextbox task <id>` |
| A note | `nextbox text "Call Sam back"` |
| Clipboard → to-do app + ticket | your hotkey |
| Read back | Mark ✓ done, → tomorrow or ✗ drop, then web app → Snap → Take a photo → Read back. Deletes and anything uncertain wait for Confirm/Skip. CLI: `nextbox scan photo.jpg`, then `nextbox confirm <scan-id>` |
| Mark it your way | Settings → How you mark your list: Simple, Bullet journal, Paper planner, Fill the box, or your own symbols with your own words (labels print them, Snap reads them) |
| Notes → tasks | Snap result or a journal page → Add lines to my list → tick → Add |
| Add one task with a day, tags and steps | My list → + Add task (Brain dump shows what it understood as you type) |
| Not today | → on the task (or Just one thing → Tomorrow). Undo is in the message |
| Tiny steps | Edit → Tiny steps; tick them on the row ("steps 1/3") or Just one thing → Step done ✓ |
| Find a task | My list → Search my list, or tap a tag |
| Many at once | Pick tasks → ✓ Done, → Tomorrow, Tag… or Delete…. One Undo for all; a task that didn't change is named, with why |
| Skip a repeat once | Edit → Skip this time (or on Just one thing) |
| Find something you wrote | Journal → Search your journal |
| A copy of your journal | Journal → Download my journal (.zip or PDF); one day: Print my journal page |
| A task that won't start | Just one thing, Edit or a slug → Break it down → tick the steps → Save |
| How did my week go? | Journal → Look back on my week (tick "Include my journal notes" if you like) → Save to my journal |
| Fit Next Box to you | New accounts answer 5 quick questions after the notice; any time: Settings → Help → Run setup again |
| Your day in time order | My list → Schedule: calendar events, timed tasks, a Now line and "Next: … in 20 min" |
| Easier reading | Settings → General → Easy-to-read text (screen and printed labels) |
| No surprises | Settings → Focus → Same words every time (opens My list on Schedule) |
| Remember the routine | The card at the top of My list: Print today's label in the morning, Snap your pages in the evening (Settings → Focus → Routine card, and the times) |
| Get going on a task | Just one thing → ⏱ Start 5 min: a countdown with Pause and Stop, a soft chime, then Keep going / Done ✓ / Not now |
| Don't miss a timed task | A note at the top 10 minutes before, with Done, Tomorrow and Snooze (Settings → Focus → Remind me before timed tasks; a notification too if you like) |
| Add something from any screen | The + at the top (or press n) |
| Speech input, or keys pressed by accident | Settings → General → One-key shortcuts off (n, /, g, ? do nothing) |
| From the phone's home screen | Long-press the Next Box icon: Add a task, Snap a page, Print today. Share a photo or text to Next Box from any app |
| Keyboard | Press ? for the list: n add, / search, g then l, p, s or j to switch screens |
| History | web app → Printed, or `nextbox printed` |
| Sign out | web app → Account → Sign out |

## The database (and learning SQL)
Everything Next Box keeps is in one database: accounts, My list and tags, everyone's journal (with
its photos) and wins, printed tickets, scans, printers, feedback and activity. By default that's one
SQLite file, `~/.local/share/nextbox/nextbox.db` (or PostgreSQL, after `scripts/setup-postgres.sh`).
Linked apps' tasks are never kept there; they stay in that app. Back up the whole data folder,
`~/.local/share/nextbox`: it also holds `secret.key`, which unlocks the linked-app passwords.

```bash
.venv/bin/nextbox db where        # where the database is
.venv/bin/nextbox db tables       # what's in it
.venv/bin/nextbox db demo         # build a practice database full of fake data
.venv/bin/nextbox db sql --practice "SELECT username, role FROM users"
.venv/bin/nextbox db backup       # safe copy, even while the service runs
```

`DATABASE.md` is a step-by-step SQL course on the practice database. Queries on the real database
are read-only, and password hashes and to-do app secrets are always hidden.

## Backups: a copy every night (off until you turn it on)
`nextbox db backup` makes a copy of the whole database, safe to run while Next Box is running. It
checks the copy before it says so (the copy opens, and has the same tables and rows as the database
at that moment), and it tells you in plain words:
```
Saved /home/mike/.local/share/nextbox/backups/nextbox-20261201-033000.db
Checked: 21 tables, 4,812 rows, the same as the database.
```
A copy that fails the check is deleted and you're told, so a bad backup never sits there looking good.

`install.sh` also sets up a **nightly backup** (3:30 every night, the newest 14 copies kept), but
leaves it **off**: nothing runs on its own until you say so. To turn it on, on the Next Box computer:
```bash
systemctl --user enable --now nextbox-backup.timer     # on
systemctl --user disable --now nextbox-backup.timer    # off again
```
`nextbox doctor` tells you where things stand: when the last copy was made, whether nightly backups
are on, and the one command to turn them on. If they're on and no copy was made for two days, it
says so as a problem.

The copies live in `~/.local/share/nextbox/backups/` (readable only by you). A backup on the same
disk doesn't help when that disk dies, so put a second copy somewhere else: another disk, a USB
stick, or a folder that syncs to the cloud (Dropbox, Google Drive, Nextcloud):
```bash
.venv/bin/nextbox db backup --to "/media/mike/My USB/nextbox"
```
It makes the folder if it's missing, copies the backup there, checks the copy is the same, byte for
byte, and says so (`Copied to ... and checked`). With `--keep 14` it also keeps only the newest 14
copies in that folder; it never touches any other file there. It refuses a folder inside Next Box's
own folder, the whole disk (`/`), a folder it can't write in, and a USB stick that isn't plugged in,
and tells you why in one sentence.

To have the nightly backup do this too, add one line to `.env` (it's a folder, not a password), then
run `scripts/install.sh` again so the nightly backup is allowed to write there:
```
NEXTBOX_BACKUP_TO=/media/mike/My USB/nextbox
```
If the USB stick is unplugged one night, that night's copy is still made in `backups/`, and
`nextbox doctor` tells you the second folder isn't there. A folder name with spaces is fine.

At a hosting company (`NEXTBOX_HOSTED=1`, DEPLOY.md), `nextbox db backup` still works, but it says
the folder there is temporary: the server's disk is emptied on every restart and deploy, and the
hosting company keeps the database itself. Render's paid databases come with their own backups
(**unverified**: check the database's page on Render). There's no nightly timer there, and doctor
says nothing about backups.

A copy holds everyone's lists, journal pages and photos, so keep it as private as the
computer itself. It does **not** hold `secret.key` (the file that unlocks everyone's linked-app
passwords): back up the whole `~/.local/share/nextbox` folder once to have that too.

**To put a copy back** (SQLite or PostgreSQL, the same steps):
```bash
systemctl --user stop nextbox
~/.local/share/nextbox/app/.venv/bin/nextbox db restore ~/.local/share/nextbox/backups/nextbox-20261216-172448.sql
systemctl --user start nextbox
```
It checks the backup, shows what's in the database now and in the backup, and asks you to type `RESTORE`. It
first saves a safety copy of the database as it is (and prints the command that puts that back), then restores
and counts every table again: `Restored ...: 21 tables, 277 rows, the same as the backup.` A PostgreSQL restore
needs `psql` (`sudo apt install postgresql-client`) and is all or nothing. More in `DATABASE.md` → Backups.

## Status icon in the top bar
A small square in the desktop's top bar shows how Next Box is doing:

| Square | Means |
|---|---|
| Green | All good |
| Yellow | Online, but something needs fixing (a missing key, a printer, a slow or blipped public address, the tunnel's service off) |
| Red | Offline: the service has stopped, the page doesn't answer on this computer, or `NEXTBOX_PUBLIC_URL` didn't answer twice in a row |
| Grey | Still checking (just after you log in) |

Click it for what's wrong and the fix for each, **Open Next Box**, **Check now**, **Show details**
(`nextbox doctor` in a terminal) and **Quit status icon**. You get a pop-up only when it turns red
(also when it's red as you log in), and when it comes back. It checks every minute and runs
`nextbox doctor` every 10 minutes. It never prints a label, never calls the AI and never shows
anything from `.env`. It keeps no log of its own; if `scripts/install-tray.sh` started it, any
warnings from the desktop go to `~/.cache/nextbox-tray/tray.log`.

```bash
scripts/install-tray.sh            # add it (installs what it needs, starts it now and at every login)
scripts/install-tray.sh --remove   # take it away
```
Updates reach it by themselves (it restarts itself on the new version).
It moves with the app: run `scripts/install-tray.sh` on the new PC.
Without a `NEXTBOX_PUBLIC_URL` (home network only), only the checks on this computer decide green
or red. No square in the bar? Turn on **Ubuntu AppIndicators** in the Extensions app (the script
tries to do it for you).

## Update to a new version
A superadmin sees a banner in the web app when a newer version is published. To update, on the Next
Box computer run:
```bash
~/.local/share/nextbox/app/scripts/update.sh
```
It downloads the newest Next Box (the branch named in the `RELEASE` file next to the code) into the same
folder, updates the packages in `.venv`, runs the tests (about 5-10 minutes) and restarts the service. If a
check fails, it says so and leaves Next Box running as it was: run it again, and if it fails the same way,
send Claude the lines it shows. It keeps `.env` (your settings and keys) and the
data folder (`~/.local/share/nextbox`: accounts, lists, journals, tickets and `secret.key`). Then
check it with `~/.local/share/nextbox/app/.venv/bin/nextbox doctor`, whose first line is the version
you now have (`nextbox --version` says it too).

## Move Next Box to another PC
For example from your desktop to the EMNet Server PC. Everything comes along in one locked file:
accounts, lists, journals, printers, settings (`.env`) and `secret.key`. Nothing is deleted on the old
PC until you say so, and you can undo it. About an hour all told, and it's fine to spread it over
days (see "Doing it over several days?").

The new PC needs Linux with Python 3.11 or newer (Ubuntu 24.04 or Debian 12 is easiest), the same
network as your printer and Home Assistant, the same time zone as the old PC, and you logged in as
yourself (on its screen, or with ssh). Step 1 checks all of this before anything changes, except the
printer. Test that on the new PC with your printer's address:
`timeout 3 bash -c '</dev/tcp/192.168.68.110/9100' && echo printer OK || echo "printer NOT reachable"`.
It must say `printer OK` before step 5 (Home Assistant), or the morning print goes nowhere (it's never
retried, on purpose). `NOT reachable`: the printer is off or asleep (press its power button), it has a
new address (print its settings page: on a QL-1110NWB hold the Cutter button for 2 seconds; then Admin →
Printers → Edit in the web app finds it again, and give it a DHCP reservation in your router), or the new
PC's cable is on another network than the printer; `~/next-box/.venv/bin/nextbox doctor` says which.

### 1. On the new PC: get the code and check the PC
Paste this one line (on Fedora, use `sudo dnf install -y git python3` for the first part):
```bash
sudo apt install -y git python3-venv && rm -rf ~/nb-src && git clone --depth 1 -b release https://github.com/brazzybraz2102/trivia-quiz.git ~/nb-src && mkdir -p ~/next-box && cp -a ~/nb-src/next-box/. ~/next-box/ && rm -rf ~/nb-src && ~/next-box/scripts/move-in.sh --check
```
It also works when there's a `~/next-box` already (its `.env` and `.venv` are kept). It ends with
"This PC is ready" or says exactly what to fix, for example:
- Ubuntu 22.04's Python 3.10 is too old: `sudo apt install -y python3.11 python3.11-venv`.
- The clock is on UTC: `sudo timedatectl set-timezone America/New_York` (the old PC's time zone).
  Otherwise "today" and Home Assistant's once-a-day print would change day at the wrong hour.
- Port 8787 is used by another program: don't stop a program you don't know. Add `--port 8788` in step 3.

Nothing is changed by `--check`. Already ran `move-in.sh` on this PC (it said "Next Box has moved to
this PC")? Don't paste this line again: to get a newer Next Box there, run
`~/next-box/scripts/update.sh`, which also reinstalls the packages. (Pasted it anyway? Step 3's line
with the same file notices the newer code and finishes that update.)

### 2. On the old PC: move out
```bash
~/.local/share/nextbox/app/scripts/update.sh && ~/.local/share/nextbox/app/scripts/move-out.sh
```
It gets the newest Next Box first, then says what will happen and asks you to type `MOVE`. Then:
- Next Box stops here and stays off, even after a restart or an update.
- You pick a **passphrase**: three or more random words (it suggests four). You type it again on the
  new PC. Write it down, but not on the USB stick.
- It makes one locked file in your home folder, like `~/nextbox-move-2026-10-27.nbmove`.
- It removes the status square and turns off the internet tunnel here (it may ask for your password).
  First it asks whether that tunnel also carries other websites from this PC. Most don't: press Enter. If
  it does, the tunnel stays on, and it tells you to delete only Next Box's route from it in the
  dashboard and give the new PC a tunnel of its own. If the password prompt was missed, it ends with
  "NOT done yet" and the two lines to run: the tunnel must be off here before the new PC's goes on.
- It ends with **one line to paste on the new PC**.

Ran it twice by mistake? The second time it says Next Box already moved, and asks before making another file.

### 3. On the new PC: move in
Paste the line `move-out.sh` printed. It fetches the file from the old PC over the network (`scp`): it asks for
the old PC's password, and if it asks "Are you sure you want to continue connecting", type `yes`. (The
old PC needs SSH for that: there, `sudo apt install -y openssh-server`.)

With a USB stick instead: copy the file onto the new PC (anywhere, for example a folder on the Desktop),
then give its path:
```bash
~/next-box/scripts/move-in.sh ~/Desktop/NextBox/nextbox-move-2026-10-28.nbmove
```
It checks the file first (seconds), sets up Next Box's Python packages (a minute or two), asks for the
passphrase, puts everything in place, asks for this PC's password (so Next Box starts with the PC), runs
the checks (about 5-10 minutes) and ends with a question about the internet address and what's left to
do. Stay nearby until that last question. It may ask for this PC's password twice: once if something
else holds port 8787 (to see what it is), once so Next Box starts with the PC. Nothing is changed until
the file is unlocked and checked.
- Run it again with the same file? It says "already in place" and changes nothing. If the first run
  stopped before the install finished, it finishes the setup instead; if the code was updated since
  (step 1's line pasted again), it finishes that update.
- Already tried Next Box on the new PC? If it has no accounts, it's set aside by itself (also while it
  runs). If it has accounts, add `--replace`, but only if that was a test copy: what's there goes to
  `~/.local/share/nextbox/backups/before-move-...`. A Next Box that was used after the move file was
  made is never replaced, unless you add `--replace-newer`.
- Another port: add `--port 8788`. It goes into `.env`, and Home Assistant, phones and the Cloudflare
  route use 8788 instead of 8787 (`move-in.sh` prints each one).
- Forgot the passphrase? Run `move-out.sh` on the old PC again: it makes a new file with a new passphrase.
- Everyone sees the Privacy and Terms notice once at their next sign-in after an update that changed
  it (2.1.0 added Friends): tap "I agree"; it's not a problem.

### Doing it over several days?
Nothing minds a pause, a reboot or a closed terminal. To see where things stand on either PC (safe to
send to Claude: it shows no keys, no tokens and no `.env` values):
```bash
~/next-box/scripts/status.sh                      # the new PC
~/.local/share/nextbox/app/scripts/status.sh      # the old PC (or any PC where Next Box is installed)
```
It ends with "looks like: ..." (for example "Next Box runs here (moved in on 2026-10-28)", "Moved in on
2026-10-28, but the setup never finished" or "Next Box moved away from here on 2026-10-28, but the
internet tunnel is still on here") and "next: ..." with the one command to run. With a `.venv` it runs
`nextbox move status`; without one, the same report comes from the system's python3. Running step 3's
line again with the same file is always safe: it finishes what's left, or says "Nothing was changed".
On a PC whose Next Box is older than 2.1.1 (no `status.sh` there yet), the same report without touching
its install. On the new PC (the code is in `~/next-box`):
```bash
curl -fsSL https://raw.githubusercontent.com/brazzybraz2102/trivia-quiz/release/next-box/nextbox/movecheck.py -o ~/movecheck.py && python3 -I ~/movecheck.py --status ~/next-box
```
On the old PC (or any PC where Next Box was installed with `install.sh`):
```bash
curl -fsSL https://raw.githubusercontent.com/brazzybraz2102/trivia-quiz/release/next-box/nextbox/movecheck.py -o ~/movecheck.py && python3 -I ~/movecheck.py --status ~/.local/share/nextbox/app
```

### 4. The internet address (nextbox.braznarkel.com)
`move-in.sh` offers to do this at its end; later: `~/next-box/scripts/go-online.sh`. Only one PC may run
the tunnel: with two, Cloudflare splits visitors between them, and the old PC answers with an error page.
1. Make sure the old PC's tunnel is really off: there, `systemctl is-active cloudflared` must say
   `inactive` (if not: `sudo systemctl disable --now cloudflared`). `move-out.sh` turned it off, unless its
   password prompt was missed. In the dashboard (dash.cloudflare.com → **Zero Trust → Networks → Tunnels**,
   on newer dashboards **Networking → Tunnels** → your tunnel, `Braznarkel` → **Overview**) the
   **Replicas** table should then show nothing connected.
2. Was the token ever pasted anywhere but `go-online.sh`'s hidden prompt (a chat, a note, a terminal)?
   Click **Rotate token** (in the **Refresh token** box): the old tokens stop working for new connections.
3. Under **Replicas** click **+ Add a replica**, choose **Debian**, 64-bit, and leave that page open. Don't
   run or copy its command anywhere else.
4. On the new PC run `~/next-box/scripts/go-online.sh` and paste the command when it asks (nothing shows;
   that's on purpose). A tunnel service left on the new PC from an earlier try is replaced. It ends by
   checking that `https://nextbox.braznarkel.com` reaches Next Box on the new PC, and says what to do if
   not. If the new PC already runs another tunnel (for something else), it says how to add Next Box's
   address to that one (**Routes → Add route → Published application**).
5. Check that **Replicas** lists only the new PC. The route (`nextbox.braznarkel.com → HTTP →
   localhost:8787`, on the **Routes** tab) stays as it is.

### 5. Home Assistant
The key stays the same; only the address changes. `move-in.sh` prints the exact line for Home
Assistant's `secrets.yaml`, with the new PC's address:
```yaml
nextbox_print_today_url: http://<new PC's IP>:8787/print/today
```
A PC with both a cable and Wi-Fi has two addresses: use the cable's (`move-in.sh`, `nextbox doctor` and
`status.sh` name it), give it a DHCP reservation in your router first, and turn Wi-Fi off on that PC, or
the address can change. Then restart Home Assistant (Settings → System → Restart: a YAML reload isn't
enough to be sure). The once-a-day print happens the next time the office sensor turns on, not at the
restart. Today's once-a-day print moved too, and both PCs use the same time zone, so it never prints
twice in one day. Before this step, the printer must answer from the new PC (the line at the top of this
section).

### 6. Phones and the status square
- Phones on Wi-Fi: open `http://<new PC's IP>:8787/app` and sign in as before (add it to the home
  screen again). Through `https://nextbox.braznarkel.com` nothing changes.
- The status square: in a terminal on the new PC's own screen (not over ssh) run
  `~/next-box/scripts/install-tray.sh`. No square after the next login? Turn on **Ubuntu AppIndicators**
  in the Extensions app, then log out and in.
- Keep the new PC awake: a desktop PC may suspend when idle, and then nothing answers. On the new PC:
  `sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target`; in GNOME,
  Settings → Power → Automatic Suspend off, and the same for the login screen:
  `sudo -u gdm dbus-run-session gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing'`.
  `status.sh` says whether suspend is masked. Proof: leave it alone for half an hour, then open the app
  on your phone. And after a reboot without logging in, the app must answer too (that's "linger", which
  `install.sh` turned on; `status.sh` shows it).
- Not in the move file: the label-image cache (the web app shows each ticket's picture from the
  database), `backups/`, the practice database (`nextbox db backup`, `nextbox db demo` make new ones)
  and the hotkey (`scripts/hotkey.sh`). A USB printer stays with the old PC: set it up on the new one.
- PostgreSQL on the old PC? The new PC starts on SQLite; `~/next-box/scripts/setup-postgres.sh` moves it over.

### Undo, or move back
- **Changed your mind before using the new PC:** if `move-in.sh` ran there, first switch it off there for
  good with `~/next-box/scripts/move-out.sh` (delete the file it makes). Then on the old PC:
  `~/.local/share/nextbox/app/scripts/move-out.sh --undo`. It turns back on exactly what
  `move-out.sh` turned off, with the lists from moving day. While Next Box answers at its internet
  address (so it runs on the new PC), `--undo` refuses: two copies would split Home Assistant and the
  tunnel between them. Move back instead.
- **Used the new PC already:** move back the same way, the other way round. On the new PC:
  `~/next-box/scripts/move-out.sh`. Then on the old PC:
  `~/.local/share/nextbox/app/scripts/move-in.sh <that file> --replace`. Next Box comes back on there,
  with the tunnel if it was there before.

### Get back what was set aside
`--replace` keeps what was on the PC in `~/.local/share/nextbox/backups/before-move-<date and time>/`.
To put it back:
```bash
systemctl --user stop nextbox
cp ~/.local/share/nextbox/backups/before-move-<date and time>/* ~/.local/share/nextbox/
systemctl --user start nextbox
```
If the move kept an `.env.before-move` in the Next Box folder, rename it back to `.env` before the start.

### After a week
When everything works on the new PC, run this on the **old** PC:
```bash
~/.local/share/nextbox/app/scripts/move-out.sh --forget
```
It only works on the PC Next Box moved away from: on any other PC it refuses and deletes nothing. It
asks you to type the PC's name, then deletes Next Box there for good: the old lists, the code, the
service, the status square, the hotkey and the move file. It offers to remove the tunnel program (its
service and token) and, if you used PostgreSQL there, Next Box's PostgreSQL databases.
Last, delete the move file on the new PC, wherever you put it (for example
`rm ~/Desktop/NextBox/nextbox-move-2026-10-28.nbmove`), and on the USB stick.

## Troubleshooting
- **Start here:** `~/.local/share/nextbox/app/.venv/bin/nextbox doctor` (works on any PC where Next Box
  is installed) says the version and checks the database, `NEXTBOX_KEY`, `ANTHROPIC_API_KEY`, accounts,
  service, web page, firewall, sign-in apps and printers (including a `PRINTER_IP` that's still the
  example address), and says what to fix. On a PC Next Box moved away from it only checks that the
  internet tunnel is off there.
- **Where does the move stand?** `~/.local/share/nextbox/app/scripts/status.sh` (or
  `~/next-box/scripts/status.sh` on a PC with only the code): one short report of this PC, ending with
  what it looks like and the one command to run next.
- **Sending Claude output:** `doctor`, `status.sh`, `nextbox status` and the `move` commands are safe to
  paste. Never paste `.env`, `systemctl status cloudflared`, `systemctl cat cloudflared`, `ps` output,
  your shell history, or anything with a long code starting `eyJ` (that's a tunnel token).
- Snap or Break it down says it needs an AI key: put `ANTHROPIC_API_KEY` in `.env`, then
  `systemctl --user restart nextbox`.
- Snap uses a local AI and a read-back fails: run `.venv/bin/nextbox doctor` (does the local AI answer, does it
  have the model?) and `.venv/bin/nextbox snap try PHOTO`, which says what went wrong in one sentence.
- `printer_reachable: false`: check that the printer is on and awake and on the same network as this
  PC, and give it a DHCP reservation so its IP stays fixed (its settings page shows the address: on a
  QL-1110NWB hold the Cutter button for 2 seconds).
- Service logs: `journalctl --user -u nextbox -f`
- Service won't start, with status 218 or "namespace" errors: your system doesn't allow the
  service's sandboxing. Delete the `ProtectSystem=`, `ReadWritePaths=` and `PrivateTmp=` lines in
  `~/.config/systemd/user/nextbox.service`, then run `systemctl --user daemon-reload`.
- "Connect your to-do app in Settings first": that person hasn't linked one yet (Settings → Linked app).
- Old tickets and scans are deleted after 90 days (`NEXTBOX_RETENTION_DAYS`). Run `nextbox prune` to clean up now.
- After changing code or `.env`: `systemctl --user restart nextbox`
- "Next Box was moved to another PC": this PC's copy stays off on purpose after `scripts/move-out.sh`
  (so Home Assistant and phones never get old lists). Use the new PC, or bring it back here with
  `~/.local/share/nextbox/app/scripts/move-out.sh --undo` (refused while Next Box is online from the new PC).
