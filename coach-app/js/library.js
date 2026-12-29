// What a coach keeps for practice: set pieces, plays and drills, and the tags that sort them.
import { SHAPES } from './logic.js';
import * as T from './tactics.js';
import * as P from './freeplay.js';

const W = T.W, H = T.H, dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
/** Tab for each kind. Drills are either drawn step by step ('drill') or free play run by rules ('free'). */
export const TABS = { sessions: 'Sessions', drill: 'Drills', play: 'Plays', set: 'Set pieces' };
export const KIND = { set: 'Set piece', play: 'Play', drill: 'Drill', free: 'Free play' };
export const tabOf = p => (p.kind === 'free' ? 'drill' : p.kind);

// Tags
export const WHERE = ['Left wing', 'Middle', 'Right wing', 'Attacking third', 'Midfield', 'Defensive third', 'Penalty box'];
export const TOPIC = ['Build-out', 'Possession', 'Pressing', 'Transition', 'Counter attack', 'Crossing', 'Finishing', 'Warm-up'];
export const allTags = s => [...WHERE, ...TOPIC, ...s.tags];
export function addTag(s, name) { // returns the tag to use, or '' when there is nothing to add
  const t = String(name).trim().replace(/\s+/g, ' ').slice(0, 30), same = allTags(s).find(x => x.toLowerCase() === t.toLowerCase());
  if (t && !same) s.tags.push(t);
  return same || t;
}
export function keepTags(s, names) { // the coach's own list, as edited; tags taken off it come off everything
  const old = s.tags; s.tags = []; for (const n of names) addTag(s, n);
  const gone = old.filter(t => !s.tags.includes(t));
  for (const b of s.boards) b.tags = b.tags.filter(t => !gone.includes(t));
}
export const usedTags = (s, list) => allTags(s).map(t => [t, list.filter(b => b.tags.includes(t)).length]).filter(x => x[1]);
export const matching = (list, tags) => list.filter(b => tags.every(t => b.tags.includes(t)));

/** Where on the field, from our point of view: when they attack, the attacking third is our defensive third. */
export function place([x, y], us = 'att') {
  if (us === 'def') { x = W - x; y = H - y; }
  const box = x > 13.85 && x < 54.15 && (y < 16.5 || y > 88.5);
  return [x < 22 ? 'Left wing' : x > 46 ? 'Right wing' : 'Middle', y < 35 ? 'Attacking third' : y <= 70 ? 'Midfield' : 'Defensive third', ...(box ? ['Penalty box'] : [])];
}
export const spotOf = p => { const b = T.resolve(p)[0].ball; return [Math.min(W, Math.max(0, b[0])), Math.min(H, Math.max(0, b[1]))]; };
export const retag = p => { p.tags = [...place(spotOf(p), p.us), ...(p.tags || []).filter(t => !WHERE.includes(t))]; return p; };

// Filling a session
export const minutesOf = p => (p.kind === 'free' ? P.totalMinutes(p.rules) : +p.min || 15);
export const playersOf = p => (p.kind === 'free' ? P.headcount(p.rules) : +p.players || T.tokens(p).length);
/** A session block made from something in the collection. The session keeps its own copy of the words and minutes. */
export const blockFrom = p => ({ name: p.name, min: minutesOf(p), note: p.points || (p.kind === 'free' ? '' : p.frames.map(f => f.note).filter(Boolean).join(' ')), play: p.id });
export const usedIn = (s, id) => s.plans.filter(pl => pl.blocks.some(b => b.play === id)).length;
export const newDrill = v => ({ ...makeStart('empty'), name: v.name, min: v.min || 15, players: v.players || '', needs: v.needs || '', points: v.points || '' });
export const search = (list, q) => { const w = q.trim().toLowerCase(); return w ? list.filter(p => [p.name, p.points, ...p.tags].join(' ').toLowerCase().includes(w)) : list; };

