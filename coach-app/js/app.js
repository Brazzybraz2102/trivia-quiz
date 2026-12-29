import * as L from './logic.js';
import { load, save, start } from './store.js';
import { PROGRAM } from './program.js';
import { openForm, closeDialog, toast } from './ui.js';
import * as team from './views-team.js';
import * as college from './views-college.js';
import * as admin from './views-admin.js';
const { html, TODAY, uid } = L;

const VIEWS = { ...team, ...college, profile: admin.profile, feedback: admin.feedback, plans: admin.plans };
const EXTRA = [{ id: 'profile', name: 'Profile' }, { id: 'feedback', name: 'Feedback' }, { id: 'plans', name: 'Plans' }];
const $ = id => document.getElementById(id);
let s = load();
let route = 'home';
let warned = false;
const ui = { pos: 'All', type: 'All', gear: 'All', rpos: 'All', ctype: 'All', fb: 'All', q: '' };

const screenName = () => [...L.MODULES, ...EXTRA].find(m => m.id === route).name;

function render() {
  const mods = L.MODULES.filter(m => L.has(s.level, m.id));
  const link = m => html`<a href="#${m.id}" ${m.id === route ? html`aria-current="page"` : ''}>${m.name}${m.id === 'feedback' && s.feedback.length ? ` (${s.feedback.length})` : ''}</a>`;
  $('nav').innerHTML = String(html`${mods.map(link)}<hr>${EXTRA.map(link)}`);
  $('level').value = s.level;
  const note = L.active?.notes?.[route];
  const box = note ? html`<p class="notice">${note}</p>` : '', view = VIEWS[route](s, ui);
  $('main').innerHTML = String(route === 'home' ? html`${view}${box}` : html`${box}${view}`);
  $('who').textContent = s.profile.name;
  document.title = `${screenName()} - Touchline`;
}
function persist() {
  if (!save(s) && !warned) { warned = true; toast('This browser is blocking storage, so changes will be lost when you close the page.'); }
}
function commit(fn, msg) { fn(s); persist(); render(); if (msg) toast(msg); }
function commitUndo(fn, msg) {
  const before = structuredClone(s);
  fn(s); persist(); render();
  toast(msg, () => { s = before; persist(); render(); });
}
function go() {
  const id = location.hash.slice(1) || 'home';
  ui.locked = null;
  if (EXTRA.some(m => m.id === id) || L.has(s.level, id)) route = id;
  else { ui.locked = L.MODULES.find(m => m.id === id) || null; route = ui.locked ? 'plans' : 'home'; }
  closeDialog(); render(); scrollTo(0, 0);
  document.querySelector('#nav [aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' });
}

