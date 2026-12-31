import test from 'node:test';
import assert from 'node:assert/strict';
import { seed } from '../js/seed.js';
import { flatten, inflate, baseOf, diff, merge, blank } from '../js/sync.js';
import { preview, nextSeason, exampleSet, demoState } from '../js/importer.js';
import { TODAY } from '../js/logic.js';

const recs = s => flatten(s).filter(r => r.d != null).map(r => ({ ...r, v: 1, d: structuredClone(r.d) }));
const full = () => ({ ...blank(), ...seed() });
const TEAM = { kit: '#1a2a4a', bib: '#ffd400', bg: '#ffffff', ink: '#111f33', soft: '#55637b', line: '#d5dce7', panel: '#f1f4f9', act: '#123456', 'act-ink': '#ffffff' };
const FILE = { format: 'touchline-season', version: 1, team: { name: 'Hawks', conference: 'Hill' }, staff: [{ name: 'Jo Vale', title: 'Head coach' }],
  players: Array.from({ length: 11 }, (_, i) => ({ id: `n${i}`, number: i + 1, name: `Player ${i}`, position: i ? 'MID' : 'GK', class_2026: 'So', stats_2026: { games: 3, goals: i } })),
  matches: [{ id: 'm1', date: '2026-09-01', start: '13:00', opponent: 'Hill', site: 'home', result_text: 'W 2\u20131' }, { id: 'm2', date: '2026-09-04', opponent: 'Dale', site: 'away', result_text: 'T 0\u20130' }],
  opponents: [{ name: 'Hill', seen_2026: 'W 2\u20131' }], lineup: { formation: '4-1-3-2', status: 'guess', spots: Array.from({ length: 11 }, (_, i) => ({ starter_id: `n${i}`, backup_id: '' })) },
  theme: { light: { ...TEAM, bad: 'url(x)' }, dark: TEAM } };

test('records turn back into the same state, and an untouched team has nothing to save', () => {
  const s = full(), r = recs(s), back = inflate(r, s.level);
  assert.deepEqual(back, { ...s, level: back.level });
  assert.deepEqual(diff(baseOf(r, back), back), []);
  const empty = inflate([], 'college'); assert.deepEqual(diff(baseOf([], empty), empty), []);
});
test('only what changed is sent, with the version it was based on', () => {
  const s = full(), base = baseOf(recs(s), s); s.players[0].note = 'x'; s.events.pop(); s.posts.push({ id: 'n1', to: 'players' });
  assert.deepEqual(diff(base, s).map(o => [o.k, o.v, !!o.d]), [['players', 1, true], ['posts', 0, true], ['events', 1, false]]);
});
test('newer records from someone else come in without losing our own unsaved work', () => {
  const s = full(), r = recs(s), base = baseOf(r, s); s.players[0].note = 'mine'; s.players[1].note = 'mine too';
  const theirs = r.map(x => (x.id === s.players[1].id ? { ...x, v: 2, d: { ...x.d, note: 'theirs' } } : x)), m = merge(theirs, diff(base, s)), got = inflate(m.records);
  assert.equal(got.players[0].note, 'mine'); assert.equal(got.players[1].note, 'theirs'); assert.equal(m.lost.length, 1);
});
test('bringing in a season twice changes nothing the second time', () => {
  const s = blank(), p = preview(FILE, s); p.apply(s);
  assert.equal(s.players.length, 11); assert.equal(s.events[1].title, 'at Dale'); assert.equal(s.lineup.slots['4-1-3-2'][3][0], 'n3'); assert.equal(s.lineup.guess, true); assert.equal(s.team, 'Hawks');
  assert.deepEqual(s.profile.theme.light, TEAM); assert.ok(p.lines.some(l => l.includes('1\u20130\u20131')));
  assert.equal(preview(FILE, s).total, 0);
});
test('a file with colors updates a team that was brought in without them, and nothing else', () => {
  const s = blank(); preview({ ...FILE, theme: undefined }, s).apply(s); s.players[2].note = 'Keep'; const before = structuredClone(s), p = preview(FILE, s);
  assert.equal(p.total, 1); assert.ok(p.lines.includes('The team\u2019s colors')); p.apply(s); assert.deepEqual(s.profile.theme.dark, TEAM);
  delete s.profile.theme; assert.deepEqual(s, before); preview(FILE, s).apply(s); assert.equal(preview(FILE, s).total, 0);
});
test('an incomplete set of team colors is left out', () => {
  const s = blank(); preview({ ...FILE, theme: { light: { act: '#123456' }, dark: TEAM } }, s).apply(s); assert.equal(s.profile.theme, undefined);
});
test('bringing in a season keeps what the coach wrote', () => {
  const s = blank(); preview(FILE, s).apply(s);
  Object.assign(s.players[2], { note: 'Reads it early', status: 'Limited', aid: 20 }); s.opps[0].plan = 'Press'; s.lineup.slots['4-1-3-2'][0][0] = 'n5';
  const f = structuredClone(FILE); f.players[2].stats_2026.goals = 9; const p = preview(f, s); p.apply(s);
  assert.equal(p.total, 1); assert.equal(s.players[2].note, 'Reads it early'); assert.equal(s.players[2].status, 'Limited'); assert.equal(s.players[2].g, 9); assert.equal(s.opps[0].plan, 'Press'); assert.equal(s.lineup.slots['4-1-3-2'][0][0], 'n5');
});
test('a player typed in by hand is matched by name, not added twice', () => {
  const s = blank(); s.players.push({ id: 'mine', name: 'player 4', num: '4', note: 'n' }); preview(FILE, s).apply(s);
  assert.equal(s.players.length, 11); assert.equal(s.lineup.slots['4-1-3-2'][4][0], 'mine');
});
test('files that are not a season say so', () => {
  for (const f of [null, {}, { format: 'touchline-examples' }, { ...FILE, players: [{ id: 'a b', name: 'X' }] }, { ...FILE, matches: [{ id: 'a', date: 'soon' }] }]) assert.throws(() => preview(f, blank()), Error);
});
test('a new season moves the class up and leaves last year behind', () => {
  const s = full(); s.lineup.shared = true; const gone = s.players[0].id, year = s.players[1].year, n = inflate(nextSeason(s, [gone]));
  assert.equal(n.players.length, s.players.length - 1); assert.notEqual(n.players[0].year, year); assert.equal(n.events.length + n.plans.length + n.trips.length, 0);
  assert.equal(n.boards.length, s.boards.length); assert.ok(!JSON.stringify(n.lineup).includes(`"${gone}"`)); assert.ok(!n.lineup.shared); assert.equal(s.players[0].id, gone);
});
test('the demo team sits in mid-season today, and examples link up', () => {
  assert.ok(demoState().events.some(e => e.date === TODAY));
  const x = exampleSet(), ids = new Set(x.boards.map(b => b.id)); assert.ok(x.plans[0].blocks.every(b => ids.has(b.play))); assert.ok(x.boards.every(b => b.example));
});