// Set pieces
export const SETS = { corner: 'Corner', free: 'Free kick', throw: 'Throw-in', goalkick: 'Goal kick', penalty: 'Penalty', kickoff: 'Kickoff' };
/** The closest legal spot for that kind of set piece. */
export function snap(type, [x, y]) {
  const right = x > W / 2, c = (v, a, b) => Math.min(b, Math.max(a, v));
  if (type === 'corner') return [right ? W - 0.6 : 0.6, 0.6];
  if (type === 'throw') return [right ? W : 0, c(y, 2, H - 2)];
  if (type === 'goalkick') return [right ? 40 : 28, 99.8];
  if (type === 'penalty') return [34, 11];
  if (type === 'kickoff') return [34, 52.5];
  return [c(x, 1.5, W - 1.5), x > 13.85 && x < 54.15 ? c(y, 18.5, H - 2) : c(y, 1.5, H - 2)];
}
export function setName(type, spot, us = 'att') {
  const [side, third] = place(spot, us), l = side === 'Left wing' ? 'Left' : side === 'Right wing' ? 'Right' : '';
  const n = type === 'corner' ? `${l} corner` : type === 'throw' ? `${l} throw-in, ${third.toLowerCase()}` : type === 'free' ? `${l || 'Central'} free kick, ${third.toLowerCase()}` : SETS[type];
  return us === 'def' ? `Defend: ${n[0].toLowerCase()}${n.slice(1)}` : n;
}
/** People around a set piece at `spot`: starting places with a job each, and a first idea to edit. */
export function makeSet(type, at, us = 'att', shape = '4-1-3-2') {
  const spot = snap(type, at), flip = spot[0] < W / 2, b = flip ? [W - spot[0], spot[1]] : spot; // drawn for the right side, then mirrored
  const deep = type === 'goalkick' || type === 'kickoff' || (type === 'free' && b[1] > 48);
  let p;
  if (deep) p = fromShapes(type, spot, shape, us);
  else {
    const [att, def, steps] = around(type, b), men = (side, l) => l.map(([x, y, job, gk], i) => ({ id: `${side[0]}x${i}`, side, n: gk ? 1 : i + (side === 'att' ? 2 : 1), x, y, job: job || '', ...(gk ? { gk: true } : {}) }));
    p = T.newPlay({ view: b[1] > 68 ? 'own' : b[1] > 38 ? 'mid' : 'half', at: b, extra: [...men('att', att), ...men('def', def)], att: { auto: false }, def: { auto: false }, frames: [{ ball: { x: b[0], y: b[1] } }, ...steps] });
    if (type !== 'throw') for (const e of p.extra) if (e.side === 'def' && !e.gk) { const d = dist([e.x, e.y], b); if (d < 9.3) { e.x += (e.x - b[0]) / d * (9.3 - d); e.y += (e.y - b[1]) / d * (9.3 - d); } }
    for (const e of p.extra) { e.x = Math.min(W - 1, Math.max(1, e.x)); e.y = Math.min(H - 1, Math.max(1, e.y)); }
    if (flip) mirror(p);
  }
  Object.assign(p, { kind: 'set', set: type, us, name: setName(type, spot, us), tags: [] });
  return retag(p);
}
function around(type, b) {
  const gk = [34, 1.2, 'Keeper', true], rest = [[24, 52, 'Stay back'], [44, 52, 'Stay back']];
  if (type === 'corner') return [
    [[66.4, 2.6, 'Takes it'], [59, 6, 'Short option'], [41, 13, 'Near post run'], [36, 14.5, 'Attack the middle'], [30.5, 14, 'Far post run'], [32, 3.6, 'Stand in front of the keeper'], [35, 22, 'Edge of the box'], [47, 20, 'Second balls'], ...rest],
    [gk, [39, 3, 'Near post'], [37, 7, 'Zone, near'], [33, 7, 'Zone, middle'], [28.5, 6.5, 'Zone, far'], [41.5, 9.7, 'Mark'], [35.5, 11, 'Mark'], [30, 10.5, 'Mark'], [36, 18.5, 'Edge of the box'], [55, 9, 'Stop the short one'], [36, 46, 'Stay high']],
    [{ ball: { h: 'ax3' }, bend: { ball: [2, 6] }, pos: { ax2: [42, 6], ax3: [35.3, 8.6], ax4: [27, 9] }, note: 'Three runs, one to each zone.' }, { ball: { x: 32, y: -1.2 }, note: 'Attack the ball.' }]];
  if (type === 'penalty') return [
    [[33, 14.5, 'Takes it'], [21, 19, 'Follow in'], [27, 20.5, 'Follow in'], [41, 20.5, 'Follow in'], [47, 19, 'Follow in'], ...rest],
    [gk, [18, 18, 'Clear it'], [24, 18, 'Clear it'], [31, 22, 'Edge of the box'], [37, 22, 'Edge of the box'], [44, 18, 'Clear it'], [50, 18, 'Clear it']],
    [{ ball: { x: 31.4, y: -1.2 }, pos: { ax1: [25, 10], ax2: [30, 12], ax3: [38, 12], ax4: [43, 10] }, note: 'Pick a corner. Everyone follows in.' }]];
  if (type === 'throw' && b[1] > 28) {
    const y = b[1], near = [[W - 1, y + 1.5, 'Takes it'], [61, y - 9, 'Down the line'], [57, y - 1, 'Come short'], [60, y + 9, 'Safe pass back'], [47, y - 5, 'Turn inside'], [43, y - 17, 'Stretch the back line'], [44, y + 11, 'Cover']];
    return [near, [[60, y - 12.5, 'Track the line'], [55.5, y - 4.5, 'Mark tight'], [59, y + 4.5, 'Block the pass back'], [46, y - 9, 'Mark tight'], [42, y - 21, 'Cover'], [50, y + 2, 'Second balls']],
      [{ ball: { h: 'ax2' }, pos: { ax1: [63, y - 14], ax2: [60, y + 1] }, note: 'One goes, one comes.' }, { ball: { h: 'ax4' }, pos: { ax4: [48, y - 1] }, note: 'Set it inside and switch.' }]];
  }
  // Free kicks and long throws near their goal
  const g = dist(b, [34, 0]), u = [(34 - b[0]) / g, -b[1] / g], direct = type === 'free' && Math.abs(b[0] - 34) < 16 && g < 32;
  const bricks = type === 'throw' ? 0 : direct ? 4 : 2, wall = Array.from({ length: bricks }, (_, i) => { const k = (i - (bricks - 1) / 2) * 3.3; return [b[0] + u[0] * 9.5 - u[1] * k, b[1] + u[1] * 9.5 + u[0] * k, 'Wall']; });
  if (direct) {
    const y = Math.max(7, b[1] - 9), wx = b[0] + u[0] * 9.5, xs = [12, 17, 22, 27, 32, 37, 42, 47, 52, 57].filter(x => Math.abs(x - wx) > 10).sort((a, c) => Math.abs(a - 34) - Math.abs(c - 34)).slice(0, 4).sort((a, c) => a - c);
    return [[[b[0] - 1.6, b[1] + 2.4, 'Takes it'], [b[0] + 2.4, b[1] + 2.2, 'Run over it'], ...xs.map(x => [x, y, 'Rebounds']), [b[0] - 9, b[1] + 6, 'Edge of the box'], ...rest],
      [gk, ...wall, ...xs.map(x => [x + (x < 34 ? 2.8 : -2.8), y - 2.4, 'Mark']), [b[0] - 7, b[1] - 6.5, 'Edge of the box']],
      [{ ball: { x: 34 + (b[0] > 34 ? -2.6 : 2.6), y: -1.2 }, bend: { ball: [b[0] > 34 ? 4 : -4, 0] }, pos: Object.fromEntries(xs.map((x, i) => [`ax${i + 2}`, [x + (34 - x) * 0.3, Math.max(4, y - 6)]])), note: 'Up and over the wall. Follow in for the rebound.' }]];
  }
  const xs = [25, 29.5, 34, 38.5, 43];
  return [[[Math.min(W - 1, b[0] + 1.2), b[1] + 2, 'Takes it'], [b[0] - 6, b[1] + 6, 'Short option'], ...xs.map((x, i) => [x, 18.5, ['Far post run', 'Far post run', 'Attack the middle', 'Near post run', 'Near post run'][i]]), [33, 26, 'Edge of the box'], ...rest],
    [gk, ...wall, ...xs.map(x => [x + 1.2, 14.8, 'Hold the line, then mark']), [36, 22, 'Edge of the box']],
    [{ ball: { h: 'ax3' }, bend: { ball: [0, -5] }, pos: { ax2: [26, 9], ax3: [30, 7.5], ax4: [34, 10], ax5: [38, 7], ax6: [41, 10], ...Object.fromEntries(xs.map((x, i) => [`dx${i + 1 + bricks}`, [x + 2.5, 11]])) }, note: 'Everyone goes as the ball is struck.' }, { ball: { x: 36, y: -1.2 }, note: 'Finish back across goal.' }]];
}
/** Restarts from deep use both full teams in formation. */
function fromShapes(type, spot, shape, us) {
  const other = '4-3-3', p = T.newPlay({ view: 'full', at: spot, att: { shape: us === 'att' ? shape : other, auto: false }, def: { shape: us === 'def' ? shape : other, auto: true }, frames: [{ ball: { x: spot[0], y: spot[1] } }] });
  const st = T.resolve(p)[0], f = p.frames[0], att = T.tokens(p).filter(t => t.side === 'att');
  const taker = type === 'goalkick' ? 'a0' : att.filter(t => t.pos !== 'GK').sort((a, b) => dist(st.pos[a.id], spot) - dist(st.pos[b.id], spot))[0].id;
  for (const [id, [x, y]] of Object.entries(st.pos)) {
    let q = [x, y];
    if (id[0] === 'a' && type === 'kickoff') q = [x, Math.max(y, 54.5)];
    if (id[0] === 'd') {
      if (type === 'kickoff') q = [x, Math.min(y, 51)];
      if (type === 'goalkick' && y > 86 && x > 13 && x < 55) q = [x, 86];
      const d = dist(q, spot) || 0.1; if (d < 9.4) q = [spot[0] + (q[0] - spot[0]) / d * 9.4, spot[1] - Math.abs(q[1] - spot[1]) / d * 9.4 - 0.1];
      if (dist(q, spot) < 9.3) q = [q[0], spot[1] - 9.6];
      if (type === 'kickoff') q[1] = Math.min(q[1], 51);
    }
    f.pos[id] = q;
  }
  f.pos[taker] = [Math.max(1, spot[0] - 1.2), Math.min(H - 1, spot[1] + 2.4)];
  const mates = att.filter(t => t.id !== taker && t.pos !== 'GK').sort((a, b) => dist(f.pos[a.id], spot) - dist(f.pos[b.id], spot));
  for (const t of mates) { const q = f.pos[t.id], a = f.pos[taker], d = dist(q, a) || 0.1; if (d < 5) { q[0] = a[0] + (q[0] < a[0] - 1 ? -5 : 5); } }
  p.frames.push({ pos: {}, bend: {}, ball: { h: mates[0].id }, note: 'First pass. Change it to suit.' });
  return p;
}

