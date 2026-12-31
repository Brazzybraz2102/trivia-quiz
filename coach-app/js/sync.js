// Turns the app's one big state into separate records and back, so two coaches can work at once. No network here.
import { SHAPES } from './logic.js';

export const LISTS = ['players', 'events', 'plans', 'boards', 'gear', 'recruits', 'opps', 'staff', 'trips', 'feedback', 'posts'];
export const SINGLES = ['team', 'profile', 'lineup', 'tags', 'aidBudget', 'runSolid'];
const key = r => `${r.k}/${r.id}`;

export const emptyLineup = (shape = '4-1-3-2') => ({ shape, primary: shape, slots: { [shape]: SHAPES[shape].map(() => ['', '']) } });
export const blank = () => ({ v: 1, lib: 2, level: 'college', team: '', profile: { name: '', title: '', conference: '', field: '', style: '' }, lineup: emptyLineup(), tags: [], aidBudget: 0, runSolid: false, ...Object.fromEntries(LISTS.map(k => [k, []])) });

export const flatten = s => [...LISTS.flatMap(k => s[k].map(d => ({ k, id: d.id, d }))), ...SINGLES.map(id => ({ k: 'one', id, d: s[id] }))];

export function inflate(records, level = 'college') {
  const s = blank(); s.level = level;
  for (const { k, id, d } of records) {
    if (k !== 'one') s[k]?.push(structuredClone(d));
    else if (id === 'profile') Object.assign(s.profile, structuredClone(d));
    else if (id === 'lineup') { if (SHAPES[d.shape] && d.slots?.[d.shape] && d.slots[d.primary]) s.lineup = structuredClone(d); }
    else if (SINGLES.includes(id)) s[id] = structuredClone(d);
  }
  return s;
}
/** What the server last told us: key -> version and content. */
export const baseOf = (records, s) => {
  const base = new Map(records.map(r => [key(r), { v: r.v, j: JSON.stringify(r.d) }]));
  // Settings the server hasn't got yet start out equal to the blank ones, so opening a team saves nothing.
  if (s) for (const r of flatten(s)) if (r.k === 'one') base.set(key(r), { v: base.get(key(r))?.v || 0, j: JSON.stringify(r.d) });
  return base;
};
/** The changes needed to bring the server up to date with s. */
export function diff(base, s) {
  const ops = [], here = new Set();
  for (const r of flatten(s)) {
    const was = base.get(key(r)); here.add(key(r));
    if (!was || was.j !== JSON.stringify(r.d)) ops.push({ k: r.k, id: r.id, v: was?.v || 0, d: r.d });
  }
  for (const [at, was] of base) if (!here.has(at)) { const i = at.indexOf('/'); ops.push({ k: at.slice(0, i), id: at.slice(i + 1), v: was.v, d: null }); }
  return ops;
}
/** Newer records from the server, with our own unsaved changes kept wherever nobody else touched the same record. */
export function merge(records, pending, refused = []) {
  const no = new Set(refused.map(key)), all = new Map(records.map(r => [key(r), r])), lost = [];
  for (const op of pending) {
    const now = all.get(key(op));
    if (no.has(key(op)) || (now?.v || 0) !== op.v) { if (!no.has(key(op))) lost.push(op); continue; }
    if (op.d === null) all.delete(key(op)); else all.set(key(op), { k: op.k, id: op.id, v: op.v, d: op.d });
  }
  return { records: [...all.values()], lost };
}
