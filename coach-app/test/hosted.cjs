// The whole thing for real: a server, a superadmin, a head coach, an assistant, a player and a parent, each in their own browser.
const { chromium } = require('playwright');
const { spawn, execFileSync } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path'), assert = require('assert'), crypto = require('crypto');
const py = process.env.PYTHON || 'python3', cwd = path.join(__dirname, '..', 'server'), shots = process.env.SHOTS, port = +(process.env.PORT || 8799), url = `http://localhost:${port}`;
const data = fs.mkdtempSync(path.join(os.tmpdir(), 'tl-')), env = { ...process.env, TOUCHLINE_DATA: data, TOUCHLINE_PORT: String(port), PYTHONDONTWRITEBYTECODE: '1' };
const PW = 'green field lamps';
const totp = (key, t = Date.now()) => { const A = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'; const k = Buffer.from([...key].map(c => A.indexOf(c).toString(2).padStart(5, '0')).join('').match(/.{8}/g).map(b => parseInt(b, 2))); const m = Buffer.alloc(8); m.writeBigUInt64BE(BigInt(Math.floor(t / 30000))); const h = crypto.createHmac('sha1', k).update(m).digest(), o = h[19] & 15; return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, '0'); };
const TEAM = { kit: '#1a2a4a', bib: '#ffd400', bg: '#ffffff', ink: '#111f33', soft: '#55637b', line: '#d5dce7', panel: '#f1f4f9', act: '#123456', 'act-ink': '#ffffff' };
const file = path.join(data, 'season.json');
fs.writeFileSync(file, JSON.stringify({ format: 'touchline-season', version: 1, team: { name: 'Harbor Hawks', conference: 'Hill Conference' }, staff: [{ name: 'Jo Vale', title: 'Head coach' }],
  players: Array.from({ length: 12 }, (_, i) => ({ id: `n${i}`, number: i + 1, name: `Test Player ${i + 1}`, position: i ? 'MID' : 'GK', class_2026: i > 9 ? 'Sr' : 'So', stats_2026: { games: 3, goals: i } })),
  matches: [{ id: 'm1', date: '2026-09-01', start: '13:00', opponent: 'Hill', site: 'home', place: 'Home', result_text: 'W 2\u20131' }], opponents: [{ name: 'Hill' }],
  lineup: { formation: '4-1-3-2', status: 'guess', spots: Array.from({ length: 11 }, (_, i) => ({ starter_id: `n${i}` })) }, theme: { light: TEAM, dark: TEAM } }));
const errs = [];
(async () => {
  const srv = spawn(py, ['-m', 'touchline', 'serve', '--port', port], { cwd, env, stdio: 'inherit' }), b = await chromium.launch();
  try {
    for (let i = 0; ; i++) { try { if ((await fetch(`${url}/healthz`)).ok) break; } catch { if (i > 60) throw new Error('no server'); await new Promise(r => setTimeout(r, 100)); } }
    const person = async (name, viewport = { width: 1280, height: 820 }) => {
      const c = await b.newContext({ viewport, acceptDownloads: true }), p = await c.newPage(); p.setDefaultTimeout(4000);
      await p.route(/fonts\.(googleapis|gstatic)/, r => (shots ? r.continue() : r.abort()));
      p.on('pageerror', e => errs.push(`${name}: ${e.message}`)); p.on('console', m => { if (/Content Security Policy/.test(m.text())) errs.push(`${name}: ${m.text()}`); });
      p.on('dialog', d => d.accept()); return p;
    };
    const saved = p => p.waitForFunction(() => document.getElementById('saved').textContent === 'Saved');
    const shot = async (p, n) => { if (shots) { await p.waitForTimeout(150); await p.screenshot({ path: `${shots}/${n}.png`, fullPage: true }); } };
    const act = (p, a, id) => p.click(`[data-act="${a}"]${id != null ? `[data-id="${id}"]` : ''}`), nav = async (p, h) => { await p.evaluate(x => { location.hash = x; }, h); await p.waitForFunction(x => location.hash === '#' + x && document.querySelector(`a[href="#${x}"][aria-current]`), h); };
    const join = async (p, link, name) => { await p.goto(link); if (name) await p.fill('[name=name]', name); await p.fill('[name=password]', PW); await p.click('button.primary'); };
    const lock = async p => { const key = (await p.locator('code').innerText()).replace(/\s/g, ''); await p.fill('[name=code]', totp(key)); await p.click('button.primary'); await p.waitForSelector('.codes'); await p.click('button.primary'); return key; };
    const said = (p, t) => p.waitForFunction(x => document.getElementById('toast').textContent.includes(x) && !document.getElementById('toast').hidden, t);

    // The superadmin, from the one-time link, through two-step sign-in, to a team with its season in it.
    const owner = await person('owner');
    await owner.goto(url); await owner.waitForSelector('text=by invitation'); await shot(owner, 'signin');
    await join(owner, /http\S+/.exec(execFileSync(py, ['-m', 'touchline', 'owner', 'mike@x.test'], { cwd, env, encoding: 'utf8' }))[0], 'Mike');
    await owner.waitForSelector('.qr'); await shot(owner, 'two-step'); const ownerKey = await lock(owner);
    await owner.fill('[name=name]', 'Hawks'); await owner.click('button.primary');
    await owner.waitForSelector('#import-file', { state: 'attached' }); await shot(owner, 'data');
    await owner.setInputFiles('#import-file', file); await owner.waitForSelector('dialog[open] >> text=Players: 12 new'); await shot(owner, 'import'); await owner.click('dialog .primary');
    await said(owner, 'Season brought in'); await saved(owner);
    assert.equal(await owner.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--act-light').trim()), '#123456');
    await act(owner, 'examples-in'); await saved(owner); await owner.reload(); await owner.waitForSelector('#nav a');
    await nav(owner, 'roster'); assert.equal(await owner.locator('table tbody tr').count(), 12);
    const invite = async (p, role, name, email, pick) => { await nav(p, 'people'); await act(p, 'invite'); await p.selectOption('#f-role', role); await p.click('dialog .primary'); await p.fill('#f-name', name); await p.fill('#f-email', email); if (pick) await pick(p); await p.click('dialog .primary'); const link = await p.inputValue('#onelink'); await shot(p, `invite-${role}`); await p.click('[data-close]'); return link; };

    const head = await person('head'); await join(head, await invite(owner, 'admin', 'Jo', 'jo@x.test')); await head.waitForSelector('.qr'); await lock(head); await head.waitForSelector('#nav a');
    for (const x of ['people', 'data']) assert(await head.locator(`#nav a[href="#${x}"]`).count(), x);
    assert.equal(await head.locator('#nav a[href="#teams"]').count(), 0);
    const coach = await person('coach'), player = await person('player', { width: 360, height: 780 }), parent = await person('parent', { width: 360, height: 780 });
    await join(coach, await invite(head, 'assistant', 'Sam', 'sam@x.test')); await join(player, await invite(head, 'player', 'Pia', 'pia@x.test', p => p.selectOption('#f-pid', 'n4'))); await join(parent, await invite(head, 'parent', 'Pat', 'pat@x.test', p => p.check('#f-p_n4')));
    await Promise.all([coach, player].map(p => p.waitForSelector('#nav a'))); await parent.waitForSelector('text=Waiting for your player'); await shot(parent, 'parent-waiting');
    await head.reload(); await head.waitForSelector('table.member tbody tr:nth-child(4)'); await shot(head, 'people');

    // Private things stay private, and a head coach's note survives an assistant's edit.
    await nav(head, 'roster'); await act(head, 'player', 'n4'); await head.fill('#f-private', 'Only for Jo'); await head.click('dialog .primary'); await saved(head);
    await coach.reload(); await coach.waitForSelector('#nav a'); await nav(coach, 'roster'); assert(!(await coach.content()).includes('Only for Jo'));
    await act(coach, 'player', 'n4'); assert.equal(await coach.locator('#f-private').count(), 0); await coach.fill('#f-note', 'Quick feet'); await coach.click('dialog .primary'); await saved(coach);
    await head.reload(); await head.waitForSelector('#nav a'); await nav(head, 'roster'); const row = await head.locator('main').innerText(); assert(row.includes('Only for Jo') && row.includes('Quick feet'));
    for (const x of ['recruiting', 'staff', 'practice', 'scouting', 'gear', 'schedule', 'posts', 'profile', 'account', 'feedback', 'lineup']) await nav(coach, x);
    assert.equal(await coach.locator('#nav a[href="#people"]').count() + await coach.locator('#nav a[href="#aid"]').count(), 0);

    // Two coaches change the same thing: the first one saved is kept, and the other is told.
    await nav(coach, 'roster'); await act(coach, 'player', 'n7'); await coach.fill('#f-note', 'From the assistant');
    await act(head, 'player', 'n7'); await head.fill('#f-note', 'From the head coach'); await head.click('dialog .primary'); await saved(head);
    await coach.click('dialog .primary'); await said(coach, 'Someone else changed'); assert((await coach.locator('main').innerText()).includes('From the head coach'));

    // Nothing shared yet; then a session, its drawings and the lineup.
    await nav(player, 'practice'); await player.waitForSelector('text=Nothing shared yet');
    await nav(head, 'practice'); await head.locator('[data-act=share]').first().click(); await said(head, 'can see'); await nav(head, 'lineup'); await act(head, 'lineup-ok'); await act(head, 'share'); await saved(head); await shot(head, 'lineup');
    await act(head, 'note').catch(() => {}); await head.evaluate(() => document.getElementById('dlg').close());
    await nav(head, 'posts'); await head.locator('[data-act=post]').first().click(); await head.fill('#f-title', 'Bus leaves early'); await head.selectOption('#f-to', 'everyone'); await head.fill('#f-text', 'Be there at 9.'); await head.click('dialog .primary'); await saved(head);
    await player.reload(); await player.waitForSelector('#nav a'); await nav(player, 'home'); await player.waitForSelector('text=Bus leaves early'); await shot(player, 'player-home');
    await nav(player, 'practice'); await player.locator('[data-act=open-plan]').first().click(); await shot(player, 'player-session'); await player.locator('[data-act=open-shared]').first().click(); await player.waitForSelector('.stage svg'); await shot(player, 'player-drawing');
    const run = player.locator('#play'); await run.click(); await player.waitForTimeout(300); await nav(player, 'lineup'); await shot(player, 'player-lineup');
    for (const x of ['home', 'schedule', 'roster', 'practice', 'lineup', 'mine', 'account', 'feedback']) { await nav(player, x); const over = await player.evaluate(() => document.documentElement.scrollWidth - innerWidth); assert(over <= 0, `player ${x} scrolls sideways by ${over}`); }
    assert(!/Quick feet|Only for Jo/.test(await player.content()));

    // The player lets the parent in.
    await nav(player, 'mine'); await shot(player, 'player-mine'); await act(player, 'family'); await said(player, 'can follow you');
    await parent.reload(); await parent.waitForSelector('text=Bus leaves early'); await nav(parent, 'schedule'); await shot(parent, 'parent-matches'); assert.equal(await parent.locator('#nav a[href="#practice"]').count(), 0);

    // The preview, an undo that reaches the server, access turned off, and every screen at phone width.
    await nav(head, 'people'); await act(head, 'preview', 'player'); await head.click('dialog .primary'); await head.waitForSelector('text=This is what a player sees'); await shot(head, 'preview'); await head.click('#saved a'); await head.waitForSelector('table.member');
    await nav(head, 'data'); await act(head, 'examples-out'); await saved(head); await head.click('#toast button'); await saved(head); await head.reload(); await head.waitForSelector('text=examples are in your library');
    await nav(head, 'people'); await head.locator('tr:has-text("sam@x.test") [data-act=person]').click(); await shot(head, 'person'); await act(head, 'person-stop'); await said(head, 'can\u2019t get back in');
    await coach.reload(); await coach.waitForSelector('[name=email]');
    await head.setViewportSize({ width: 360, height: 780 });
    for (const x of await head.$$eval('#nav a', a => a.map(y => y.hash.slice(1)))) { await nav(head, x); const over = await head.evaluate(() => document.documentElement.scrollWidth - innerWidth); assert(over <= 0, `${x} scrolls sideways by ${over}`); if (['people', 'data', 'home', 'account'].includes(x)) await shot(head, `phone-${x}`); }
    await head.setViewportSize({ width: 1280, height: 820 });

    // A new season keeps the old one, readable but not changeable.
    await nav(head, 'data'); await act(head, 'season-new'); await shot(head, 'new-season'); await head.click('dialog .primary'); await head.waitForSelector('text=The current season is 2027'); await nav(head, 'roster'); assert.equal(await head.locator('table tbody tr').count(), 10);
    await head.selectOption('#season', { label: '2026' }); await head.waitForSelector('text=This season is finished'); assert.equal(await head.locator('table tbody tr').count(), 12); await act(head, 'player', 'n4'); assert(await head.locator('#f-note').isDisabled()); assert.equal(await head.locator('dialog .primary').count(), 0); await head.click('[data-close]');

    // The superadmin's demo team, and signing in again with a code.
    await nav(owner, 'teams'); await owner.waitForSelector('text=What gets used'); await shot(owner, 'teams'); await act(owner, 'team-new'); await owner.fill('#f-name', 'Demo team'); await owner.selectOption('#f-level', 'd1'); await owner.check('#f-demo'); await owner.click('dialog .primary');
    await owner.waitForFunction(() => document.querySelector('#team')?.selectedOptions[0]?.textContent === 'Demo team'); await owner.waitForSelector('#nav a[href="#aid"]'); await nav(owner, 'home'); await shot(owner, 'demo');
    for (const x of await owner.$$eval('#nav a', a => a.map(y => y.hash.slice(1)))) await nav(owner, x);
    await act(owner, 'sign-out').catch(async () => { await nav(owner, 'account'); await act(owner, 'sign-out'); }); await owner.waitForSelector('[name=email]');
    await owner.fill('[name=email]', 'mike@x.test'); await owner.fill('[name=password]', PW); await owner.click('button.primary'); await owner.waitForSelector('[name=code]'); await owner.fill('[name=code]', totp(ownerKey, Date.now() + 30000)); await owner.click('button.primary'); await owner.waitForSelector('#nav a');
    assert.deepEqual(errs, []); console.log('hosted check passed');
  } catch (e) { for (const c of b.contexts()) for (const p of c.pages()) console.error('---', p.url(), (await p.evaluate(() => `${document.body.innerText.slice(0, 500)} | ${document.getElementById('dlg').innerText.slice(0, 300)}`).catch(String))); throw e;
  } finally { srv.kill(); await b.close(); fs.rmSync(data, { recursive: true, force: true }); }
})().catch(e => { console.error(e, errs); process.exit(1); });
