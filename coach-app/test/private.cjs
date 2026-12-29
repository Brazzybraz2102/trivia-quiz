// Checks a private program profile in a throwaway copy, when private/program.js exists. Prints no names.
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path'), os = require('os'), http = require('http'), assert = require('assert');
const root = path.join(__dirname, '..'), src = path.join(root, 'private/program.js'), shots = process.env.SHOTS;
if (!fs.existsSync(src)) { console.log('no private profile, skipped'); process.exit(0); }
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tl-'));
for (const d of ['index.html', 'css', 'js', 'package.json']) fs.cpSync(path.join(root, d), path.join(dir, d), { recursive: true });
fs.copyFileSync(src, path.join(dir, 'js/program.js'));
const types = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' };
const srv = http.createServer((q, r) => { const f = path.join(dir, q.url === '/' ? 'index.html' : q.url); fs.readFile(f, (e, d) => { r.writeHead(e ? 404 : 200, { 'content-type': types[path.extname(f)] || 'text/plain' }); r.end(d); }); });
(async () => {
  const { PROGRAM } = await import(path.join(dir, 'js/program.js')), { seed } = await import(path.join(dir, 'js/seed.js')), L = await import(path.join(dir, 'js/logic.js'));
  const s = L.startState(seed(), PROGRAM), ids = new Set(s.players.map(p => p.id)), y = L.season(s.events);
  assert.equal(ids.size, s.players.length); assert(L.slots(s).flat().every(x => ids.has(x))); assert.equal(new Set(L.slots(s).map(x => x[0])).size, 11);
  console.log({ players: ids.size, overall: L.wlt(y.all), home: L.wlt(y.home), away: L.wlt(y.away), conf: L.wlt(y.conf), goals: [y.all.gf, y.all.ga], senior: L.seniorGoals(s.players), assists: s.players.reduce((n, p) => n + p.a, 0) });
  const sampleNames = seed().players.map(p => p.name);
  await new Promise(r => srv.listen(0, r));
  const b = await chromium.launch(), p = await b.newPage(), errs = []; p.setDefaultTimeout(5000); p.on('pageerror', e => errs.push(e.message));
  if (!shots) await p.route(/fonts\.(googleapis|gstatic)/, r => r.abort());
  await p.goto(`http://localhost:${srv.address().port}/`);
  for (const w of [360, 1280]) { await p.setViewportSize({ width: w, height: 820 });
    for (const l of ['local', 'd1', 'college']) { await p.selectOption('#level', l);
      for (const h of await p.$$eval('#nav a', a => a.map(x => x.hash))) { await p.click(`#nav a[href="${h}"]`); await p.waitForSelector(`#nav a[href="${h}"][aria-current]`);
        const over = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth); assert(over <= 0, `${h} ${w} ${over}`);
        const t = await p.innerText('#main'); for (const n of sampleNames) assert(!t.includes(n), `sample name ${n} on ${h}`); assert(!/undefined|NaN/.test(t), h);
        if (shots && l !== 'local') await p.screenshot({ path: `${shots}/ac-${w}-${h.slice(1)}.png`, fullPage: true }); } } }
  await p.click('#nav a[href="#profile"]'); await p.click('[data-act="program"]'); await p.waitForFunction(() => /invented sample/.test(document.querySelector('#main')?.innerText || ''));
  await p.click('[data-act="program"]'); await p.waitForFunction(() => /Switch to the invented/.test(document.querySelector('#main')?.innerText || ''));
  assert.deepEqual(errs, []); console.log('private profile check passed'); await b.close(); srv.close(); fs.rmSync(dir, { recursive: true });
})().catch(e => { console.error(e); process.exit(1); });
