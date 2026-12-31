// Bringing data in: a season file, the example drills, an invented demo team, and next year's season.
import { SHAPES, POS, YEARS, removePlayer, plusDays, daysTo, TODAY } from './logic.js';
import { flatten, blank, emptyLineup } from './sync.js';
import { samples } from './library.js';
import { seed } from './seed.js';

const str = (v, n = 200) => (typeof v === 'string' ? v.trim().slice(0, n) : typeof v === 'number' ? String(v) : '');
const id = v => { if (!/^[\w-]{1,64}$/.test(v)) throw new Error('A record in that file has no usable id.'); return v; };
const date = v => (/^\d{4}-\d\d-\d\d$/.test(v) ? v : '');
const list = v => (Array.isArray(v) ? v : []);

/** Read a season file and work out what it would add or change. Nothing is saved until apply(s) is called. */
export function preview(file, s) {
  if (file?.format === 'touchline-examples') throw new Error('The examples are built in. Use \u201cAdd the examples\u201d instead of this file.');
  if (file?.format !== 'touchline-season' || file.version !== 1) throw new Error('That isn\u2019t a Touchline season file.');
  const nums = { games: 'gp', starts: 'gs', minutes: 'min', goals: 'g', assists: 'a', saves: 'sv' };
  const ids = {}; // the file's id -> ours, when the same person is already on the roster
  const players = list(file.players).map(p => {
    const name = str(p.name, 80), mine = s.players.find(x => x.id === p.id) || s.players.find(x => x.name.toLowerCase() === name.toLowerCase());
    if (!name) throw new Error('A player in that file has no name.');
    const st = p.stats_2026 || p.stats || {}, x = { id: ids[p.id] = mine?.id || id(p.id), num: str(p.number, 2), name, pos: POS.includes(p.position) ? p.position : 'MID', also: POS.includes(p.second_position) ? p.second_position : '', year: YEARS.includes(p.class_2026 || p.class) ? p.class_2026 || p.class : 'Fr', town: str(p.hometown) };
    for (const [k, to] of Object.entries(nums)) if (Number.isFinite(st[k])) x[to] = st[k];
    if (st.goals_against_average != null) x.gaa = Number(st.goals_against_average).toFixed(2);
    return { status: 'Available', back: '', note: '', aid: 0, foot: '', ...mine, ...x };
  });
  const events = list(file.matches).map(m => ({ end: '', ...s.events.find(e => e.id === m.id), id: id(m.id), type: 'Match', title: `${m.site === 'away' ? 'at' : 'vs'} ${str(m.opponent, 80)}`, date: date(m.date), start: /^\d\d:\d\d$/.test(m.start) ? m.start : '', place: str(m.place), result: str(m.result_text, 30), conf: !!m.conference, note: str(m.note) }));
  if (events.some(e => !e.date)) throw new Error('A match in that file has no date.');
  const named = (key, rows, make) => list(rows).map((r, i) => { const mine = s[key].find(x => x.name.toLowerCase() === str(r.name).toLowerCase()); return { ...make(r), ...mine, id: mine?.id || `${key[0]}${key === 'opps' ? 'p' : 't'}${i}`, name: str(r.name, 80) }; });
  const staff = named('staff', file.staff, r => ({ role: str(r.title), access: 'Team only', duties: '' }));
  const opps = named('opps', file.opponents, r => ({ date: '', shape: '', record: '', seen: str(r.seen_2026), ball: '', noball: '', sets: '', keys: '', plan: '' }));
  const f = file.lineup, had = Object.values(s.lineup.slots).flat(2).some(Boolean);
  const lineup = !had && SHAPES[f?.formation] && list(f.spots).length === 11 ? { ...emptyLineup(f.formation), guess: f.status === 'guess', slots: { [f.formation]: f.spots.map(x => [ids[x.starter_id] || '', ids[x.backup_id] || '']) } } : null;
  const t = file.team || {}, groups = { players, events, staff, opps }, lines = [];
  const names = { players: 'Players', events: 'Matches', staff: 'Staff', opps: 'Opponents' };
  let total = 0;
  for (const [k, rows] of Object.entries(groups)) {
    const add = rows.filter(r => !s[k].some(x => x.id === r.id)).length, change = rows.filter(r => { const x = s[k].find(y => y.id === r.id); return x && JSON.stringify(sorted(x)) !== JSON.stringify(sorted(r)); }).length;
    total += add + change; lines.push(`${names[k]}: ${[[add, 'new'], [change, 'changed'], [rows.length - add - change, 'already here']].filter(([n]) => n).map(([n, t]) => `${n} ${t}`).join(', ') || 'none in the file'}`);
  }
  if (lineup) { total++; lines.push(`A ${f.formation} lineup${lineup.guess ? ', marked as a guess to check' : ''}`); } else if (f) lines.push('Your lineup stays as it is');
  const both = { light: colors(file.theme?.light), dark: colors(file.theme?.dark) };
  const theme = Object.values(both).every(c => COLORS.every(k => c[k])) ? both : null; // a partial set would leave parts of the screen unreadable
  if (theme && !['light', 'dark'].every(m => COLORS.every(k => s.profile.theme?.[m]?.[k] === theme[m][k]))) { total++; lines.push('The team\u2019s colors'); }
  const r = tally(events); lines.push(`Record ${r.w}\u2013${r.l}\u2013${r.t}, goals ${r.gf}\u2013${r.ga}. Check this against what you know.`);
  return { lines, total, apply(s) {
    for (const [k, rows] of Object.entries(groups)) for (const row of rows) { const i = s[k].findIndex(x => x.id === row.id); if (i < 0) s[k].push(row); else s[k][i] = row; }
    if (lineup) s.lineup = lineup;
    if (t.name && !had) s.team = str(t.name, 80);
    Object.assign(s.profile, { conference: s.profile.conference || str(t.conference), field: s.profile.field || str(t.home_field), source: str(file.source || file.about, 600) });
    if (theme) s.profile.theme = theme;
    const head = list(file.staff).find(x => /head/i.test(x.title)); if (head && !s.profile.name) Object.assign(s.profile, { name: str(head.name, 80), title: str(head.title, 80) });
  } };
}
const sorted = o => Object.fromEntries(Object.entries(o).sort(([a], [b]) => (a < b ? -1 : 1)));
const COLORS = ['kit', 'bib', 'bg', 'ink', 'soft', 'line', 'panel', 'act', 'act-ink'];
const colors = o => Object.fromEntries(Object.entries(o || {}).filter(([k, v]) => COLORS.includes(k) && /^#[0-9a-f]{6}$/i.test(v)));
const tally = es => es.reduce((o, e) => { const m = /^([WLT]) (\d+)\D(\d+)/.exec(e.result); if (m) { o[m[1].toLowerCase()]++; o.gf += +m[2]; o.ga += +m[3]; } return o; }, { w: 0, l: 0, t: 0, gf: 0, ga: 0 });

/** The built-in example drawings, and one session made from them. Everything is marked so it can be deleted at once. */
export function exampleSet(day = TODAY) {
  const boards = samples().map(b => ({ ...b, id: `ex-${b.id}`, example: true }));
  const has = n => boards.find(b => b.id === `ex-b-${n}`)?.id || '';
  return { boards, plans: [{ id: 'ex-session', example: true, title: 'Example session', date: day, target: 90, focus: 'An example to copy or delete.', blocks: [{ name: 'Rondo', min: 15, play: has('rondo'), note: 'Two touch' }, { name: 'Transitional rondo', min: 15, play: has('trans'), note: '' }, { name: 'Attacking corners', min: 15, play: has('corner'), note: '' }] }] };
}

/** The invented team, with its calendar moved to today, as records for a new demo team. */
export function demoState() {
  const by = -daysTo('2026-10-13'), shift = v => (typeof v === 'string' && /^\d{4}-\d\d-\d\d$/.test(v) ? plusDays(v, by) : Array.isArray(v) ? v.map(shift) : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, shift(x)])) : v);
  return { ...blank(), ...shift(seed()), posts: [] };
}

const UP = { Fr: 'So', So: 'Jr', Jr: 'Sr', Sr: 'Gr', Gr: 'Gr' };
/** Next season's records: the roster a class older, with the leavers gone and nothing from last year's calendar. */
export function nextSeason(s, leaving) {
  const n = structuredClone(s);
  for (const p of leaving) removePlayer(n, p);
  for (const p of n.players) { p.year = UP[p.year] || p.year; p.status = 'Available'; p.back = ''; for (const k of ['gp', 'gs', 'min', 'g', 'a', 'gaa', 'sv']) delete p[k]; }
  for (const o of n.opps) { o.date = ''; o.shared = false; }
  for (const b of n.boards) for (const e of b.extra || []) if (leaving.includes(e.pid)) e.pid = '';
  Object.assign(n, { events: [], plans: [], trips: [], feedback: [], posts: [] }); delete n.lineup.shared; delete n.profile.source;
  return flatten(n);
}
