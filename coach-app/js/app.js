import * as L from './logic.js';
import { load, save, start } from './store.js';
import { PROGRAM } from './program.js';
import { openForm, closeDialog, toast } from './ui.js';
import * as T from './tactics.js';
import * as P from './freeplay.js';
import * as B from './library.js';
import { mount, run, live, runFree, pointOn } from './board.js';
import { who } from './views-board.js';
import * as team from './views-team.js';
import * as college from './views-college.js';
import * as admin from './views-admin.js';
import * as host from './views-host.js';
import * as member from './views-member.js';
import { preview, nextSeason, exampleSet, demoState } from './importer.js';
const { html, TODAY, uid } = L, H = L.HOSTED;

const VIEWS = H && !H.staff ? { ...member.views, account: host.account, feedback: admin.feedback } : { ...team, ...college, profile: admin.profile, feedback: admin.feedback, plans: admin.plans, ...(H ? host.views : {}) };
const EXTRA = H ? H.extra : [{ id: 'profile', name: 'Profile' }, { id: 'feedback', name: 'Feedback' }, { id: 'plans', name: 'Plans' }];
const modules = () => (H && !H.staff ? member.modules(s) : L.MODULES.filter(m => L.has(s.level, m.id)));
const $ = id => document.getElementById(id);
let s = load();
let route = 'home';
let warned = false;
const ui = { pos: 'All', type: 'All', gear: 'All', rpos: 'All', ctype: 'All', fb: 'All', q: '' };

const screenName = () => [...modules(), ...EXTRA].find(m => m.id === route)?.name || 'Touchline';

function render() {
  stop?.(); stop = null;
  const a = document.activeElement, keep = a?.closest?.('#main') && (a.id ? `#${CSS.escape(a.id)}` : a.dataset.tok ? `[data-tok="${a.dataset.tok}"]` : a.dataset.act ? `[data-act="${a.dataset.act}"][data-id="${CSS.escape(a.dataset.id ?? '')}"]` : null);
  const shut = [...document.querySelectorAll('#main details:not([open])')].map(d => d.id);
  const mods = modules();
  const link = m => html`<a href="#${m.id}" ${m.id === route ? html`aria-current="page"` : ''}>${m.name}${m.id === 'feedback' && s.feedback.length && !(H && !H.staff) ? ` (${s.feedback.length})` : ''}</a>`;
  $('nav').innerHTML = String(html`${mods.map(link)}<hr>${EXTRA.map(link)}`);
  if (!H) $('level').value = s.level;
  const note = H?.preview ? `This is what a ${H.role} sees. Nothing can be changed here.` : H?.readonly ? 'This season is finished, so it can be read but not changed.' : L.active?.notes?.[route];
  const box = note ? html`<p class="notice">${note}</p>` : '', view = VIEWS[route](s, ui);
  $('main').innerHTML = String(route === 'home' && !H?.preview && !H?.readonly ? html`${view}${box}` : html`${box}${view}`);
  $('who').textContent = H ? H.me.name : s.profile.name; if (H?.role === 'assistant') assistantView();
  document.title = `${screenName()} - Touchline`;
  for (const id of shut) if ($(id)) $(id).open = false;
  const play = $('board') && curPlay();
  if (play && !(H && (!H.staff || H.readonly))) mount($('board'), { play, i: ui.step, opts: boardOpts(play), change: fn => changePlay(p => { const at = B.spotOf(p).join(); fn(p); if (p.kind === 'set' && ui.step === 0 && B.spotOf(p).join() !== at) B.retag(p); }), select: id => { ui.sel = id; render(); }, busy: () => !!stop });
  if ($('map')) $('map').onclick = e => { if (!e.target.closest('.mk')) { ui.spot = pointOn($('map'), e).map((v, k) => Math.round(Math.min([68, 105][k], Math.max(0, v)))); render(); } };
  if (keep) $('main').querySelector(keep)?.focus({ preventScroll: true });
}
let stop = null; // ends the running animation
const curPlay = () => s.boards.find(b => b.id === ui.play);
const boardOpts = p => ({ edit: true, sel: ui.sel, who: who(s, p), runSolid: s.runSolid });
/** Take away what the server would refuse an assistant. */
function assistantView() {
  for (const b of $('main').querySelectorAll('[data-act=recruit][data-id=""],[data-act=profile],[data-act=staff]')) { if (b.classList.contains('link')) b.replaceWith(b.textContent); else b.remove(); }
  for (const c of $('main').querySelectorAll('.card[draggable]')) c.draggable = false;
}
const still = () => { if (H?.readonly) toast('This can be read but not changed.'); return !!H?.readonly; };
/** Every edit to a play goes through here so it can be undone. */
function changePlay(fn) {
  if (still()) return;
  const p = curPlay();
  (ui.hist ??= []).push({ p: structuredClone(p), step: ui.step });
  if (ui.hist.length > 60) ui.hist.shift();
  commit(() => fn(p));
}
/** Save typing without a redraw. */
function quiet(fn) { if (still()) return; const p = curPlay(); (ui.hist ??= []).push({ p: structuredClone(p), step: ui.step || 0 }); fn(p); persist(); document.querySelector('[data-act=undo-play]').disabled = false; }
function openPlay(id) { const p = s.boards.find(b => b.id === id); if (!p) return; Object.assign(ui, { tab: B.tabOf(p), play: id, step: 0, sel: null, hist: [] }); if (route === 'practice') { render(); scrollTo(0, 0); } else location.hash = 'practice'; }
const addPlay = p => { if (still()) return; const x = { id: uid(), ...p }; s.boards.push(x); persist(); openPlay(x.id); return x; };
function persist() {
  $('toast').hidden = true; // an older Undo would also take back whatever came after it
  if (!save(s) && !warned) { warned = true; toast('This browser is blocking storage, so changes will be lost when you close the page.'); }
}
function commit(fn, msg) { if (still()) return; fn(s); persist(); render(); if (msg) toast(msg); }
function commitUndo(fn, msg) {
  if (still()) return;
  const before = structuredClone(s);
  fn(s); persist(); render();
  toast(msg, () => { s = before; persist(); render(); });
}
function go() {
  const id = location.hash.slice(1) || 'home';
  ui.locked = null;
  ui.got = {};
  if (EXTRA.some(m => m.id === id) || modules().some(m => m.id === id)) route = id;
  else if (H) route = 'home';
  else { ui.locked = L.MODULES.find(m => m.id === id) || null; route = ui.locked ? 'plans' : 'home'; }
  closeDialog(); render(); scrollTo(0, 0); H?.seen(route);
  document.querySelector('#nav [aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' });
}

