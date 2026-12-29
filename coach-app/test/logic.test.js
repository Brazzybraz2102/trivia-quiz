import test from 'node:test';
import assert from 'node:assert/strict';
import * as L from '../js/logic.js';
import { seed } from '../js/seed.js';
import { load, save, KEY } from '../js/store.js';

const mem = (init = {}) => ({ d: { ...init }, getItem(k) { return this.d[k] ?? null; }, setItem(k, v) { this.d[k] = v; } });

test('levels include everything below them', () => {
  assert.equal(L.has('local', 'roster'), true);
  assert.equal(L.has('local', 'gear'), false);
  assert.equal(L.has('club', 'gear'), true);
  assert.equal(L.has('club', 'recruiting'), false);
  assert.equal(L.has('college', 'recruiting'), true);
  assert.equal(L.has('college', 'aid'), false);
  for (const m of L.MODULES) assert.equal(L.has('d1', m.id), true);
});

test('gear due today is not overdue; returned gear never is', () => {
  const g = [{ holder: 'a', due: '2026-10-12' }, { holder: 'a', due: '2026-10-13' }, { holder: '', due: '2026-10-01' }, { holder: 'a', due: '' }];
  assert.equal(L.overdueGear(g, '2026-10-13').length, 1);
});

test('recruits due: today or earlier, soonest first, committed excluded', () => {
  const r = [{ id: 1, next: 'x', nextDate: '2026-10-13', stage: 'Applied' }, { id: 2, next: 'x', nextDate: '2026-10-10', stage: 'Watching' },
    { id: 3, next: 'x', nextDate: '2026-10-14', stage: 'Watching' }, { id: 4, next: 'x', nextDate: '2026-10-01', stage: 'Committed' }];
  assert.deepEqual(L.recruitsDue(r, '2026-10-13').map(x => x.id), [2, 1]);
});

test('attendance counts late as there and ignores excused', () => {
  const ev = [{ att: { a: 'Present' } }, { att: { a: 'Late' } }, { att: { a: 'Absent' } }, { att: { a: 'Excused' } }, {}];
  assert.equal(L.attendance('a', ev), 67);
  assert.equal(L.attendance('b', ev), null);
});

test('class needs compare departing seniors with committed recruits', () => {
  const n = L.classNeeds([{ pos: 'GK', year: 'Sr' }, { pos: 'DEF', year: 'Sr' }, { pos: 'DEF', year: 'So' }],
    [{ pos: 'DEF', stage: 'Committed', grad: 2027 }, { pos: 'GK', stage: 'Applied', grad: 2027 }, { pos: 'GK', stage: 'Committed', grad: 2028 }], 2027);
  assert.deepEqual(n.find(x => x.pos === 'GK'), { pos: 'GK', leaving: 1, coming: 0, open: 1 });
  assert.equal(n.find(x => x.pos === 'DEF').open, 0);
});

test('starting a player twice vacates the first position', () => {
  const s = seed(); const id = L.slots(s)[1][0];
  L.assign(s, 5, 0, id);
  assert.equal(L.slots(s)[5][0], id);
  assert.equal(L.slots(s).filter(x => x[0] === id).length, 1);
});

test('backup may cover two positions but not back herself up', () => {
  const s = seed(); const [a] = L.slots(s)[2];
  L.assign(s, 2, 1, a);
  assert.equal(L.slots(s)[2].filter(x => x === a).length, 1);
  L.assign(s, 3, 1, 'p9'); L.assign(s, 4, 1, 'p9');
  assert.equal(L.slots(s)[3][1], 'p9'); assert.equal(L.slots(s)[4][1], 'p9');
});

test('new formation carries the eleven over and the old one is kept', () => {
  const s = seed(); const before = L.slots(s).map(x => x[0]);
  L.setShape(s, '3-5-2');
  assert.deepEqual(L.slots(s).map(x => x[0]).sort(), [...before].sort());
  L.assign(s, 0, 0, ''); L.setShape(s, '4-3-3');
  assert.deepEqual(L.slots(s).map(x => x[0]), before);
});

