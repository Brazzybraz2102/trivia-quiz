import test from 'node:test';
import assert from 'node:assert/strict';
import * as T from '../js/tactics.js';
import { SHAPES } from '../js/logic.js';

const match = (over = {}) => T.newPlay({ att: { shape: '4-1-3-2' }, def: { shape: '4-3-3' }, frames: [{ ball: { h: 'a5' } }], ...over });
const far = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const defs = st => Object.entries(st.pos).filter(([k]) => /^d([1-9]|10)$/.test(k)).map(x => x[1]);
const avg = (l, i) => l.reduce((n, p) => n + p[i], 0) / l.length;

test('every formation, style and start stays on the field', () => {
  for (const shape of Object.keys(SHAPES)) for (const att of Object.keys(T.OFFENSE)) for (const def of Object.keys(T.DEFENSE)) {
    const p = match({ att: { shape, auto: true }, def: { shape } }); T.setStyle(p, 'att', att); T.setStyle(p, 'def', def);
    for (const y of [8, 50, 98]) { p.frames[0].ball = { x: 10, y }; const [st] = T.resolve(p); assert.equal(Object.keys(st.pos).length, 22);
      for (const [x, yy] of Object.values(st.pos)) assert.ok(x >= 0 && x <= 68 && yy >= 0 && yy <= 105, `${shape} ${att} ${def}`); }
  }
  for (const [k, s] of Object.entries(T.STARTS)) for (const st of T.resolve(s.make('4-1-3-2'))) for (const p of Object.values(st.pos)) assert.ok(p.every(Number.isFinite), k);
});

test('defensive styles look different', () => {
  const at = style => { const p = match(); T.setStyle(p, 'def', style); p.frames[0].ball = { x: 34, y: 62 }; const [st] = T.resolve(p); return { d: defs(st), ball: st.ball }; };
  const low = at('low'), high = at('high'), wide = at('outside');
  assert.ok(avg(low.d, 1) < avg(high.d, 1) - 10, 'low block sits deeper');
  const close = r => r.d.filter(q => far(q, r.ball) < 8).length;
  assert.ok(close(high) >= 3 && close(high) > close(low), 'high press sends more');
  const spread = r => Math.max(...r.d.map(q => q[0])) - Math.min(...r.d.map(q => q[0]));
  assert.ok(spread(wide) < spread(high), 'force wide is narrow');
});

test('pressing after losing the ball fades', () => {
  const p = match(); T.setStyle(p, 'def', 'counterpress'); for (let i = 0; i < 4; i++) T.addStep(p, i);
  const st = T.resolve(p), n = s => defs(s).filter(q => far(q, s.ball) < 7).length;
  assert.ok(n(st[0]) > n(st[4]));
});

test('offensive styles look different', () => {
  const at = style => { const p = match(); T.setStyle(p, 'att', style); const [st] = T.resolve(p); return Object.entries(st.pos).filter(([k]) => /^a([1-9]|10)$/.test(k)).map(x => x[1]); };
  const w = l => Math.max(...l.map(q => q[0])) - Math.min(...l.map(q => q[0]));
  assert.ok(w(at('wing')) > w(at('possession')));
  assert.ok(Math.min(...at('counter').map(q => q[1])) < Math.min(...at('possession').map(q => q[1])));
});

test('a move holds in later steps and leaves earlier ones alone', () => {
  const p = match(); T.addStep(p, 0); T.addStep(p, 1);
  const before = T.resolve(p)[0].pos.a9; T.moveToken(p, 1, 'a9', [20, 20]);
  const st = T.resolve(p); assert.deepEqual(st[0].pos.a9, before); assert.deepEqual(st[2].pos.a9, [20, 20]);
  T.moveToken(p, 1, 'a9', before); assert.equal('a9' in p.frames[1].pos, false);
});

test('arrows are worked out from what happened', () => {
  const p = match(); T.addStep(p, 0);
  const h = T.resolve(p)[1].pos.a5; T.moveToken(p, 1, 'a5', [h[0], h[1] - 8]); T.moveToken(p, 1, 'a9', [10, 10]);
  assert.deepEqual(T.lines(p, T.resolve(p), 1).map(l => l.type).sort(), ['dribble', 'run']);
  T.addStep(p, 1); const to = T.resolve(p)[2].pos.a9; assert.equal(T.moveBall(p, 2, to), 'player');
  assert.deepEqual(T.lines(p, T.resolve(p), 2).map(l => l.type), ['pass']);
  T.addStep(p, 2); assert.equal(T.moveBall(p, 3, [34, 0]), 'shot'); assert.deepEqual(T.lines(p, T.resolve(p), 3).map(l => l.type), ['shot']);
  assert.deepEqual(T.lines(p, T.resolve(p), 0), []);
});