/** Standard add or edit for a record in list `key`. */
function edit(key, id, { noun, fields, blank = {}, check, after, extra, remove, locked, title = v => v.name || v.title || v.item }) {
  const cur = s[key].find(x => x.id === id);
  openForm({
    title: cur ? title(cur) : `Add ${noun}`, fields, value: cur || blank, extra, ...(locked ? { locked } : {}),
    check: v => check?.(v, cur),
    save: v => commit(() => { const rec = cur || { id: uid(), ...blank }; Object.assign(rec, v); if (!cur) s[key].push(rec); after?.(rec); }, cur ? 'Saved' : `Added ${title(v)}`),
    del: cur && (() => commitUndo(() => (remove ? remove(id) : (s[key] = s[key].filter(x => x.id !== id))), `Deleted ${title(cur)}`)),
  });
}
const F = (k, label, type, o = {}) => ({ k, label, type, ...o });
const sel = (k, label, options, o) => F(k, label, 'select', { options, ...o });
const staffNames = () => { const n = s.staff.map(p => p.name); return n.length ? n : ['Head coach']; };
const CONTACT = ['Call', 'Text', 'Email', 'Watched play', 'Campus visit', 'Off-campus visit'];
const curPlan = () => s.plans.find(p => p.id === ui.plan) || s.plans[0];
const pick = (k, clean = v => v) => id => { ui[k] = clean(id); render(); };

function logForm(rid) {
  openForm({ title: 'Log a contact', saveLabel: 'Save contact', value: { rid, date: TODAY, type: 'Call' },
    fields: [sel('rid', 'Recruit', s.recruits.map(r => [r.id, r.name])), sel('type', 'Contact', CONTACT), F('date', 'Date', 'date', { req: true }), sel('by', 'By', staffNames()), F('text', 'Notes', 'area')],
    check: () => (s.recruits.length ? '' : 'Add a recruit first.'),
    save: ({ rid: r, ...l }) => commit(() => s.recruits.find(x => x.id === r).log.push(l), 'Contact saved') });
}

const drawings = () => Object.keys(B.KIND).flatMap(k => s.boards.filter(b => b.kind === k).map(b => [b.id, `${B.KIND[k]}: ${b.name}`]));
const setRules = (k, v) => changePlay(p => { p.rules = P.setRule(p.rules, k, v); B.layFree(p); });