/** The same play on the other side of the field. */
export function mirror(p) {
  const X = x => W - x, twin = {};
  for (const side of ['att', 'def']) { const sh = SHAPES[p[side].shape] || []; sh.forEach(([, x, y], i) => { const j = sh.map(([, a, b], k) => [k, Math.hypot(a - (100 - x), b - y)]).sort((m, n) => m[1] - n[1])[0][0]; twin[side[0] + i] = side[0] + j; }); }
  const id = k => twin[k] || k, turn = (o, fn) => Object.fromEntries(Object.entries(o).map(([k, v]) => [id(k), fn(v)]));
  p.extra.forEach(e => { e.x = X(e.x); }); p.gear.forEach(g => { g.x = X(g.x) - (g.kind === 'zone' ? g.w : 0); });
  p.off = p.off.map(id); if (p.at) p.at = [X(p.at[0]), p.at[1]];
  for (const f of p.frames) { f.pos = turn(f.pos, v => [X(v[0]), v[1]]); f.bend = turn(f.bend, v => [-v[0], v[1]]); if (f.ball) f.ball = f.ball.h ? { h: id(f.ball.h) } : { ...f.ball, x: X(f.ball.x) }; }
  const swap = t => t.replace(/\b(left|right)\b/gi, w => { const o = w.toLowerCase() === 'left' ? 'right' : 'left'; return w[0] === w[0].toUpperCase() ? o[0].toUpperCase() + o.slice(1) : o; });
  if (p.name) p.name = swap(p.name);
  if (p.tags) p.tags = p.tags.map(t => (WHERE.includes(t) ? swap(t) : t));
  for (const f of p.frames) f.note = swap(f.note || '');
  for (const e of p.extra) if (e.job) e.job = swap(e.job);
  return p;
}

