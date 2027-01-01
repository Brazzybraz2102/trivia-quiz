# braznarkel.com

The homepage, for people trying the apps. Plain files, no build. `netlify.toml` holds the hosting settings.

- It leads with both apps, each shown working: a Next Box ticket you can tick, and a Touchline play that moves.
- Hosted on Netlify, not at home, so it stays up when the computer that runs the apps is off.
- The play uses numbers only. Never put a real team, player or coach on this page.
- `play.js` is made by `make-play.mjs` from a Touchline sample play.
- The font is Archivo (SIL Open Font License, see `fonts/LICENSE`).

Considered and left out: a page aimed at companies (wrong reader for now), and adding Touchline to the December
draft (its look was too close to many other sites).

## Putting it live

1. Netlify project `braznarkel`. Upload only the page's files (`index.html`, `style.css`, `site.js`, `play.js`,
   `icon.svg`, `netlify.toml`, `fonts/`).
2. In Netlify, Domain management: add `braznarkel.com`; `www.braznarkel.com` comes with it.
3. In Cloudflare DNS: `A` record `@` to `75.2.60.5`, and `CNAME` record `www` to `braznarkel.netlify.app`, both
   "DNS only" (grey cloud). Leave `nextbox`, `touchline` and any mail records alone.
