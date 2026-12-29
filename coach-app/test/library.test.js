import test from 'node:test';
import assert from 'node:assert/strict';
import * as B from '../js/library.js';
import * as P from '../js/freeplay.js';
import * as T from '../js/tactics.js';
import { SHAPES } from '../js/logic.js';

const far = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const run = (over, secs = 120, seed = 7, see) => { const g = P.start(P.rulesFor(over), seed); for (let t = 0; t < secs; t += 0.04) { P.tick(g, 0.04); see?.(g); } return g; };

test('a spot is named from our point of view', () => {
  assert.deepEqual(B.place([5, 20]), ['Left wing', 'Attacking third']);
  assert.deepEqual(B.place([34, 50]), ['Middle', 'Midfield']);
  assert.deepEqual(B.place([5, 20], 'def'), ['Right wing', 'Defensive third']);
  assert.ok(B.place([34, 10]).includes('Penalty box'));
});

test('every set piece is legal from anywhere on the field, for and against', () => {
  for (const type of Object.keys(B.SETS)) for (const us of ['att', 'def']) for (const shape of ['4-1-3-2', '4-3-3']) for (let x = 0; x <= 68; x += 8.5) for (let y = 0; y <= 105; y += 7) {
    const p = B.makeSet(type, [x, y], us, shape), at = `${type} ${us} ${x},${y}`, ts = T.tokens(p), st = T.resolve(p), spot = B.snap(type, [x, y]);
    assert.ok(far(st[0].ball, spot) < 0.01, `${at}: ball on the spot`);
    for (const s of st) for (const q of Object.values(s.pos)) assert.ok(q.every(Number.isFinite) && q[0] >= 0 && q[0] <= 68 && q[1] >= 0 && q[1] <= 105, at);
    assert.ok(ts.some(t => t.side === 'att' && far(st[0].pos[t.id], spot) < 4), `${at}: someone takes it`);
    for (const t of ts) if (t.side === 'def' && !t.gk && t.pos !== 'GK') assert.ok(far(st[0].pos[t.id], spot) >= (type === 'throw' ? 2 : 9.14), `${at}: ${t.id} is ${far(st[0].pos[t.id], spot)} away`);
    if (type === 'kickoff') for (const t of ts) assert.ok(t.side === 'att' ? st[0].pos[t.id][1] >= 52.5 : st[0].pos[t.id][1] <= 52.5, at);
    assert.ok(st.length > 1); assert.deepEqual(p.tags.slice(0, 2), B.place(spot, us).slice(0, 2));
  }
});

test('names carry the location', () => {
  assert.equal(B.makeSet('corner', [0, 0]).name, 'Left corner');
  assert.equal(B.makeSet('corner', [0, 0], 'def').name, 'Defend: right corner');
  assert.equal(B.makeSet('free', [60, 50]).name, 'Right free kick, midfield');
});

test('mirroring twice gives the same play back', () => {
  const plays = [...B.samples(), ...Object.keys(SHAPES).map(shape => ({ ...B.makeStart('overlap'), att: { ...T.newPlay().att, shape } }))];
  for (const p of plays) {
    const a = T.resolve(p), m = B.mirror(structuredClone(p)), b = T.resolve(B.mirror(structuredClone(m)));
    a.forEach((s, i) => { for (const id in s.pos) assert.ok(far(s.pos[id], b[i].pos[id]) < 0.01, `${p.name} ${id} step ${i}`); });
  }
  const c = B.mirror(B.makeSet('corner', [68, 0])); assert.equal(c.name, 'Left corner'); assert.ok(c.tags.includes('Left wing') && !c.tags.includes('Right wing'));
});

test('custom tags: added once, matched without case, and removed everywhere', () => {
  const s = { tags: [], boards: [{ tags: [] }] };
  assert.equal(B.addTag(s, '  Wexcombe   week '), 'Wexcombe week'); assert.equal(B.addTag(s, 'wexcombe WEEK'), 'Wexcombe week');
  assert.equal(B.addTag(s, 'left wing'), 'Left wing'); assert.equal(B.addTag(s, '  '), ''); assert.deepEqual(s.tags, ['Wexcombe week']);
  s.boards[0].tags = ['Left wing', 'Wexcombe week']; assert.equal(B.matching(s.boards, ['Left wing', 'Pressing']).length, 0); assert.equal(B.matching(s.boards, ['Left wing']).length, 1);
  B.keepTags(s, ['Rainy day', '']); assert.deepEqual(s.tags, ['Rainy day']); assert.deepEqual(s.boards[0].tags, ['Left wing']);
});

test('an older save gains kinds, tags and the new examples once', () => {
  const s = { boards: [{ id: 'b-corner', name: 'Mine now' }, { id: 'zz', name: 'My own' }] };
  B.migrate(s); assert.equal(s.boards[0].name, 'Mine now'); assert.equal(s.boards[0].kind, 'set'); assert.equal(s.boards[1].kind, 'play'); assert.ok(s.boards.some(b => b.id === 'b-trans'));
  s.boards = s.boards.filter(b => b.id !== 'b-trans'); B.migrate(s); assert.ok(!s.boards.some(b => b.id === 'b-trans'), 'a deleted example stays deleted');
});