// Free play
export function layFree(p) { Object.assign(p, P.layout(p.rules)); p.frames = [{ pos: {}, bend: {}, note: '', ball: { h: p.extra[0].id } }]; return p; }
export const makeFree = key => layFree(Object.assign(T.newPlay({ name: P.FREE[key].name, view: 'fit', def: { auto: false } }), { kind: 'free', rules: P.rulesFor(P.FREE[key].rules), tags: key === 'ssg' ? ['Warm-up'] : ['Possession', ...(key === 'r42' ? ['Warm-up'] : ['Transition'])], points: '' }));
/** A drawn copy of a free-play drill, to show one pattern step by step. */
export function drawFree(p) { const c = structuredClone(p); delete c.rules; delete c.id; c.kind = 'drill'; c.view = 'half'; c.name += ' (steps)'; return c; }

// What each starting point in tactics.js is
const START = { match: ['play', []], empty: ['drill', []], press: ['play', ['Defensive third', 'Build-out', 'Pressing']], overlap: ['play', ['Right wing', 'Attacking third', 'Crossing', 'Finishing']], rondo: ['drill', ['Possession', 'Warm-up']], corner: ['set', ['Right wing', 'Attacking third', 'Finishing']] };
export const startsFor = kind => Object.keys(START).filter(k => (kind === 'play' ? START[k][0] === 'play' : k === 'empty' || k === 'rondo'));
export function makeStart(key, shape) { const p = T.STARTS[key].make(shape); const [kind, tags] = START[key]; return Object.assign(p, { kind, tags: tags.slice() }, kind === 'set' ? { set: 'corner' } : {}); }
export const samples = () => [
  ...['press', 'overlap', 'corner', 'rondo'].map(k => ({ id: 'b-' + k, ...makeStart(k) })),
  { id: 'b-trans', ...makeFree('trans') }, { id: 'b-443', ...makeFree('r443') },
  { id: 'b-fk', ...makeSet('free', [9, 24]) }, { id: 'b-throw', ...makeSet('throw', [68, 45]) }, { id: 'b-dcorner', ...makeSet('corner', [0, 0], 'def') },
];
/** Bring a save from before set pieces, drills and tags up to date, once. */
export function migrate(s) {
  if (!Array.isArray(s.tags)) s.tags = [];
  const fresh = samples();
  for (const b of s.boards) { const like = fresh.find(x => x.id === b.id); b.kind ??= like?.kind || 'play'; b.tags ??= like?.tags || []; if (b.kind === 'set') b.set ??= like?.set || 'corner'; }
  if (s.lib !== 2) { for (const x of fresh.slice(4)) if (!s.boards.some(b => b.id === x.id)) s.boards.push(x); s.lib = 2; }
  return s;
}