test('removing a player leaves no reference behind', () => {
  const s = seed(); const id = L.slots(s)[0][0];
  s.gear[0].holder = id; s.trips[0].party.push(id);
  L.removePlayer(s, id);
  const { ...rest } = s;
  assert.equal(JSON.stringify(rest).includes(`"${id}"`), false);
});

test('season record splits home, away and conference', () => {
  const m = (title, result, conf) => ({ type: 'Match', title, result, conf });
  const r = L.season([m('vs A', 'W 3\u20131', true), m('at B', 'L 0\u20132'), m('at C', 'T 1\u20131', true), m('vs D', ''), { type: 'Practice', title: 'x', result: 'W 1\u20130' }]);
  assert.deepEqual(r.all, { w: 1, l: 1, t: 1, gf: 4, ga: 4 });
  assert.equal(L.wlt(r.away), '0\u20131\u20131'); assert.equal(L.wlt(r.conf), '1\u20130\u20131');
});

test('senior goals, and initials for teammates who share a last name', () => {
  const ps = [{ name: 'Ann Reyes', year: 'Sr', g: 3 }, { name: 'Bo Reyes', year: 'Fr', g: 2 }, { name: 'Cy Van Dam', year: 'Jr' }];
  assert.deepEqual(L.seniorGoals(ps), { leaving: 3, all: 5 });
  assert.equal(L.shortName(ps[0], ps), 'A. Reyes'); assert.equal(L.shortName(ps[2], ps), 'Van Dam');
});

test('aid adds up in full scholarships', () => {
  assert.deepEqual(L.aidTotals([{ aid: 50 }, { aid: 25 }, { aid: 0 }, {}]), { full: 0.75, onAid: 2 });
});

test('escaping and feedback text', () => {
  assert.equal(L.esc('<b a="1">&\''), '&lt;b a=&quot;1&quot;&gt;&amp;&#39;');
  assert.equal(String(L.html`<p>${'<i>'}${L.html`<b>x</b>`}${[L.html`1`, '<']}</p>`), '<p>&lt;i&gt;<b>x</b>1&lt;</p>');
  assert.match(L.feedbackText([{ screen: 'Lineup', kind: 'Change', must: true, text: 'Bigger' }]), /Lineup[\s\S]*Change \(must have\): Bigger/);
});

test('seed is consistent', () => {
  const s = seed(); const ids = new Set(s.players.map(p => p.id));
  assert.equal(new Set(s.players.map(p => p.num)).size, s.players.length);
  assert.equal(new Set(L.slots(s).map(x => x[0])).size, 11);
  for (const x of L.slots(s).flat()) assert.ok(ids.has(x));
  for (const g of s.gear) assert.ok(!g.holder || ids.has(g.holder));
  for (const t of s.trips) for (const p of t.party) assert.ok(ids.has(p));
  for (const e of s.events) for (const p of Object.keys(e.att || {})) assert.ok(ids.has(p));
});

test('storage: round trip, corrupt, foreign and blocked', () => {
  const m = mem(); const s = seed(); s.players[0].name = 'Changed'; assert.equal(save(s, m), true);
  assert.equal(load(m).players[0].name, 'Changed');
  for (const bad of ['{oops', 'null', '{"v":1}', '[]']) assert.equal(load(mem({ [KEY]: bad })).players.length, seed().players.length);
  const blocked = { getItem() { throw Error(); }, setItem() { throw Error(); } };
  assert.ok(load(blocked).players.length); assert.equal(save(s, blocked), false);
});

test('a program lays its own records over the sample', () => {
  const s = L.startState(seed(), { data: b => ({ team: 'Test FC', players: b.players.slice(0, 2) }) });
  assert.equal(s.team, 'Test FC'); assert.equal(s.players.length, 2); assert.ok(s.plans.length);
  assert.equal(L.startState(seed(), null).team, 'Larkfield Herons');
});

test('saves from the first version still open', () => {
  const old = seed(); delete old.profile; old.team = 'Kept';
  const s = load(mem({ [KEY]: JSON.stringify(old) }));
  assert.equal(s.team, 'Kept'); assert.equal(s.profile.title, 'Head coach');
});