test('4 offense and 2 defense per side is what gets laid out', () => {
  const r = P.rulesFor({}), { extra } = P.layout(r), n = (z, side, team) => extra.filter(e => e.z === z && e.side === side && e.team === team).length;
  assert.deepEqual([n(0, 'att', 'us'), n(0, 'def', 'them'), n(1, 'att', 'them'), n(1, 'def', 'us')], [4, 2, 4, 2]); assert.equal(P.headcount(r), 12); assert.equal(extra.length, 12);
  assert.match(P.ruleText(r).join(' '), /On each side: 4 on offense, 2 on defense/);
  assert.equal(P.headcount(P.rulesFor({ win: 'chase' })), P.layout(P.rulesFor({ win: 'chase' })).extra.length);
});

test('rules stay consistent when one changes', () => {
  assert.equal(P.setRule(P.RULES, 'sides', 1).win, 'swap'); assert.equal(P.setRule(P.setRule(P.RULES, 'sides', 1), 'sides', 2).win, 'switch');
  assert.equal(P.setRule({ ...P.RULES, win: 'chase' }, 'def', 9).def, 3); assert.equal(P.setRule(P.RULES, 'off', 99).off, 11); assert.equal(P.setRule(P.RULES, 'score', 'goals').score, 'passes');
});

test('every drill keeps running, keeps its players, and stays on the field', () => {
  const all = [...Object.values(P.FREE).map(f => f.rules)];
  for (const win of Object.keys(P.WIN)) for (const [off, def, neu] of [[1, 1, 0], [2, 1, 0], [4, 2, 0], [5, 2, 1], [11, 10, 4], [3, 6, 2]]) for (const spots of ['outside', 'inside']) all.push({ sides: P.WIN[win].sides, win, off, def, neu, spots, w: 30, h: 50 });
  for (const over of all) {
    const r = P.rulesFor(over), want = P.headcount(r), g = run(over, 60, 3, g => { for (const m of g.men) assert.ok(m.p.every(Number.isFinite) && m.p[0] > -1 && m.p[0] < 69 && m.p[1] > -2 && m.p[1] < 58, JSON.stringify(over)); assert.ok(g.ball.h || g.ball.fly); });
    assert.equal(g.men.length, want); assert.ok(g.wins + g.passes > 5 || r.off === 1, `${JSON.stringify(over)} ${g.passes} ${g.wins}`);
    const live = g.men.filter(m => m.z === g.z); const now = ['att', 'def'].map(k => live.filter(m => m.side === k).length), told = [r.off, r.def];
    if (r.win === 'keep') { now.sort(); told.sort(); } // the teams trade roles
    assert.deepEqual(now, told);
  }
});

test('winning it moves play to the other grid, and more defenders mean fewer passes', () => {
  const seen = new Set(); run({}, 90, 5, g => seen.add(g.z)); assert.equal(seen.size, 2);
  const per = def => { let p = 0, w = 0; for (let s = 1; s < 9; s++) { const g = run({ sides: 1, win: 'restart', off: 5, def }, 120, s); p += g.passes; w += g.wins; } return p / w; };
  for (const [o, d] of [[4, 2], [3, 1], [5, 2]]) { let p = 0, w = 0; for (let s = 1; s < 9; s++) { const g = run({ sides: 1, win: 'swap', off: o, def: d, w: 12, h: 12 }, 120, s); p += g.passes; w += g.wins; } console.log(`${o}v${d} in 12 yd`, (p / w).toFixed(1)); assert.ok(p / w > 2 && p / w < 20); }
  const [one, two, four] = [per(1), per(2), per(4)]; console.log('passes per turnover, 5 v 1/2/4:', one.toFixed(1), two.toFixed(1), four.toFixed(1));
  assert.ok(one > two && two > four && two > 2 && two < 30);
  const g = run({ sides: 1, win: 'keep', off: 4, def: 4, spots: 'inside', score: 'goals', w: 30, h: 40 }, 240, 2); assert.ok(g.points.us + g.points.them > 0, 'goals get scored');
});

test('sections of the stylesheet do not restyle each other by reusing a class name', async () => {
  const { readFile } = await import('node:fs/promises'), css = await readFile(new URL('../css/app.css', import.meta.url), 'utf8');
  const parts = css.split(/\/\* (?:Plays|Practice library) \*\//), firsts = parts.map(p => new Set([...p.replace(/@media[^{]*\{/g, '').matchAll(/(?:^|[},])\s*\.([a-z][\w-]*)(?=[\s{,.>:])/g)].map(m => m[1])));
  const known = ['field', 'blocks', 'controls']; // shared on purpose
  for (let i = 1; i < parts.length; i++) for (const c of firsts[i]) for (let j = 0; j < i; j++) assert.ok(!firsts[j].has(c) || known.includes(c), `.${c} is styled in two sections`);
});

test('a drill fills a session block with its own minutes and points', () => {
  const free = { id: 'x', ...B.makeFree('trans') }; assert.deepEqual(B.blockFrom(free), { name: 'Transitional rondo', min: 15, note: '', play: 'x' });
  const d = { id: 'y', ...B.newDrill({ name: 'Relay', min: 12, points: 'Sprint back' }) }; assert.deepEqual(B.blockFrom(d), { name: 'Relay', min: 12, note: 'Sprint back', play: 'y' });
  assert.equal(B.usedIn({ plans: [{ blocks: [{ play: 'y' }, { play: 'y' }] }, { blocks: [] }] }, 'y'), 1); assert.equal(B.search([free, d], ' SPRINT ').length, 1); assert.equal(B.search([free, d], 'possession')[0], free);
});
