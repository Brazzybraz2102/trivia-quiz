# Touchline (working name)

A coaching app priced for four levels: Local, Club / High school, College and Division I. This first version is a
clickable women's soccer app for a head coach to review. It runs in the browser with invented sample data.

```bash
npm start              # then open http://localhost:8123
npm test               # rules and storage
npm run test:browser   # every screen at every level; needs Playwright
```

- `js/logic.js`: levels, modules, prices and every rule. Start here to change what a level includes.
- `js/tactics.js`: plays: steps, styles of play, how each side reacts to the ball, and the simulated attack. `js/board.js` draws and animates them.
- `js/library.js`: kinds of drawing (set piece, play, drill, free play), tags, turning a drill into a session block, field locations and set piece starting places.
- `js/freeplay.js`: free-play drill rules and the live run that follows them.
- `js/seed.js`: the sample program. `js/store.js`: saving in the browser.
- `js/views-*.js`: the screens. `js/ui.js`: dialogs and shared pieces. `js/app.js`: actions and navigation.

`js/program.js` can hold one real program's profile, colors, roster and results. It ships empty. Keep a real one in
`private/program.js`, which git ignores, and put it in place of `js/program.js` only when publishing privately.
`node test/private.cjs` checks it.

Not built yet: logins, shared data, payments, messaging, video. Don't enter real student data. The contact log is a
record, not a compliance ruling. Prices are untested.

This folder shares no code with the GPL trivia game around it. Move it to its own repository before selling it.
