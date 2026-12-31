// Pure rules. Nothing here touches the page.
import { PROGRAM } from './program.js';

/** The coach's own program, or null while looking at the invented sample. */
export const active = (() => {
  try { return globalThis.localStorage?.getItem('touchline.program') === 'sample' ? null : PROGRAM; } catch { return PROGRAM; }
})();

// The demo is pinned to mid-season so matches, applications and gear are all live.
// Running on a server with accounts, `HOSTED` holds the person, their team and what they may do (js/host.js).
export let HOSTED = null;
export let TODAY = active?.today || '2026-10-13';
/** Called once, before the app itself loads. */
export const hostWith = h => { HOSTED = h; TODAY = h.today; };
export const ROSTER_CAP = 28; // Division I women's soccer, schools covered by the House settlement

export const LEVELS = [
  { id: 'local', name: 'Local', price: 0, who: 'Volunteer and rec coaches', pitch: 'Know who is coming and where to be.' },
  { id: 'club', name: 'Club / High school', price: 49, who: 'Paid coaches with a season to plan', pitch: 'Plan the week, pick the team, track the kit.' },
  { id: 'college', name: 'College', price: 299, who: 'Division II, Division III, NAIA and junior college staffs', pitch: 'Build the next class and prepare for every opponent.' },
  { id: 'd1', name: 'Division I', price: 1500, who: 'Full-time staffs with compliance, aid and travel', pitch: 'Run the whole program from one place.' },
];

export const MODULES = [
  { id: 'home', name: 'Today', from: 'local', what: 'Today\u2019s plan and what needs you' },
  { id: 'roster', name: 'Roster', from: 'local', what: 'Players, availability and attendance' },
  { id: 'schedule', name: 'Schedule', from: 'local', what: 'Matches, practices and taking attendance' },
  { id: 'lineup', name: 'Lineup', from: 'club', what: 'Formation and depth at every position' },
  { id: 'practice', name: 'Practice plans', from: 'club', what: 'Sessions, and animated plays on the field' },
  { id: 'gear', name: 'Equipment', from: 'club', what: 'Who has what and when it is due' },
  { id: 'recruiting', name: 'Recruiting', from: 'college', what: 'Recruits from first look to commitment' },
  { id: 'scouting', name: 'Scouting', from: 'college', what: 'Opponent reports and game plans' },
  { id: 'staff', name: 'Staff', from: 'college', what: 'Who does what, and what they can see' },
  { id: 'contacts', name: 'Contact log', from: 'd1', what: 'Every recruit contact across the staff' },
  { id: 'aid', name: 'Roster and aid', from: 'd1', what: 'Roster cap and scholarship planning' },
  { id: 'travel', name: 'Travel', from: 'd1', what: 'Trips, travel party and budget' },
];

/** Starting state: the sample, with the program's own records laid over it. */
export const startState = (sample, program) => (program ? { ...sample, ...program.data(sample) } : sample);

const rank = id => LEVELS.findIndex(l => l.id === id);
export const has = (level, moduleId) => {
  const m = MODULES.find(x => x.id === moduleId);
  return !!m && rank(level) >= rank(m.from) && (!HOSTED || HOSTED.open(moduleId));
};

export const POS = ['GK', 'DEF', 'MID', 'FWD'];
export const YEARS = ['Fr', 'So', 'Jr', 'Sr', 'Gr'];
export const STAGES = ['Watching', 'Contacted', 'Visited', 'Applied', 'Admitted', 'Committed'];

export const overdueGear = (gear, today) => gear.filter(g => g.holder && g.due && g.due < today);
export const recruitsDue = (recruits, today) => recruits
  .filter(r => r.next && r.nextDate && r.nextDate <= today && r.stage !== 'Committed')
  .sort((a, b) => a.nextDate.localeCompare(b.nextDate));
export const byTime = (a, b) => (a.date + a.start).localeCompare(b.date + b.start);

/** Percent of sessions attended. Late counts as there; excused is left out. */
export function attendance(playerId, events) {
  let there = 0, all = 0;
  for (const e of events) {
    const a = e.att?.[playerId];
    if (!a || a === 'Excused') continue;
    all++;
    if (a !== 'Absent') there++;
  }
  return all ? Math.round(there / all * 100) : null;
}

export const classNeeds = (players, recruits, grad) => POS.map(pos => {
  const leaving = players.filter(p => p.pos === pos && (p.year === 'Sr' || p.year === 'Gr')).length;
  const coming = recruits.filter(r => r.pos === pos && r.stage === 'Committed' && +r.grad === grad).length;
  return { pos, leaving, coming, open: Math.max(0, leaving - coming) };
});

