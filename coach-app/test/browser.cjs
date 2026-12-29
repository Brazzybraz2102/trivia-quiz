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
  await nav('practice'); await act('block', 'Add a plain block'); await p.fill('#f-name', 'Cool down'); await submit(); assert.match(await text(), /15 over|10 over/);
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

  // Plays: draw, step, animate, simulate, style, undo, persist
  await p.selectOption('#level', 'college'); await nav('practice');
  assert.equal(await p.locator('.mini-play').count(), 1, 'plays attached to blocks show in the session');
  await p.click('[data-act="tab"][data-id="play"]'); await p.click('[data-act="new-play"][data-id="match"]');
  const steps = () => p.locator('[data-act="step"]').count(), saved = () => p.evaluate(() => JSON.parse(localStorage.getItem('touchline.v1')).boards.at(-1));
  const at = async id => { const r = await p.locator(`#board [data-tok="${id}"] .hit`).boundingBox(); return [r.x + r.width / 2, r.y + r.height / 2]; };
  const drag = async (id, dx, dy) => { await p.locator('#board').scrollIntoViewIfNeeded(); const [x, y] = await at(id); await p.mouse.move(x, y); await p.mouse.down(); await p.mouse.move(x + dx / 2, y + dy / 2); await p.mouse.move(x + dx, y + dy); await p.mouse.up(); };
  await act('add-step'); assert.equal(await steps(), 2);
  await drag('a9', 0, -60); assert('a9' in (await saved()).frames[1].pos); assert.equal(await p.locator('#board .ln.run:not(.faint)').count(), 1);
  const [bx, by] = await at('ball'), [tx, ty] = await at('a5'); await drag('ball', tx - bx, ty - by);
  assert.equal((await saved()).frames[1].ball.h, 'a5'); assert.equal(await p.locator('#board .ln.pass').count(), 1);
  await act('undo-play'); assert.equal((await saved()).frames[1].ball, undefined);
  await p.fill('#step-note', '<b>Go</b>'); await p.press('#step-note', 'Tab');
  await p.fill('#step-note', 'Typed then tapped'); await act('add-step'); assert.equal(await steps(), 3, 'the tap that ends typing still counts'); assert.equal((await saved()).frames[1].note, 'Typed then tapped');
  await act('undo-play'); await act('undo-play'); assert.equal(await steps(), 2);
  await act('speed', 'Fast'); await p.click('#play'); assert.equal(await p.innerText('#play'), 'Pause'); assert.equal(await p.innerText('#hint'), '<b>Go</b>');
  await p.waitForFunction(() => document.querySelector('#play').textContent === 'Play');
  const deep = async () => { const v = []; for (const i of [1, 2, 3, 4]) v.push((await at('d' + i))[1]); return Math.min(...v); };
  await p.selectOption('#def-style', 'high'); const high = await deep(); await p.selectOption('#def-style', 'low'); assert(await deep() < high - 20, 'a low block sits deeper than a high press');
  await p.locator('#sl-def-line').focus(); await p.keyboard.press('End'); assert.equal((await saved()).def.line, 10);
  await act('undo-play'); assert.equal((await saved()).def.line, 2, 'undo restores a slider');
  await act('simulate'); await p.click('#play'); assert(await steps() >= 3); assert((await saved()).frames.at(-1).ball.y < 0);
  await p.click('[data-act="add-tok"][data-id="cone"]'); assert.equal((await saved()).gear.length, 1); await act('remove-tok'); assert.equal((await saved()).gear.length, 0);
  await act('name-play'); await p.fill('#f-name', '<img src=x onerror=window.bad=1>'); await submit(); assert.equal(await p.evaluate(() => window.bad), undefined);
  await p.locator('#board [data-tok="a9"]').focus(); await p.keyboard.press('ArrowUp'); assert.equal(await p.evaluate(() => document.activeElement.dataset.tok), 'a9');
  await act('del-play'); await p.click('#toast button'); assert.match(await saved().then(x => x.name), /<img/);
  await p.click('[data-act="tab"][data-id="sessions"]'); const plan = () => p.evaluate(() => JSON.parse(localStorage.getItem('touchline.v1')).plans[0].blocks), boards = () => p.evaluate(() => JSON.parse(localStorage.getItem('touchline.v1')).boards);
  const kept = (await boards()).length, loose = (await plan()).filter(b => !b.play).length; await act('keep-block'); assert.equal((await boards()).length, kept + 1); assert.equal((await plan()).filter(b => !b.play).length, loose - 1);
  // Fill a session from the collection
  const had = (await plan()).length; await act('pick-open'); await p.fill('#dq', 'transitional'); assert.equal(await p.locator('.picker li').count(), 1); assert.equal(await p.evaluate(() => document.activeElement.id), 'dq');
  await act('pick-add'); assert.equal((await plan()).length, had + 1); assert.equal((await plan()).at(-1).min, 15); assert.match(await p.innerText('.picker li'), /Added/);
  await p.click('#toast button'); assert.equal((await plan()).length, had); await p.fill('#dq', ''); await p.click('[data-act="pick-tag"][data-id="Warm-up"]'); await act('pick-add'); assert.equal((await plan()).length, had + 1);
  await act('down'); assert.equal(await p.isVisible('#toast'), false, 'an old Undo goes away after another edit');
  await p.click('[data-act="new-drill"]'); await p.fill('#f-name', 'Finishing <b>relay</b>'); await p.fill('#f-min', '12'); await p.fill('#f-players', '16'); await submit();
  assert.equal((await plan()).at(-1).name, 'Finishing <b>relay</b>'); assert.equal((await boards()).at(-1).players, 16); await act('pick-done');
  await p.click('[data-act="tab"][data-id="drill"]'); assert.match(await p.innerText('.item:has-text("relay")'), /12 min, 16 players, 1 step, in 1 session/);
  await p.click('.item:has-text("relay") .playcard'); await p.fill('#dr-min', '18'); await p.press('#dr-min', 'Tab'); assert.equal((await boards()).at(-1).min, 18); assert.equal((await plan()).at(-1).min, 12, 'a planned session keeps its own minutes');
  await act('del-play'); assert.equal((await plan()).at(-1).name, 'Finishing <b>relay</b>', 'deleting a drill leaves the session block'); await p.click('#toast button'); await p.click('.item:has-text("relay") .playcard');
  // Set pieces: pick a kind and a spot, get people, jobs and location tags; filter; mirror
  const tab = k => p.click(`[data-act="tab"][data-id="${k}"]`), last = () => p.evaluate(() => JSON.parse(localStorage.getItem('touchline.v1')).boards.at(-1));
  await act('close-play'); await tab('set'); await act('new-set'); assert.match(await p.innerText('#toast'), /Tap the field/);
  await p.click('[data-act="set-type"][data-id="free"]'); const mb = await p.locator('#map').boundingBox(); await p.locator('#map').scrollIntoViewIfNeeded();
  await p.locator('#map').click({ position: { x: mb.width * 0.2, y: mb.height * 0.5 } }); assert.match(await p.innerText('.setnew .hint'), /Left free kick, midfield/);
  await p.selectOption('#set-spot', '61,24'); await act('new-set'); let sp = await last(); assert.equal(sp.name, 'Right free kick, attacking third'); assert.deepEqual(sp.tags, ['Right wing', 'Attacking third']);
  await p.selectOption('#who-ax0', 'p5'); assert.equal((await last()).extra.find(e => e.id === 'ax0').pid, 'p5');
  await p.fill('#job-ax0', '<i>Whip it</i>'); await p.fill('#new-tag', 'Wexcombe week'); await p.press('#new-tag', 'Enter');
  sp = await last(); assert(sp.tags.includes('Wexcombe week')); assert.equal(sp.extra[0].job, '<i>Whip it</i>'); assert.equal(await p.inputValue('#job-ax0'), '<i>Whip it</i>');
  await p.click('[data-act="mirror"]'); assert.equal((await last()).name, 'Left free kick, attacking third'); await act('undo-play'); assert.equal((await last()).name, sp.name);
  await act('to-session'); await submit(); await act('close-play');
  await p.click('[data-act="filter-tag"][data-id="Wexcombe week"]'); assert.equal(await p.locator('.playcard').count(), 1); assert.equal(await p.locator('.mk').count(), 1);
  await act('clear-tags'); assert(await p.locator('.playcard').count() > 3);
  await p.click('.mk >> nth=0'); await act('edit-tags'); await p.fill('#f-tags', ''); await submit(); assert(!(await last()).tags.includes('Wexcombe week'));
  await act('close-play'); await tab('sessions'); assert((await text()).includes('Right free kick, attacking third'));
  // Free play: rules in, live drill out
  await tab('drill'); await p.click('[data-act="new-free"][data-id="trans"]'); assert.equal(await p.locator('#free .tok .o').count(), 8); assert.equal(await p.locator('#free .tok .x').count(), 4);
  await p.click('[data-act="rule"][data-id="off:1"]'); assert.equal(await p.locator('#free .tok .o').count(), 10); assert.match(await p.innerText('.rules'), /5 on offense, 2 on defense/); assert.equal(await p.evaluate(() => document.activeElement.dataset.id), 'off:1');
  await act('undo-play'); assert.match(await p.innerText('.rules'), /4 on offense/);
  await act('speed', 'Fast'); await p.click('#play'); await p.waitForFunction(() => /\d+ pass(es)? in a row|Won it/.test(document.querySelector('#hint').textContent)); assert.equal(await p.innerText('#play'), 'Stop'); await p.click('#play'); assert.equal(await p.innerText('#play'), 'Run the drill');
  await p.fill('#rule-custom', '<b>Weak foot</b>\nNo talking'); await p.press('#rule-custom', 'Tab'); assert.match(await p.innerText('.rules'), /<b>Weak foot<\/b>\nNo talking/);
  await p.click('[data-act="rule-sides"][data-id="1"]'); assert.equal((await last()).rules.win, 'swap'); await p.selectOption('#rule-win', 'keep'); await p.selectOption('#rule-score', 'goals'); assert.equal((await last()).gear.filter(g => g.kind === 'goal').length, 2);
  await act('free-steps'); assert.equal((await last()).kind, 'drill'); assert.equal(await p.locator('#board').count(), 1);
  // A finger drags a player without scrolling the page
  { const m = await b.newContext({ viewport: { width: 360, height: 780 }, hasTouch: true, isMobile: true }), q = await m.newPage();
    await q.route(/fonts\.(googleapis|gstatic)/, r => r.abort()); await q.goto(url + '#practice'); await q.click('[data-act="tab"][data-id="play"]'); await q.click('[data-act="new-play"][data-id="match"]');
    const c = await m.newCDPSession(q), r = await q.locator('#board [data-tok="a6"] .hit').boundingBox(), x = r.x + r.width / 2, y = r.y + r.height / 2, y0 = await q.evaluate(() => scrollY);
    const touch = (type, pts) => c.send('Input.dispatchTouchEvent', { type, touchPoints: pts });
    await touch('touchStart', [{ x: x + 12, y }]); for (const k of [10, 30, 50]) await touch('touchMove', [{ x: x + 12, y: y - k }]); await touch('touchEnd', []);
    assert('a6' in await q.evaluate(() => JSON.parse(localStorage.getItem('touchline.v1')).boards.at(-1).frames[0].pos), 'touch drag moves the player'); assert.equal(await q.evaluate(() => scrollY), y0); await m.close(); }
  // A save from before plays existed keeps its edits and gains the examples
  await p.evaluate(() => { const o = JSON.parse(localStorage.getItem('touchline.v1')); delete o.boards; delete o.lib; delete o.tags; o.profile.name = 'Kept'; localStorage.setItem('touchline.v1', JSON.stringify(o)); });
  await p.reload(); await p.waitForSelector('#main h1'); assert.equal(await p.innerText('#who'), 'Kept'); await nav('practice'); for (const [k, n] of [['set', 4], ['play', 2], ['drill', 3]]) { await p.click(`[data-act="tab"][data-id="${k}"]`); assert.equal(await p.locator('.playcard').count(), n, k); }

  // Opens on the sample when storage is corrupt
  await p.evaluate(() => localStorage.setItem('touchline.v1', '{nope')); await p.reload(); await nav('home'); assert.match(await p.innerText('h1'), /Herons at Wexcombe/i);
  if (shots) { await p.emulateMedia({ colorScheme: 'dark' }); for (const h of ['home', 'recruiting', 'lineup']) { await nav(h); await p.screenshot({ path: `${shots}/dark-${h}.png` }); } }
  assert.deepEqual(errs, []);
  console.log('browser check passed');
  await b.close(); srv.close();
})().catch(e => { console.error(e); process.exit(1); });