const ACT = {
  pos: pick('pos'), past: pick('past'), type: pick('type'), 'gear-f': pick('gear'), rpos: pick('rpos'), grad: pick('grad'), ctype: pick('ctype'), fb: pick('fb'), 'pick-plan': pick('plan'), 'pick-opp': pick('opp'),
  level: id => setLevel(id),
  primary: () => commit(() => { s.lineup.primary = s.lineup.shape; }, `${s.lineup.shape} is now your primary`),
  shape: id => commit(() => L.setShape(s, id)),

  player: id => edit('players', id, { noun: 'player', blank: { status: 'Available', year: 'Fr', pos: 'MID', foot: 'Right', aid: 0, back: '', note: '' }, remove: x => L.removePlayer(s, x),
    fields: [F('name', 'Name', 'text', { req: true, wide: true }), F('num', 'Shirt number', 'text', { req: true }), sel('pos', 'Position', L.POS), sel('also', 'Also plays', [['', 'Nowhere else'], ...L.POS]), sel('year', 'Class', L.YEARS), sel('foot', 'Preferred foot', ['Right', 'Left', 'Both']), sel('status', 'Availability', ['Available', 'Limited', 'Out']), F('back', 'Expected back', 'date'), F('town', 'Hometown'), F('note', 'Coaching notes', 'area', { hint: H ? 'Every coach can read this. Leave out medical details.' : 'Leave out medical details.' }), ...(H?.head ? [F('private', 'Head coach only', 'area', { hint: 'Assistants, players and parents never see this.' })] : [])],
    check: (v, cur) => { if (!/^\d{1,2}$/.test(v.num)) return 'Use a shirt number from 0 to 99.'; const o = s.players.find(p => String(p.num) === v.num && p !== cur); return o ? `${o.name} already wears ${v.num}.` : ''; } }),

  event: id => edit('events', id, { noun: 'event', blank: { type: 'Practice', date: TODAY, start: '16:30', end: '18:00', result: '' },
    fields: [F('title', 'Title', 'text', { req: true, wide: true }), sel('type', 'Type', ['Match', 'Practice', 'Lift', 'Meeting']), F('date', 'Date', 'date', { req: true }), F('start', 'Starts', 'time', { req: true }), F('end', 'Ends', 'time'), F('place', 'Place'), F('result', 'Result', 'text', { hint: 'For a finished match, such as W 2\u20131.' })],
    check: v => (v.end && v.end <= v.start ? 'The end time has to be after the start.' : '') }),
  attend: id => {
    const e = s.events.find(x => x.id === id);
    const ps = s.players.slice().sort((a, b) => a.num - b.num);
    const def = p => e.att?.[p.id] || (p.status === 'Out' ? 'Excused' : 'Present');
    openForm({ title: `Attendance: ${e.title}`, saveLabel: 'Save attendance', value: Object.fromEntries(ps.map(p => [p.id, def(p)])),
      fields: ps.map(p => sel(p.id, `${p.num} ${p.name}`, ['Present', 'Late', 'Excused', 'Absent'])), save: v => commit(() => { e.att = v; }, 'Attendance saved') });
  },

  slot: i => {
    const [pos] = L.SHAPES[s.lineup.shape][i], [a, b] = L.slots(s)[i];
    const starting = new Set(L.slots(s).map(x => x[0]));
    const opts = mark => [['', 'Nobody'], ...s.players.slice().sort((x, y) => x.num - y.num).map(p => [p.id, `${p.num} ${p.name}, ${p.pos}${p.status !== 'Available' ? ` (${p.status.toLowerCase()})` : ''}${mark && starting.has(p.id) ? ', starting' : ''}`])];
    openForm({ title: `${pos}, ${s.lineup.shape}`, value: { a, b }, fields: [sel('a', 'Starter', opts(true), { wide: true, hint: 'Choosing someone who starts elsewhere moves them here.' }), sel('b', 'Backup', opts(false), { wide: true })],
      check: v => (v.a && v.a === v.b && v.a === a ? 'Pick two different players.' : ''),
      save: v => commit(() => {
        const backup = v.a && v.a === v.b ? a : v.b; // promoting the backup swaps the two
        L.assign(s, i, 1, backup); L.assign(s, i, 0, v.a); if (backup) L.assign(s, i, 1, backup);
      }, 'Lineup saved') });
  },

  plan: id => edit('plans', id, { noun: 'practice plan', blank: { date: TODAY, target: 90, focus: '', blocks: [] }, after: r => { ui.plan = r.id; },
    fields: [F('title', 'Theme', 'text', { req: true, wide: true }), F('date', 'Date', 'date', { req: true }), F('target', 'Session length in minutes', 'number', { req: true, min: 1, step: 1 }), F('focus', 'What you want to see', 'area')] }),
  'dup-plan': id => commit(() => { const c = structuredClone(s.plans.find(p => p.id === id)); c.id = uid(); c.title += ' (copy)'; s.plans.push(c); ui.plan = c.id; }, 'Plan copied'),
  block: i => {
    const p = curPlan(), b = i === '' ? null : p.blocks[i];
    openForm({ title: b ? b.name : 'Add block', value: b || { min: 15 }, fields: [F('name', 'Activity', 'text', { req: true, wide: true }), F('min', 'Minutes', 'number', { req: true, min: 1, step: 1 }), sel('play', 'Drawing', [['', 'None'], ...drawings()]), F('note', 'Coaching points', 'area')],
      save: v => commit(() => { if (b) Object.assign(b, v); else p.blocks.push(v); }, 'Saved'), del: b && (() => commitUndo(() => p.blocks.splice(i, 1), `Deleted ${b.name}`)) });
  },
  'keep-block': i => { const b = curPlan().blocks[i]; commit(() => { const p = { id: uid(), ...B.newDrill({ name: b.name, min: b.min, points: b.note }) }; s.boards.push(p); b.play = p.id; }, `${b.name} is in your drills`); },
  'new-drill': where => openForm({ title: 'New drill', value: { min: 15 }, saveLabel: 'Add drill', fields: [F('name', 'Name', 'text', { req: true, wide: true }), F('min', 'Minutes', 'number', { req: true, min: 1, max: 180, step: 1 }), F('players', 'Players needed', 'number', { min: 1, max: 60, step: 1 }), F('needs', 'Equipment', 'text', { wide: true }), F('points', 'Coaching points', 'area')],
    save: v => { const p = { id: uid(), ...B.newDrill(v) }; if (where === 'session') { commit(() => { s.boards.push(p); curPlan().blocks.push(B.blockFrom(p)); }, `${p.name} added to the session and your drills`); return; } s.boards.push(p); persist(); openPlay(p.id); toast('Saved. Draw it here if you want to.'); } }),
  'pick-open': () => { ui.picking = true; render(); $('picker').scrollIntoView({ block: 'nearest' }); }, 'pick-done': () => { ui.picking = false; ui.dq = ''; ui.pickTags = []; render(); },
  'pick-from': id => { ui.from = id; ui.pickTags = []; render(); }, 'pick-tag': t => { ui.pickTags = (ui.pickTags || []).includes(t) ? ui.pickTags.filter(x => x !== t) : [...(ui.pickTags || []), t]; render(); },
  'pick-add': id => { const p = s.boards.find(b => b.id === id); commitUndo(() => curPlan().blocks.push(B.blockFrom(p)), `Added ${p.name}, ${B.minutesOf(p)} minutes`); },
  'to-session': id => { const p = s.boards.find(b => b.id === id); if (!s.plans.length) { toast('Make a session first, under Sessions.'); return; }
    openForm({ title: `Add ${p.name}`, value: { plan: curPlan().id, ...B.blockFrom(p) }, saveLabel: 'Add to session', fields: [sel('plan', 'Session', s.plans.map(x => [x.id, `${L.fmt(x.date)}: ${x.title}`]), { wide: true }), F('min', 'Minutes', 'number', { req: true, min: 1, step: 1 })],
      save: v => commit(() => { s.plans.find(x => x.id === v.plan).blocks.push({ ...B.blockFrom(p), min: v.min }); ui.plan = v.plan; }, `Added to ${s.plans.find(x => x.id === v.plan).title}`) }); },

  tab: id => { ui.tab = id; ui.play = null; ui.tags = []; render(); },
  'filter-tag': t => { ui.tags = (ui.tags || []).includes(t) ? ui.tags.filter(x => x !== t) : [...(ui.tags || []), t]; render(); }, 'clear-tags': () => { ui.tags = []; render(); },
  'toggle-tag': t => changePlay(p => { p.tags = p.tags.includes(t) ? p.tags.filter(x => x !== t) : [...p.tags, t]; }),
  'add-tag': () => { const v = $('new-tag').value; if (!v.trim()) { $('new-tag').focus(); return; } changePlay(p => { const t = B.addTag(s, v); if (!p.tags.includes(t)) p.tags.push(t); }); $('new-tag').focus({ preventScroll: true }); },
  'edit-tags': () => openForm({ title: 'Your tags', value: { tags: s.tags.join('\n') }, fields: [F('tags', 'One per line', 'area', { rows: 8, hint: 'Taking a tag off this list takes it off everything.' })], save: v => commitUndo(() => B.keepTags(s, v.tags.split('\n')), 'Tags saved') }),
  'set-type': pick('setType'), 'set-us': pick('setUs'),
  'new-set': () => { if (!ui.spot && !['penalty', 'kickoff'].includes(ui.setType)) { toast('Tap the field where it\u2019s taken, or pick a place.'); return; } addPlay(B.makeSet(ui.setType || 'corner', ui.spot || [34, 50], ui.setUs || 'att', s.lineup.primary)); ui.spot = null; },
  mirror: () => { changePlay(p => B.mirror(p)); toast('Moved to the other side. Undo puts it back.'); },
  'new-free': k => addPlay(B.makeFree(k)), 'free-steps': id => { addPlay(B.drawFree(s.boards.find(b => b.id === id))); toast('This is a copy to draw on. The free-play drill is still there.'); },
  rule: id => { const [k, d] = id.split(':'); setRules(k, curPlay().rules[k] + +d); }, 'rule-sides': v => setRules('sides', +v),
  'run-free': () => {
    if (stop) { render(); return; }
    const p = curPlay();
    stop = runFree($('free'), p, { speed: () => +(ui.speed || 1), label: m => (m.side === 'def' && m.team === 'them' ? '' : m.n),
      onsay: g => { $('score').innerHTML = String(html`<p id="hint" class="live-note">${g.say}</p><dl><div><dt>Us</dt><dd>${g.points.us}</dd></div><div><dt>Them</dt><dd>${g.points.them}</dd></div><div><dt>Best run of passes</dt><dd>${g.best}</dd></div><div><dt>Times won</dt><dd>${g.wins}</dd></div></dl>`); } });
    $('play').textContent = 'Stop'; $('free').scrollIntoView({ block: 'nearest' });
  },
  'open-play': openPlay, 'close-play': () => { ui.play = null; render(); },
  'new-play': k => addPlay(B.makeStart(k, s.lineup.primary)),
  'name-play': id => { const p = s.boards.find(b => b.id === id); openForm({ title: 'Rename', value: p, fields: [F('name', 'Name', 'text', { req: true, wide: true })], save: v => commit(() => { p.name = v.name; }, 'Renamed') }); },
  'dup-play': id => { const { id: _, ...p } = structuredClone(s.boards.find(b => b.id === id)); p.name += ' (copy)'; addPlay(p); toast('Copied. You\u2019re editing the copy.'); },
  'del-play': id => { const n = s.boards.find(b => b.id === id).name; ui.play = null; commitUndo(() => { s.boards = s.boards.filter(b => b.id !== id); for (const pl of s.plans) for (const b of pl.blocks) if (b.play === id) b.play = ''; }, `Deleted ${n}`); },
  step: k => { ui.step = +k; render(); },
  'add-step': () => { if (curPlay().frames.length >= 20) { toast('A play can have up to 20 steps.'); return; } ui.sel = null; changePlay(p => { ui.step = T.addStep(p, ui.step); }); },
  'del-step': () => changePlay(p => { ui.step = T.removeStep(p, ui.step); }),
  'undo-play': () => { const h = ui.hist.pop(); if (!h) return; s.boards[s.boards.findIndex(b => b.id === h.p.id)] = h.p; ui.step = h.step; ui.sel = null; persist(); render(); },
  give: id => changePlay(p => { p.frames[ui.step].ball = { h: id }; }),
  unmove: id => changePlay(p => { const f = p.frames[ui.step]; if (id === 'ball') delete f.ball; else delete f.pos[id]; delete f.bend[id]; }),
  'remove-tok': id => { ui.sel = null; changePlay(p => { if (p.gear.some(g => g.id === id)) p.gear = p.gear.filter(g => g.id !== id); else if (p.extra.some(e => e.id === id)) p.extra = p.extra.filter(e => e.id !== id); else p.off.push(id); for (const f of p.frames) { delete f.pos[id]; delete f.bend[id]; } }); },
  'add-tok': k => changePlay(p => {
    const n = p.gear.length + p.extra.length, x = 34 + ((n * 7) % 29) - 14, y = (p.view === 'own' ? 76 : p.view === 'half' ? 34 : 56) + ((n * 5) % 13) - 6, id = uid();
    if (['att', 'def', 'neutral'].includes(k)) p.extra.push({ id, side: k, n: k === 'neutral' ? 'N' : 1 + Math.max(p[k].shape ? 11 : 0, ...p.extra.filter(e => e.side === k).map(e => +e.n || 0)), x, y });
    else p.gear.push(k === 'zone' ? { id, kind: k, x: x - 7, y: y - 7, w: 14, h: 14 } : { id, kind: k, x, y });
    ui.sel = id;
  }),
  us: v => changePlay(p => { p.us = v; if (p.kind === 'set') B.retag(p); }), 'field-view': v => changePlay(p => { p.view = v; }), speed: v => { ui.speed = v; if (stop) for (const b of document.querySelectorAll('[data-act=speed]')) b.setAttribute('aria-pressed', b.dataset.id === v); else render(); },
  loop: () => { ui.loop = !ui.loop; const b = document.querySelector('[data-act=loop]'); b.textContent = `Repeat ${ui.loop ? 'on' : 'off'}`; b.setAttribute('aria-pressed', ui.loop); },
  simulate: () => { const p = curPlay(); if (!T.tokens(p).some(t => t.side === 'att' && t.pos !== 'GK')) { toast('Pick a formation for the offense first, or add attackers.'); return; } const from = ui.step; ui.sel = null; changePlay(x => { T.simulate(x, from); }); ui.step = from; ACT.play(); },
  play: () => {
    if (stop) { ui.step = stop(); stop = null; render(); return; }
    const p = curPlay(), n = p.frames.length; if (n < 2) return;
    ui.sel = null;
    stop = run($('board'), p, { from: ui.step >= n - 1 ? 0 : ui.step, opts: boardOpts(p), ms: () => 1500 / +(ui.speed || 1), loop: () => ui.loop,
      onstep: k => { ui.step = k; $('hint').textContent = p.frames[k].note || `Step ${k + 1}`; document.querySelectorAll('[data-act=step]').forEach((b, j) => b.setAttribute('aria-pressed', j === k)); },
      done: () => { stop = null; ui.step = n - 1; render(); } });
    $('play').textContent = 'Pause'; $('hint').classList.add('live-note');
    document.querySelector('.selbar')?.remove(); $('board').scrollIntoView({ block: 'nearest' });
  },
  up: i => swap(+i, -1), down: i => swap(+i, 1),

  gear: id => edit('gear', id, { noun: 'item', blank: { cond: 'Good', holder: '', due: '' }, title: v => `${v.item} ${v.tag}`.trim(),
    fields: [F('item', 'Item', 'text', { req: true, wide: true }), F('tag', 'Tag or number'), F('size', 'Size or count'), sel('cond', 'Condition', ['Good', 'Worn', 'Repair'])] }),
  'gear-out': id => openForm({ title: 'Check out', saveLabel: 'Check out', value: { due: H ? L.plusDays(TODAY, 30) : '2026-11-20' }, fields: [sel('holder', 'Player', s.players.map(p => [p.id, `${p.num} ${p.name}`]), { wide: true }), F('due', 'Due back', 'date', { req: true })],
    check: v => (v.holder ? '' : 'Add a player first.'), save: v => commit(() => Object.assign(s.gear.find(g => g.id === id), v), 'Checked out') }),
  'gear-in': id => commitUndo(() => Object.assign(s.gear.find(g => g.id === id), { holder: '', due: '' }), 'Returned to the shelf'),

  recruit: id => {
    const r = s.recruits.find(x => x.id === id);
    edit('recruits', id, { noun: 'recruit', locked: H?.role === 'assistant', blank: { grad: +TODAY.slice(0, 4) + 1, pos: 'MID', rating: 3, stage: 'Watching', read: 'Not sent', next: '', nextDate: '', gpa: '', log: [] }, after: x => { ui.grad = x.grad; },
      fields: [F('name', 'Name', 'text', { req: true, wide: true }), sel('stage', 'Stage', L.STAGES), F('grad', 'High school class', 'number', { req: true, min: 2026, max: 2035, step: 1 }), sel('pos', 'Position', L.POS), sel('rating', 'Soccer rating', [1, 2, 3, 4, 5].map(n => [n, `${n} of 5`])), F('club', 'Club'), F('town', 'Hometown'), F('gpa', 'GPA', 'number', { min: 0, max: 5, step: 0.01 }), sel('read', 'Admissions read', ['Not sent', 'Likely', 'Borderline', 'Unlikely']), F('next', 'Next step', 'text', { wide: true }), F('nextDate', 'By', 'date'), F('note', 'Evaluation', 'area')],
      extra: r ? html`<section class="log"><div class="head"><h3>Contacts</h3><button type="button" class="ghost" data-act="log" data-id="${r.id}">Log a contact</button></div>${r.log.length ? html`<ul class="rows">${r.log.slice().sort((a, b) => b.date.localeCompare(a.date)).map(l => html`<li><time>${L.fmt(l.date, { month: 'short', day: 'numeric' })}</time><div><b>${l.type}</b><small>${l.by}${l.text ? ': ' + l.text : ''}</small></div></li>`)}</ul>` : html`<p class="quiet">None recorded.</p>`}</section>` : '' });
  },
  log: id => { closeDialog(); logForm(id); },
  opp: id => edit('opps', id, { noun: 'opponent', after: r => { ui.opp = r.id; },
    fields: [F('name', 'Opponent', 'text', { req: true, wide: true }), F('date', 'We play them', 'date'), F('shape', 'Formation'), F('record', 'Record'), F('seen', 'How we scouted them'), F('plan', 'Our game plan', 'area', { rows: 5, hint: 'One point per line.' }), F('ball', 'With the ball', 'area'), F('noball', 'Without the ball', 'area'), F('sets', 'Set pieces', 'area'), F('keys', 'Players to know', 'area')] }),
  staff: id => edit('staff', id, { noun: 'staff member', blank: { access: 'Team only' }, fields: [F('name', 'Name or title', 'text', { req: true, wide: true }), F('role', 'Role'), sel('access', 'Can open', ['Everything', 'Team and recruiting', 'Team only', 'Schedule and equipment']), F('duties', 'Responsible for', 'area')] }),

  'aid-budget': () => openForm({ title: 'Aid budget', value: { n: s.aidBudget }, fields: [F('n', 'Full scholarships available', 'number', { req: true, min: 0, max: 99, step: 0.1 })], save: v => commit(() => { s.aidBudget = v.n; }, 'Saved') }),
  trip: id => edit('trips', id, { noun: 'trip', blank: { date: TODAY, party: [], budget: 0, spent: 0 },
    fields: [F('title', 'Trip', 'text', { req: true, wide: true }), F('date', 'Leaves on', 'date', { req: true }), F('leave', 'Leaves at', 'time'), F('transport', 'Transport'), F('hotel', 'Hotel'), F('budget', 'Budget in dollars', 'number', { min: 0 }), F('spent', 'Spent so far', 'number', { min: 0 }), F('plan', 'Itinerary', 'area', { rows: 5, hint: 'One stop per line.' })] }),
  party: id => {
    const t = s.trips.find(x => x.id === id), ps = s.players.slice().sort((a, b) => a.num - b.num);
    openForm({ title: `Travel party: ${t.title}`, value: Object.fromEntries(t.party.map(p => [p, true])), fields: ps.map(p => F(p.id, `${p.num} ${p.name}${p.status !== 'Available' ? ` (${p.status.toLowerCase()})` : ''}`, 'check')),
      save: v => commit(() => { t.party = ps.filter(p => v[p.id]).map(p => p.id); }, 'Travel party saved') });
  },

  profile: () => openForm({ title: 'Edit profile', value: { ...s.profile, team: s.team },
    fields: [F('name', 'Coach', 'text', { req: true }), F('title', 'Title'), F('team', 'Program', 'text', { req: true, wide: true }), F('conference', 'Conference'), F('field', 'Home field'), F('style', 'How we want to play', 'area', { hint: 'Shown on your profile. Later it can guide practice and game plans.' })],
    save: ({ team: t, ...v }) => commit(() => { s.team = t; Object.assign(s.profile, v); }, 'Profile saved') }),
  program: id => { try { localStorage.setItem('touchline.program', id); location.reload(); } catch { toast('This browser is blocking storage, so the program can\u2019t be switched.'); } },

  note: () => {
    const KEY = 'touchline.draft', get = () => { try { return localStorage.getItem(KEY) || ''; } catch { return ''; } }, set = v => { try { localStorage.setItem(KEY, v); } catch { /* draft is a convenience */ } };
    const screen = route === 'feedback' ? 'General' : screenName();
    const form = openForm({ title: `Feedback: ${screen}`, saveLabel: 'Save note', value: { kind: 'Change', text: get() },
      fields: [sel('kind', 'This', [['Works', 'Works for me'], ['Change', 'Should change'], ['Missing', 'Is missing something']], { wide: true }), F('text', 'Your note', 'area', { rows: 5, req: true }), F('must', 'I couldn\u2019t use the app without this', 'check', { wide: true })],
      save: v => { set(''); commit(() => s.feedback.push({ id: uid(), screen, ...v }), 'Note saved. Find it under Feedback.'); } });
    form.elements.text.oninput = e => set(e.target.value);
    form.elements.text.focus();
  },
  share: id => { const [k, i] = id.split(':'), r = k === 'lineup' ? s.lineup : s[k].find(x => x.id === i), n = r.name || r.title || 'the lineup'; commitUndo(() => { r.shared = !r.shared; }, r.shared ? `Players can no longer see ${n}` : `Players can see ${n} now${k === 'plans' ? ', with its drawings' : ''}`); },
  'lineup-ok': () => commitUndo(() => { delete s.lineup.guess; }, 'Lineup confirmed'),
  post: id => edit('posts', id, { noun: 'announcement', blank: { to: 'players', by: H?.me.name, at: TODAY }, fields: [F('title', 'Title', 'text', { req: true, wide: true }), sel('to', 'Who sees it', [['players', 'Players'], ['parents', 'Parents'], ['everyone', 'Players and parents'], ['staff', 'Coaches only']], { wide: true }), F('text', 'Message', 'area', { rows: 6, req: true })] }),
  'open-plan': id => { ui.plan = id; ui.play = null; render(); }, 'close-plan': () => { ui.plan = null; ui.play = null; render(); }, 'open-shared': id => { Object.assign(ui, { play: id, step: 0, sel: null }); render(); scrollTo(0, 0); },
  'del-note': id => commitUndo(() => { s.feedback = s.feedback.filter(f => f.id !== id); }, 'Note deleted'),
  copy: async () => { const box = $('copybox'); try { await navigator.clipboard.writeText(box.value); toast('Copied. Paste it into an email or message.'); } catch { box.focus(); box.select(); toast('Press copy on your keyboard: the notes are selected.'); } },
  reset: () => commitUndo(() => { const keep = s; s = start(); s.level = keep.level; s.feedback = keep.feedback; }, 'Sample restored. Your feedback was kept.'),
};
function swap(i, d) { commit(() => { const b = curPlan().blocks; if (b[i + d]) [b[i], b[i + d]] = [b[i + d], b[i]]; }); }
function setLevel(id) {
  s.level = id; persist();
  const want = ui.locked; // came here from a screen this level may now include
  if (want && L.has(id, want.id)) { if (location.hash === '#' + want.id) go(); else location.hash = want.id; }
  else go();
  toast(`Viewing as ${L.LEVELS.find(l => l.id === id).name}`);
}

