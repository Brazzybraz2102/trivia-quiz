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