// Position name, x and y in percent; the team attacks up the board.
const FOUR = [['GK', 50, 90], ['LB', 13, 69], ['LCB', 37, 73], ['RCB', 63, 73], ['RB', 87, 69]];
const THREE = [['GK', 50, 90], ['LCB', 22, 72], ['CB', 50, 74], ['RCB', 78, 72]];
export const SHAPES = {
  '4-1-3-2': [...FOUR, ['DM', 50, 56], ['LM', 17, 38], ['CM', 50, 36], ['RM', 83, 38], ['ST', 35, 14], ['ST', 65, 14]],
  '4-3-3': [...FOUR, ['DM', 50, 54], ['LCM', 27, 43], ['RCM', 73, 43], ['LW', 15, 20], ['ST', 50, 13], ['RW', 85, 20]],
  '4-4-2': [...FOUR, ['LM', 14, 42], ['LCM', 37, 47], ['RCM', 63, 47], ['RM', 86, 42], ['ST', 35, 14], ['ST', 65, 14]],
  '4-2-3-1': [...FOUR, ['DM', 34, 53], ['DM', 66, 53], ['AM', 50, 34], ['LW', 15, 29], ['ST', 50, 12], ['RW', 85, 29]],
  '4-1-4-1': [...FOUR, ['DM', 50, 56], ['LM', 14, 33], ['LCM', 37, 38], ['RCM', 63, 38], ['RM', 86, 33], ['ST', 50, 13]],
  '3-5-2': [...THREE, ['RWB', 88, 46], ['DM', 50, 54], ['LCM', 31, 39], ['RCM', 69, 39], ['LWB', 12, 46], ['ST', 35, 14], ['ST', 65, 14]],
  '3-4-3': [...THREE, ['LM', 13, 45], ['LCM', 37, 49], ['RCM', 63, 49], ['RM', 87, 45], ['LW', 18, 20], ['ST', 50, 13], ['RW', 82, 20]],
  '5-3-2': [['GK', 50, 90], ['LWB', 12, 60], ['LCB', 30, 72], ['CB', 50, 75], ['RCB', 70, 72], ['RWB', 88, 60], ['DM', 50, 50], ['LCM', 27, 37], ['RCM', 73, 37], ['ST', 35, 14], ['ST', 65, 14]],
};
export const slots = s => s.lineup.slots[s.lineup.shape];

/** Put a player at depth 0 (starter) or 1 (backup). A starter can hold only one position. */
export function assign(s, slot, depth, id) {
  const all = slots(s);
  if (id && depth === 0) all.forEach(x => { if (x[0] === id) x[0] = ''; });
  if (id) all[slot] = all[slot].map(x => (x === id ? '' : x));
  all[slot][depth] = id;
}
const line = pos => (pos === 'GK' ? ['GK'] : /WB$/.test(pos) ? ['DEF', 'MID'] : /B$/.test(pos) ? ['DEF'] : /M$/.test(pos) ? ['MID'] : ['FWD']);
/** Which old spot fills each new spot: least total movement, preferring a line each starter plays. Tries every pairing. */
function refit(from, to, starters) {
  const cost = (n, o) => {
    const p = starters[o], fits = !p || line(to[n][0]).some(l => l === p.pos || l === p.also);
    const keeper = (from[o][0] === 'GK') !== (to[n][0] === 'GK');
    return (from[o][1] - to[n][1]) ** 2 + (from[o][2] - to[n][2]) ** 2 + (fits ? 0 : 3000) + (keeper ? 1e6 : 0);
  };
  // best[used] is the cheapest way to fill the first spots using that set of old spots.
  let best = new Map([[0, { c: 0, pick: [] }]]);
  for (let n = 0; n < to.length; n++) {
    const next = new Map();
    for (const [used, { c, pick }] of best) for (let o = 0; o < from.length; o++) {
      if (used & (1 << o)) continue;
      const key = used | (1 << o), total = c + cost(n, o);
      if (!next.has(key) || total < next.get(key).c) next.set(key, { c: total, pick: [...pick, o] });
    }
    best = next;
  }
  return [...best.values()][0].pick;
}
/** Switch formation. The first time, players move to the nearest spot that suits them; after that each formation keeps its own eleven. */
export function setShape(s, shape) {
  const from = slots(s);
  s.lineup.slots[shape] ??= refit(SHAPES[s.lineup.shape], SHAPES[shape], from.map(x => s.players.find(p => p.id === x[0]))).map(o => [...from[o]]);
  s.lineup.shape = shape;
}
/** Give a save from before primary formations the program's primary, keeping its players. */
export function withPrimary(s, primary) {
  if (!SHAPES[s.lineup.primary]) { setShape(s, primary); s.lineup.primary = primary; }
  return s;
}

