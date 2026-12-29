// Drives the real app: every screen at every level, then the main edits.
const { chromium } = require('playwright');
const http = require('http'), fs = require('fs'), path = require('path'), assert = require('assert');
const root = path.join(__dirname, '..'), shots = process.env.SHOTS;
const types = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' };
const srv = http.createServer((q, r) => {
  const f = path.join(root, q.url.split('?')[0] === '/' ? 'index.html' : q.url);
  fs.readFile(f, (e, d) => { r.writeHead(e ? 404 : 200, { 'content-type': types[path.extname(f)] || 'text/plain' }); r.end(d); });
});
const LEVELS = ['local', 'club', 'college', 'd1'];
(async () => {
  await new Promise(r => srv.listen(0, r));
  const url = `http://localhost:${srv.address().port}/`, b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 360, height: 780 } });
  p.setDefaultTimeout(5000);
  await p.route(/fonts\.(googleapis|gstatic)/, r => (shots ? r.continue() : r.abort()));
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(url);
  for (const width of [360, 720, 1280]) {
    await p.setViewportSize({ width, height: 820 });
    for (const l of LEVELS) {
      await p.selectOption('#level', l);
      for (const h of await p.$$eval('#nav a', a => a.map(x => x.hash))) {
        await p.click(`#nav a[href="${h}"]`);
        await p.waitForSelector(`#nav a[href="${h}"][aria-current]`);
        const over = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
        assert(over <= 0, `${h} at ${l}, ${width}px scrolls sideways by ${over}`);
        if (shots && (l === 'd1' || h === '#home')) await p.screenshot({ path: `${shots}/${width}-${l}-${h.slice(1)}.png`, fullPage: true });
      }
    }
  }
  const nav = async h => { await p.click(`#nav a[href="#${h}"]`); await p.waitForSelector(`#nav a[href="#${h}"][aria-current]`); };
  const act = (a, t) => p.click(`#main [data-act="${a}"]${t ? `:has-text("${t}")` : ''}`), submit = () => p.click('#dlg footer .primary');
  const text = () => p.innerText('#main');

  // Add, validate, escape, edit, delete, undo
  await nav('roster'); await act('player', 'Add player'); await submit();
  assert.match(await p.innerText('.err'), /Add name/);
  await p.fill('#f-name', '<img src=x onerror=window.bad=1>'); await p.fill('#f-num', '1'); await submit();
  assert.match(await p.innerText('.err'), /already wears 1/);
  await p.fill('#f-num', '44'); await submit();
  assert((await text()).includes('<img src=x')); assert.equal(await p.evaluate(() => window.bad), undefined);
  await act('player', 'Maren Osei'); await p.click('[data-del]');
  assert(!(await text()).includes('Maren Osei'));
  await nav('lineup'); await nav('gear'); await nav('travel'); await nav('roster');
  await p.click('#toast button'); assert((await text()).includes('Maren Osei'));
  await p.selectOption('#st-p2', 'Out'); await p.reload(); await nav('roster');
  assert.equal(await p.inputValue('#st-p2'), 'Out');
  await p.fill('#q', 'dufr'); assert.equal(await p.locator('tbody tr').count(), 1);

  await nav('schedule'); await act('attend'); await p.selectOption('#f-p1', 'Late'); await submit();
  assert.match(await text(), /of 25 there/);
  await nav('lineup'); await act('shape', '3-5-2'); await p.click('.spot >> nth=9'); await p.selectOption('#f-a', 'p17'); await submit();
  assert((await p.innerText('.spot >> nth=9')).includes('Haddad'));
  assert.match(await p.innerText('.spot >> nth=9'), /, (then )?#9/); // promoted backup swaps with the starter
  await act('primary'); await nav('home'); assert.equal(await p.locator('.spot').count(), 11); assert((await p.innerText('.spot >> nth=9')).includes('Haddad'));
  await nav('practice'); await act('block', 'Add block'); await p.fill('#f-name', 'Cool down'); await submit(); assert.match(await text(), /15 over|10 over/);
  await nav('gear'); await act('gear-out'); await submit(); assert.match(await text(), /8 of 12|9 of 12/);

  await nav('recruiting'); await p.dragAndDrop('.card:has-text("Avery")', '[data-drop="Committed"]');
  assert((await p.innerText('[data-drop="Committed"]')).includes('Avery'));
  await act('recruit', 'Jordan'); await p.click('#dlg [data-act="log"]'); await p.fill('#f-text', 'Left a message'); await submit();
  await nav('contacts'); assert((await text()).includes('Left a message'));
  await nav('scouting'); await act('opp', 'Edit report'); await p.fill('#f-plan', 'Press high'); await submit(); assert((await text()).includes('Press high'));
  await nav('aid'); await p.fill('#aid-p1', '500'); await p.press('#aid-p1', 'Tab'); assert.equal(await p.inputValue('#aid-p1'), '100');
  await nav('travel'); await act('party'); await p.uncheck('#f-p1'); await submit(); assert.match(await text(), /19\s+players/);

  // Feedback, and leaving a level that has the open screen
  await p.click('.bib'); await p.fill('#f-text', 'Need hotel rooming list'); await submit();
  await nav('feedback'); assert.match(await p.inputValue('#copybox'), /Travel\n- Change: Need hotel/);
  await nav('travel'); await p.selectOption('#level', 'local'); await p.waitForSelector('.notice');
  assert.match(await text(), /Travel starts at the Division I level/);
  await act('level', 'Division I'); assert.match(await p.innerText('h1'), /Travel/);
  await nav('plans'); await act('reset'); await nav('feedback'); assert.match(await text(), /rooming list/);

  // Opens on the sample when storage is corrupt
  await p.evaluate(() => localStorage.setItem('touchline.v1', '{nope')); await p.reload(); await nav('home'); assert.match(await p.innerText('h1'), /Herons at Wexcombe/i);
  if (shots) { await p.emulateMedia({ colorScheme: 'dark' }); for (const h of ['home', 'recruiting', 'lineup']) { await nav(h); await p.screenshot({ path: `${shots}/dark-${h}.png` }); } }
  assert.deepEqual(errs, []);
  console.log('browser check passed');
  await b.close(); srv.close();
})().catch(e => { console.error(e); process.exit(1); });