test('a pass into space is collected by the runner on the next step', () => {
  const p = match({ def: { shape: '' } }); T.addStep(p, 0); T.moveToken(p, 1, 'a9', [12, 14]); T.moveBall(p, 1, [12, 18.4]);
  const f = p.frames[1]; f.ball = { x: 12, y: 16.5 }; T.addStep(p, 1); assert.equal(T.resolve(p)[2].h, 'a9');
});

test('defenders react to the ball, and a placed defender stays put for that step', () => {
  const p = match(); T.addStep(p, 0); T.moveBall(p, 1, [5, 40]); T.addStep(p, 1); T.moveBall(p, 2, [63, 40]);
  let st = T.resolve(p); assert.ok(avg(defs(st[2]), 0) > avg(defs(st[1]), 0) + 5);
  T.moveToken(p, 1, 'd9', [50, 50]); st = T.resolve(p); assert.deepEqual(st[1].pos.d9, [50, 50]); assert.notDeepEqual(st[2].pos.d9, [50, 50]);
  p.def.auto = false; st = T.resolve(p); assert.deepEqual(st[1].pos.d1, st[0].pos.d1);
});

test('steps can be inserted and removed, including the first', () => {
  const p = T.STARTS.overlap.make(); const n = p.frames.length, last = T.resolve(p).at(-1).pos.a4;
  assert.equal(T.addStep(p, 1), 2); assert.equal(p.frames.length, n + 1); T.removeStep(p, 2);
  T.removeStep(p, 0); assert.equal(p.frames.length, n - 1); assert.deepEqual(T.resolve(p).at(-1).pos.a4, last);
  const one = match(); T.removeStep(one, 0); assert.equal(one.frames.length, 1);
});

test('removing the player on the ball leaves a loose ball', () => {
  const p = match(); p.off.push('a5'); const [st] = T.resolve(p); assert.equal(st.h, null); assert.ok(st.ball.every(Number.isFinite));
});

test('animation starts and ends on the steps and follows a bend', () => {
  const p = match(); T.addStep(p, 0); T.moveToken(p, 1, 'a9', [10, 10]); const st = T.resolve(p);
  assert.deepEqual(T.between(p, st, 0, 0).pos.a9, st[0].pos.a9); assert.deepEqual(T.between(p, st, 0, 1).pos.a9, st[1].pos.a9);
  const straight = T.between(p, st, 0, 0.5).pos.a9; T.bendLine(p, 1, 'a9', [straight[0] + 6, straight[1]]);
  assert.ok(Math.abs(T.between(p, T.resolve(p), 0, 0.5).pos.a9[0] - straight[0] - 6) < 0.01);
});

test('a simulated attack always finishes with a shot, for every matchup', () => {
  const lengths = {};
  for (const shape of Object.keys(SHAPES)) for (const a of Object.keys(T.OFFENSE)) for (const d of Object.keys(T.DEFENSE)) {
    const p = match({ att: { shape }, frames: [{ ball: { h: 'a0' } }] }); T.setStyle(p, 'att', a); T.setStyle(p, 'def', d);
    const end = T.simulate(p, 0), st = T.resolve(p);
    assert.equal(end, p.frames.length - 1); assert.ok(p.frames.length <= 9); assert.ok(st.at(-1).shot, `${shape} ${a} ${d}`);
    (lengths[a] ??= []).push([p.frames.length, st.at(-2).pos[st.at(-2).h]]);
  }
  const mean = k => lengths[k].reduce((n, x) => n + x[0], 0) / lengths[k].length, reach = k => lengths[k].filter(x => x[1][1] < 25).length / lengths[k].length;
  console.log(Object.fromEntries(Object.keys(lengths).map(k => [k, [mean(k).toFixed(1), reach(k).toFixed(2)]])));
  assert.ok(mean('long') < mean('possession'));
  for (const k in lengths) assert.ok(reach(k) > 0.8, `${k} usually shoots from close`);
});