export function removePlayer(s, id) {
  s.players = s.players.filter(p => p.id !== id);
  for (const all of Object.values(s.lineup.slots)) for (const x of all) x.forEach((v, i) => { if (v === id) x[i] = ''; });
  for (const g of s.gear) if (g.holder === id) { g.holder = ''; g.due = ''; }
  for (const t of s.trips) t.party = t.party.filter(p => p !== id);
  for (const e of s.events) if (e.att) delete e.att[id];
}

/** Win, loss, tie and goals from results such as "W 3\u20131". */
export function season(events) {
  const zero = () => ({ w: 0, l: 0, t: 0, gf: 0, ga: 0 });
  const out = { all: zero(), home: zero(), away: zero(), conf: zero() };
  for (const e of events) {
    const m = e.type === 'Match' && /^([WLDT])\s+(\d+)\D+(\d+)/.exec(e.result || '');
    if (!m) continue;
    for (const k of ['all', /^at /i.test(e.title) ? 'away' : 'home', ...(e.conf ? ['conf'] : [])]) {
      out[k][{ W: 'w', L: 'l', D: 't', T: 't' }[m[1]]]++; out[k].gf += +m[2]; out[k].ga += +m[3];
    }
  }
  return out;
}
export const wlt = r => `${r.w}\u2013${r.l}\u2013${r.t}`;
/** Goals scored by seniors, out of the squad's total. */
export const seniorGoals = players => players.reduce((o, p) => {
  const g = +p.g || 0; o.all += g; if (['Sr', 'Gr'].includes(p.year)) o.leaving += g; return o;
}, { leaving: 0, all: 0 });
/** Last name, with an initial when teammates share it. */
export function shortName(p, players) {
  const last = p.name.split(' ').slice(1).join(' ') || p.name;
  return players.some(q => q !== p && q.name !== p.name && q.name.endsWith(' ' + last)) ? `${p.name[0]}. ${last}` : last;
}

export const aidTotals = players => {
  const on = players.filter(p => +p.aid > 0);
  return { full: on.reduce((n, p) => n + +p.aid, 0) / 100, onAid: on.length };
};
export const minutes = plan => plan.blocks.reduce((n, b) => n + (+b.min || 0), 0);

export function feedbackText(notes) {
  const groups = Map.groupBy ? Map.groupBy(notes, n => n.screen) : notes.reduce((m, n) => m.set(n.screen, [...(m.get(n.screen) || []), n]), new Map());
  return ['Touchline feedback', ...[...groups].map(([screen, ns]) =>
    `\n${screen}\n${ns.map(n => `- ${n.kind}${n.must ? ' (must have)' : ''}: ${n.text}`).join('\n')}`)].join('\n');
}

export const uid = () => 'x' + Math.random().toString(36).slice(2, 10);

// Dates are plain YYYY-MM-DD strings, read as local days.
const day = d => { const [y, m, n] = d.split('-').map(Number); return new Date(y, m - 1, n); };
export const fmt = (d, o = { weekday: 'short', month: 'short', day: 'numeric' }) => (d ? day(d).toLocaleDateString('en-US', o) : '');
export const plusDays = (d, n) => { const x = day(d); x.setDate(x.getDate() + n); return iso(x); };
export const iso = x => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`;
export const daysTo = d => Math.round((day(d) - day(TODAY)) / 864e5);
export const when = d => { const n = daysTo(d); return n === 0 ? 'Today' : n === 1 ? 'Tomorrow' : n === -1 ? 'Yesterday' : fmt(d); };
export const clock = t => { if (!t) return ''; const [h, m] = t.split(':').map(Number); return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${h < 12 ? 'am' : 'pm'}`; };
export const money = n => (+n || 0).toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 });

// Escaping template: every value is escaped unless it is itself html`...`.
class Html { constructor(s) { this.s = s; } toString() { return this.s; } }
export const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const out = v => (v instanceof Html ? v.s : Array.isArray(v) ? v.map(out).join('') : v === false || v == null ? '' : esc(v));
/** For markup this app built itself. Never pass it anything a person typed. */
export const raw = s => new Html(s);
export const html = (parts, ...vals) => new Html(parts.reduce((a, p, i) => a + out(vals[i - 1]) + p));