if (H) Object.assign(ACT, host.actions({ get s() { return s; }, ui, F, sel, render, commitUndo, still, nextSeason, exampleSet, demoState }));
const LIVE = {
  'import-file': (_, v, el) => { const f = el.files[0]; el.value = ''; if (f) host.importFile(f, s, preview, (...a) => { commitUndo(...a); paint(); }); }, 'log-find': (_, v) => { ui.logq = v; render(); },
  drill: (k, v, el) => { if (!el.validity.valid) { toast(`Check ${el.labels[0].textContent.toLowerCase()}: ${el.validationMessage}`); el.value = curPlay()[k] || ''; return; } quiet(p => { p[k] = el.type === 'number' ? +v || '' : v.trim(); }); },
  'rule-set': (id, v) => setRules(id.slice(5), v), 'free-points': (_, v) => quiet(p => { p.points = v.trim(); }),
  'set-spot': (_, v) => { ui.spot = v ? v.split(',').map(Number) : null; render(); },
  'job-who': (id, v) => changePlay(p => { for (const e of p.extra) if (v && e.pid === v) e.pid = ''; p.extra.find(e => e.id === id).pid = v; }),
  job: (id, v) => quiet(p => { p.extra.find(e => e.id === id).job = v.trim(); }),
  'team-shape': (id, v) => changePlay(p => { const side = id.slice(0, 3); p[side].shape = v; p.off = p.off.filter(x => !new RegExp(`^${side[0]}\\d`).test(x)); }),
  'team-style': (id, v) => changePlay(p => T.setStyle(p, id.slice(0, 3), v)),
  auto: (id, v, el) => changePlay(p => { p[id].auto = el.checked; }),
  slide: (id, v) => { const [a, k] = id.split('.'); const p = curPlay(); if (ui.before != null) { p[a][k] = ui.before; ui.before = null; } changePlay(x => { x[a][k] = +v; }); },
  // No redraw here: it would swallow the tap on Add step that ended the typing.
  'step-note': (i, v) => quiet(p => { p.frames[i].note = v.trim(); }),
  'run-solid': (_, v, el) => commit(() => { s.runSolid = el.checked; }),
  status: (id, v) => commit(() => { const p = s.players.find(x => x.id === id); p.status = v; if (v === 'Available') p.back = ''; }),
  aid: (id, v) => commit(() => { s.players.find(x => x.id === id).aid = Math.min(100, Math.max(0, +v || 0)); }),
};

