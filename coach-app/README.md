# Touchline (working name)

A coaching app priced for four levels: Local, Club / High school, College and Division I. This first version is a
clickable women's soccer app for a head coach to review. It runs two ways: as a demo in one browser with invented
sample data, or on your own computer with accounts and shared team data.

```bash
npm start              # then open http://localhost:8123
npm test               # rules and storage
npm run test:browser   # every screen at every level; needs Playwright
npm run test:hosted    # accounts, access and saving, with five people in five browsers
npm run test:server    # needs: pip install -r server/requirements-dev.txt
```

## Run it for a team

On a Linux computer with Python 3.10 or newer:

```bash
scripts/install.sh                     # sets it up and keeps it running, only on this computer
scripts/touchline.sh owner YOU@EMAIL   # a one-time link that makes you the superadmin
scripts/online.sh touchline.YOUR.SITE  # after your Cloudflare Tunnel sends that name to http://localhost:8790
```

`scripts/update.sh` gets the newest version. `scripts/touchline.sh` also does `reset EMAIL`, `backup`, `restore FILE`
and `doctor`. Accounts, team data and backups live in `~/.local/share/touchline`, never in this folder. Copy the
backups to another computer now and then: they don't help if this one is lost.

Levels: the superadmin runs every team and adds head coaches. A head coach runs one team and its people. Assistants
change the team's work but not people, aid or the head coach's own notes. Players see what is shared with them and
their own records. Parents see matches, trip times and announcements once their player approves. The server decides
what each person is sent (`server/touchline/rules.py`); the screens only follow it. Superadmins and head coaches must
use two-step sign-in. There is no public sign-up.

- `server/touchline/rules.py`: who sees and changes what. `app.py`: sign-in, people and data. `db.py`: storage and backups.
- `js/host.js`: sign-in and saving. `js/sync.js`: what to send. `js/importer.js`: season files, examples, new seasons.

## The files

- `js/logic.js`: levels, modules, prices and every rule. Start here to change what a level includes.
- `js/tactics.js`: plays: steps, styles of play, how each side reacts to the ball, and the simulated attack. `js/board.js` draws and animates them.
- `js/library.js`: kinds of drawing (set piece, play, drill, free play), tags, turning a drill into a session block, field locations and set piece starting places.
- `js/freeplay.js`: free-play drill rules and the live run that follows them.
- `js/seed.js`: the sample program. `js/store.js`: saving in the browser.
- `js/views-*.js`: the screens. `js/ui.js`: dialogs and shared pieces. `js/app.js`: actions and navigation.

`js/program.js` can hold one real program's profile, colors, roster and results. It ships empty. Keep a real one in
`private/program.js`, which git ignores, and put it in place of `js/program.js` only when publishing privately.
`node test/private.cjs` checks it.

Not built yet: payments, email and text messages, video. Ask the school before entering real student data. The contact
log is a record, not a compliance ruling. Prices are untested.

This folder shares no code with the GPL trivia game around it. Move it to its own repository before selling it.