/** Standard add or edit for a record in list `key`. */
function edit(key, id, { noun, fields, blank = {}, check, after, extra, remove, title = v => v.name || v.title || v.item }) {
  const cur = s[key].find(x => x.id === id);
  openForm({
    title: cur ? title(cur) : `Add ${noun}`, fields, value: cur || blank, extra,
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

const ACT = {
  pos: pick('pos'), past: pick('past'), type: pick('type'), 'gear-f': pick('gear'), rpos: pick('rpos'), grad: pick('grad'), ctype: pick('ctype'), fb: pick('fb'), 'pick-plan': pick('plan'), 'pick-opp': pick('opp'),
  level: id => setLevel(id),
  primary: () => commit(() => { s.lineup.primary = s.lineup.shape; }, `${s.lineup.shape} is now your primary`),
  shape: id => commit(() => L.setShape(s, id)),

  player: id => edit('players', id, { noun: 'player', blank: { status: 'Available', year: 'Fr', pos: 'MID', foot: 'Right', aid: 0, back: '', note: '' }, remove: x => L.removePlayer(s, x),
    fields: [F('name', 'Name', 'text', { req: true, wide: true }), F('num', 'Shirt number', 'text', { req: true }), sel('pos', 'Position', L.POS), sel('also', 'Also plays', [['', 'Nowhere else'], ...L.POS]), sel('year', 'Class', L.YEARS), sel('foot', 'Preferred foot', ['Right', 'Left', 'Both']), sel('status', 'Availability', ['Available', 'Limited', 'Out']), F('back', 'Expected back', 'date'), F('town', 'Hometown'), F('note', 'Coaching notes', 'area', { hint: 'Leave out medical details.' })],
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
    openForm({ title: b ? b.name : 'Add block', value: b || { min: 15 }, fields: [F('name', 'Activity', 'text', { req: true, wide: true }), F('min', 'Minutes', 'number', { req: true, min: 1, step: 1 }), F('note', 'Coaching points', 'area')],
      save: v => commit(() => { if (b) Object.assign(b, v); else p.blocks.push(v); }, 'Saved'), del: b && (() => commitUndo(() => p.blocks.splice(i, 1), `Deleted ${b.name}`)) });
  },
  up: i => swap(+i, -1), down: i => swap(+i, 1),

  gear: id => edit('gear', id, { noun: 'item', blank: { cond: 'Good', holder: '', due: '' }, title: v => `${v.item} ${v.tag}`.trim(),
    fields: [F('item', 'Item', 'text', { req: true, wide: true }), F('tag', 'Tag or number'), F('size', 'Size or count'), sel('cond', 'Condition', ['Good', 'Worn', 'Repair'])] }),
  'gear-out': id => openForm({ title: 'Check out', saveLabel: 'Check out', value: { due: '2026-11-20' }, fields: [sel('holder', 'Player', s.players.map(p => [p.id, `${p.num} ${p.name}`]), { wide: true }), F('due', 'Due back', 'date', { req: true })],
    check: v => (v.holder ? '' : 'Add a player first.'), save: v => commit(() => Object.assign(s.gear.find(g => g.id === id), v), 'Checked out') }),
  'gear-in': id => commitUndo(() => Object.assign(s.gear.find(g => g.id === id), { holder: '', due: '' }), 'Returned to the shelf'),

  recruit: id => {
    const r = s.recruits.find(x => x.id === id);
    edit('recruits', id, { noun: 'recruit', blank: { grad: 2027, pos: 'MID', rating: 3, stage: 'Watching', read: 'Not sent', next: '', nextDate: '', gpa: '', log: [] }, after: x => { ui.grad = x.grad; },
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

const LIVE = {
  status: (id, v) => commit(() => { const p = s.players.find(x => x.id === id); p.status = v; if (v === 'Available') p.back = ''; }),
  aid: (id, v) => commit(() => { s.players.find(x => x.id === id).aid = Math.min(100, Math.max(0, +v || 0)); }),
};

document.addEventListener('click', e => { const b = e.target.closest('[data-act]'); if (b) ACT[b.dataset.act](b.dataset.id ?? ''); });
document.addEventListener('change', e => {
  const c = e.target.dataset.change;
  if (c) { const id = e.target.id; LIVE[c](e.target.dataset.id, e.target.value); $(id)?.focus(); }
});
document.addEventListener('input', e => {
  if (e.target.id !== 'q') return;
  ui.q = e.target.value; const at = e.target.selectionStart; render(); const q = $('q'); q.focus(); q.setSelectionRange(at, at);
});
let dragged = null;
document.addEventListener('dragstart', e => { dragged = e.target.closest?.('.card')?.dataset.id || null; if (dragged) e.dataTransfer.setData('text/plain', dragged); });
document.addEventListener('dragover', e => { if (dragged && e.target.closest('[data-drop]')) e.preventDefault(); });
document.addEventListener('dragend', () => { dragged = null; });
document.addEventListener('drop', e => {
  const st = e.target.closest('[data-drop]')?.dataset.drop, r = s.recruits.find(x => x.id === dragged);
  if (!st || !r) return;
  e.preventDefault(); dragged = null;
  if (r.stage !== st) commitUndo(() => { r.stage = st; }, `${r.name} moved to ${st}`);
});
for (const mode of ['light', 'dark']) for (const [k, v] of Object.entries(L.active?.theme?.[mode] || {})) document.documentElement.style.setProperty(`--${k}-${mode}`, v);
if (L.active?.theme) document.documentElement.classList.add('themed');
$('level').innerHTML = String(html`${L.LEVELS.map(l => html`<option value="${l.id}">${l.name}</option>`)}`);
$('level').onchange = e => setLevel(e.target.value);
addEventListener('hashchange', go);
go();