document.addEventListener('click', e => { const b = e.target.closest('[data-act]'); if (b) ACT[b.dataset.act](b.dataset.id ?? ''); });
document.addEventListener('change', e => {
  const c = e.target.dataset.change;
  if (c) { const id = e.target.id; LIVE[c](e.target.dataset.id, e.target.value, e.target); $(id)?.focus(); }
});
document.addEventListener('keydown', e => { const a = e.target.dataset?.enter; if (a && e.key === 'Enter') { e.preventDefault(); ACT[a](''); } });
document.addEventListener('input', e => {
  const slide = e.target.dataset.live;
  if (slide && !stop) { // redraw while the slider moves; the change event saves it
    const [a, k] = slide.split('.'), p = curPlay(); ui.before ??= p[a][k]; p[a][k] = +e.target.value;
    e.target.previousElementSibling.querySelector('b').textContent = e.target.value;
    const st = T.resolve(p); $('board').querySelector('.live').innerHTML = live(p, st, ui.step, boardOpts(p)); document.querySelector('.peek .live').innerHTML = live(p, st, ui.step, { ...boardOpts(p), edit: false });
  }
  const box = e.target.id;
  if (box !== 'q' && box !== 'dq') return;
  ui[box] = e.target.value; const at = e.target.selectionStart; render(); const q = $(box); q.focus(); q.setSelectionRange(at, at);
});
let dragged = null;
document.addEventListener('dragstart', e => { dragged = e.target.closest?.('.card')?.dataset.id || null; if (dragged) e.dataTransfer.setData('text/plain', dragged); });
document.addEventListener('dragover', e => { if (dragged && e.target.closest('[data-drop]')) e.preventDefault(); });
document.addEventListener('dragend', () => { dragged = null; });
document.addEventListener('drop', e => {
  const st = e.target.closest('[data-drop]')?.dataset.drop, r = s.recruits.find(x => x.id === dragged);
  if (!st || !r) return;
  e.preventDefault(); dragged = null;
  if (H?.role === 'assistant') { toast('The head coach moves recruits. You can log contacts.'); return; }
  if (r.stage !== st) commitUndo(() => { r.stage = st; }, `${r.name} moved to ${st}`);
});
/** The team's own colors, when it has them. */
function paint() {
  const theme = L.active?.theme || s.profile.theme;
  for (const mode of ['light', 'dark']) for (const [k, v] of Object.entries(theme?.[mode] || {})) if (/^[a-z-]{1,12}$/.test(k) && /^#[0-9a-f]{6}$/i.test(v)) document.documentElement.style.setProperty(`--${k}-${mode}`, v);
  if (theme) document.documentElement.classList.add('themed');
}
paint();
if (!H) {
  $('level').innerHTML = String(html`${L.LEVELS.map(l => html`<option value="${l.id}">${l.name}</option>`)}`);
  $('level').onchange = e => setLevel(e.target.value);
}
H?.attach({ busy: () => !!stop || $('dlg').open || ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName) && !!document.activeElement.closest('#main'), toast,
  replace: next => { s = next; ui.hist = []; $('toast').hidden = true; if (ui.play && !curPlay()) ui.play = null; paint(); render(); }, now: () => s });
addEventListener('hashchange', go);
go();
