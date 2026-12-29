// Plays: tokens on a field, a list of steps, and two teams that can move by rule.
// Coordinates are meters on a 68 by 105 field. The offense always attacks the goal at y = 0.
import { SHAPES } from './logic.js';

export const W = 68, H = 105;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
const inside = p => [clamp(p[0], 1, W - 1), clamp(p[1], 1, H - 1)];

// Each style is a starting point for the sliders (1 to 10). Moving a slider keeps the style's habits.
export const OFFENSE = {
  balanced: { name: 'Balanced', what: 'Mixes short and forward passes.', width: 5, fwd: 5, gain: 1, ideal: 16 },
  possession: { name: 'Possession', what: 'Teammates come close for short, safe passes.', width: 5, fwd: 3, gain: 0.55, ideal: 11, support: 0.5 },
  fast: { name: 'Fast build-up', what: 'Plays forward early and gets numbers up.', width: 5, fwd: 7, gain: 1.4, ideal: 20 },
  counter: { name: 'Counter attack', what: 'Forwards stay high and run in behind.', width: 6, fwd: 9, gain: 1.7, ideal: 26, high: 7 },
  long: { name: 'Long ball', what: 'Skips midfield and plays to the forwards.', width: 5, fwd: 8, gain: 2, ideal: 42, high: 4 },
  wing: { name: 'Wing play', what: 'Gets wide, then crosses.', width: 9, fwd: 6, gain: 0.9, ideal: 20, wide: 11 },
};
export const DEFENSE = {
  balanced: { name: 'Balanced', what: 'Mid-height line, one presses and one covers.', width: 5, line: 5, press: 5 },
  low: { name: 'Low block', what: 'Sits deep and narrow, protects the box.', width: 3, line: 2, press: 2 },
  mid: { name: 'Mid block', what: 'Holds a compact shape near halfway.', width: 4, line: 5, press: 3 },
  high: { name: 'High press', what: 'Pushes up and hunts the ball with three.', width: 6, line: 9, press: 9 },
  counterpress: { name: 'Press after losing it', what: 'Presses hard for two steps, then drops into shape.', width: 5, line: 7, press: 9 },
  man: { name: 'Man to man', what: 'Each defender follows an attacker.', width: 6, line: 5, press: 6, man: 1 },
  outside: { name: 'Force wide', what: 'Blocks the middle and shows the ball to the sideline.', width: 2, line: 5, press: 5, outside: 1 },
};

const rel = Object.fromEntries(Object.entries(SHAPES).map(([k, v]) => [k, v.map(([pos, x, y]) => ({ pos, gk: pos === 'GK', fx: (x - 50) / 38, d: (75 - y) / 63 }))]));

/** Everyone on the field: { id, side: 'att' | 'def' | 'neutral', pos, slot } */
export function tokens(play) {
  const out = [];
  for (const side of ['att', 'def']) (rel[play[side].shape] || []).forEach((r, i) => out.push({ id: side[0] + i, side, pos: r.pos, slot: i, r }));
  for (const e of play.extra) out.push({ id: e.id, side: e.side, pos: e.gk ? 'GK' : '', n: e.n, base: [e.x, e.y], gk: e.gk });
  return out.filter(t => !play.off.includes(t.id));
}

function attackShape(play, ts, ball, holder) {
  const c = play.att, st = OFFENSE[c.style];
  const back = clamp(ball[1] * 0.6 + 40, 42, 92), front = Math.max(7, back - (36 + c.fwd * 2.2)), half = 20 + c.width * 1.35, cx = W / 2 + (ball[0] - W / 2) * 0.15;
  const pos = {};
  for (const t of ts) {
    if (!t.r) { pos[t.id] = t.base; continue; }
    if (t.r.gk) { pos[t.id] = [W / 2, clamp(back + 18, 84, 101)]; continue; }
    let y = back + t.r.d * (front - back);
    if (st.high && t.r.d > 0.8) y -= st.high;
    if (st.wide && Math.abs(t.r.fx) > 0.7 && t.r.d > 0.3) y -= 6;
    pos[t.id] = inside([cx + t.r.fx * half, Math.max(6, y)]);
  }
  if (st.support) ts.filter(t => t.r && !t.r.gk && t.id !== holder).sort((a, b) => dist(pos[a.id], ball) - dist(pos[b.id], ball)).slice(0, 3)
    .forEach(t => { const d = dist(pos[t.id], ball); if (d > 9) pos[t.id] = mix(pos[t.id], ball, Math.min(st.support, 1 - 9 / d)); });
  return pos;
}

function defendShape(play, ts, ball, foes, step) {
  const c = play.def, st = DEFENSE[c.style], press = c.style === 'counterpress' && step > 2 ? 3 : c.press;
  const line = clamp(ball[1] - 14, 7, 14 + c.line * 4.2), front = Math.min(line + 30 - press * 0.6, Math.max(ball[1] + 6, line + 14));
  const half = 14 + c.width * 1.7, cx = W / 2 + (ball[0] - W / 2) * 0.4, pos = {};
  for (const t of ts) {
    if (t.r?.gk || t.gk) pos[t.id] = [W / 2 + (ball[0] - W / 2) * 0.12, clamp(line * 0.22, 1.5, 12)];
    else if (t.r) pos[t.id] = [cx + t.r.fx * half, line + t.r.d * (front - line)];
    else pos[t.id] = mix(t.base, ball, 0.3);
  }
  const field = ts.filter(t => !(t.r?.gk || t.gk)), free = new Set(field.map(t => t.id));
  // Pick up runners, most dangerous first.
  const pull = st.man ? 0.8 : 0.12 + press * 0.025, reach = st.man ? 60 : 16;
  for (const f of foes.slice().sort((a, b) => a[1] - b[1])) {
    const near = [...free].map(id => [id, dist(pos[id], f)]).sort((a, b) => a[1] - b[1])[0];
    if (!near || near[1] > reach) continue;
    free.delete(near[0]);
    const g = dist(f, [W / 2, 0]) || 1;
    pos[near[0]] = mix(pos[near[0]], mix(f, [W / 2, 0], Math.min(1, 2 / g)), pull);
  }
  // Pressers arrive from the goal side; "force wide" also takes away the middle.
  let dx = W / 2 - ball[0], dy = -ball[1] - 1;
  if (!field.some(t => t.r)) { // a small-sided drill has no goal to protect: press from the middle of the group
    const mid = k => field.reduce((n, t) => n + t.base[k], 0) / (field.length || 1);
    dx = mid(0) - ball[0]; dy = mid(1) - ball[1];
  } else if (st.outside) { dx = Math.sign(dx || 1) * 40; dy = -25; }
  const g = Math.hypot(dx, dy) || 1, ux = dx / g, uy = dy / g, count = press >= 8 ? 3 : press >= 4 ? 2 : 1;
  field.map(t => [t.id, dist(pos[t.id], ball)]).sort((a, b) => a[1] - b[1]).slice(0, count).forEach(([id, d], i) => {
    if (d > 8 + press * 3) return;
    const a = [0, 0.9, -0.9][i], r = i ? 5.5 : Math.max(2.2, 7 - press * 0.55);
    pos[id] = [ball[0] + (ux * Math.cos(a) - uy * Math.sin(a)) * r, ball[1] + (ux * Math.sin(a) + uy * Math.cos(a)) * r];
  });
  // Nobody stands on a teammate.
  for (let k = 0; k < 4; k++) for (let i = 0; i < field.length; i++) for (let j = i + 1; j < field.length; j++) {
    const a = pos[field[i].id], b = pos[field[j].id], d = dist(a, b) || 0.01;
    if (d >= 4) continue;
    const m = (4 - d) / 2, nx = (b[0] - a[0]) / d || 1, ny = (b[1] - a[1]) / d;
    pos[field[i].id] = [a[0] - nx * m, a[1] - ny * m]; pos[field[j].id] = [b[0] + nx * m, b[1] + ny * m];
  }
  // Or on the attacker being marked, so both symbols stay readable.
  for (const t of field) for (const f of foes) { const p = pos[t.id], d = dist(p, f) || 0.01; if (d < 4) pos[t.id] = [f[0] + (p[0] - f[0]) / d * 4, f[1] + (d < 0.1 ? -4 : (p[1] - f[1]) / d * 4)]; }
  for (const id in pos) pos[id] = inside(pos[id]);
  return pos;
}

const atFeet = p => [p[0] + 1.7, p[1] - 1.7];
export const isShot = ball => !!ball && !ball.h && ball.y < 0;

/** Where everyone is at every step. Steps store only what the coach moved; the rest follows. */
export function resolve(play) {
  const ts = tokens(play), att = ts.filter(t => t.side === 'att'), def = ts.filter(t => t.side === 'def'), out = [];
  let prev = null;
  play.frames.forEach((f, i) => {
    const pos = {}, has = id => ts.some(t => t.id === id);
    const h = f.ball ? (has(f.ball.h) ? f.ball.h : null) : prev?.h ?? null;
    let ball = f.ball && !f.ball.h ? [f.ball.x, f.ball.y] : prev?.ball || play.at || [W / 2, 70];
    const shot = ball[1] < 0, ref = shot ? prev?.ref || [W / 2, 12] : h && prev?.pos[h] && f.ball ? prev.pos[h] : ball;
    const aShape = !prev || play.att.auto ? attackShape(play, att, ref, h) : null;
    for (const t of att) pos[t.id] = f.pos[t.id] || (t.r && play.att.auto && !shot ? aShape[t.id] : prev?.pos[t.id] || aShape?.[t.id] || t.base);
    for (const t of ts) if (t.side === 'neutral') pos[t.id] = f.pos[t.id] || prev?.pos[t.id] || t.base;
    if (h && pos[h]) ball = atFeet(pos[h]);
    const live = shot ? ref : ball, foes = att.filter(t => t.pos !== 'GK').map(t => pos[t.id]);
    const dShape = !prev && def.some(t => t.r) || play.def.auto ? defendShape(play, def, live, foes, i) : null;
    for (const t of def) pos[t.id] = f.pos[t.id] || (play.def.auto && !(shot && prev) ? dShape[t.id] : prev?.pos[t.id] || (t.r ? dShape[t.id] : t.base));
    // A defender can hold the ball too, after the defense has been placed.
    if (h && !att.some(t => t.id === h)) ball = atFeet(pos[h]);
    prev = { pos, ball, h, shot, ref: live };
    out.push(prev);
  });
  return out;
}

const curve = (a, b, bend) => (bend ? [(a[0] + b[0]) / 2 + bend[0], (a[1] + b[1]) / 2 + bend[1]] : mix(a, b, 0.5));
export const along = (a, m, b, t) => [(1 - t) ** 2 * a[0] + 2 * t * (1 - t) * m[0] + t * t * b[0], (1 - t) ** 2 * a[1] + 2 * t * (1 - t) * m[1] + t * t * b[1]];

/** The arrows that lead into step i, worked out from who moved and who had the ball. */
export function lines(play, states, i) {
  if (!i) return [];
  const a = states[i - 1], b = states[i], f = play.frames[i], out = [];
  for (const t of tokens(play)) {
    const from = a.pos[t.id], to = b.pos[t.id], placed = !!f.pos[t.id];
    if (!from || !to || (!placed && (t.side !== 'att' || !play.att.auto)) || dist(from, to) < (placed ? 1 : 5)) continue;
    out.push({ id: t.id, type: a.h === t.id && b.h === t.id ? 'dribble' : 'run', from, to, mid: curve(from, to, f.bend?.[t.id]), faint: !placed });
  }
  if (b.h !== a.h || (!b.h && dist(a.ball, b.ball) > 1)) out.push({ id: 'ball', type: b.shot ? 'shot' : 'pass', from: a.ball, to: b.ball, mid: curve(a.ball, b.ball, f.bend?.ball) });
  return out.filter(l => l.id !== 'ball' || dist(l.from, l.to) > 3 || l.type === 'shot');
}

/** Positions part of the way (0 to 1) from step i to the next one. */
export function between(play, states, i, t) {
  const a = states[i], b = states[i + 1], f = play.frames[i + 1], e = t < 0.5 ? 2 * t * t : 1 - (2 - 2 * t) ** 2 / 2, pos = {};
  for (const id in b.pos) { const p = a.pos[id] || b.pos[id]; pos[id] = along(p, curve(p, b.pos[id], f.bend?.[id]), b.pos[id], e); }
  const ball = a.h && a.h === b.h ? atFeet(pos[a.h]) : along(a.ball, curve(a.ball, b.ball, f.bend?.ball), b.ball, e);
  return { pos, ball };
}

// Edits. Each changes the play it is given.
const blank = () => ({ pos: {}, bend: {}, note: '' });
export function addStep(play, i) {
  const st = resolve(play)[i], f = blank();
  if (!st.h && !st.shot) { // a pass into space is collected by whoever ran to it
    const near = tokens(play).filter(t => t.side !== 'def').map(t => [t.id, dist(st.pos[t.id], st.ball)]).sort((a, b) => a[1] - b[1])[0];
    if (near?.[1] < 4) f.ball = { h: near[0] };
  }
  play.frames.splice(i + 1, 0, f);
  return i + 1;
}
export function removeStep(play, i) {
  if (play.frames.length < 2) return 0;
  const [f] = play.frames.splice(i, 1);
  if (i === 0) { const n = play.frames[0]; n.pos = { ...f.pos, ...n.pos }; n.ball ??= f.ball; n.bend = {}; }
  return Math.max(0, i - 1);
}
export function moveToken(play, i, id, p) {
  const f = play.frames[i], before = i ? resolve(play)[i - 1].pos[id] : null, at = inside(p);
  const side = tokens(play).find(t => t.id === id)?.side;
  if (before && dist(before, at) < 1 && !play[side]?.auto) { delete f.pos[id]; delete f.bend[id]; } else f.pos[id] = at;
}
export function moveBall(play, i, p) {
  const st = resolve(play)[i], f = play.frames[i];
  if (p[1] < 1.5 && Math.abs(p[0] - W / 2) < 6) { f.ball = { x: clamp(p[0], W / 2 - 3.2, W / 2 + 3.2), y: -1.2 }; return 'shot'; }
  const near = Object.entries(st.pos).map(([id, q]) => [id, Math.min(dist(q, p), dist(atFeet(q), p))]).sort((a, b) => a[1] - b[1])[0];
  f.ball = near && near[1] < 3.6 ? { h: near[0] } : { x: clamp(p[0], 0, W), y: clamp(p[1], 0, H) };
  if (i && f.ball.h && f.ball.h === resolve(play)[i - 1].h) delete f.ball;
  return f.ball?.h ? 'player' : 'space';
}
export function bendLine(play, i, id, p) {
  const l = lines(play, resolve(play), i).find(x => x.id === id);
  if (!l) return;
  const m = mix(l.from, l.to, 0.5), b = [2 * (p[0] - m[0]), 2 * (p[1] - m[1])];
  if (Math.hypot(...b) < 2) delete play.frames[i].bend[id]; else play.frames[i].bend[id] = b;
}
export function setStyle(play, side, style) {
  const s = (side === 'att' ? OFFENSE : DEFENSE)[style], c = play[side];
  c.style = style; c.width = s.width;
  if (side === 'att') c.fwd = s.fwd; else { c.line = s.line; c.press = s.press; }
}

/**
 * Play the attack out from step i, replacing later steps. Picks each pass by rule: how far forward it goes, how open
 * the receiver is, whether a defender is in the lane, and what the style prefers. A sketch to edit, not a prediction.
 */
export function simulate(play, i) {
  play.frames.length = i + 1;
  play.att.auto = true; play.def.auto = true;
  const st = OFFENSE[play.att.style], ts = tokens(play), us = ts.filter(t => t.side === 'att' && t.pos !== 'GK');
  if (!us.length) return i;
  const first = resolve(play)[i];
  if (!us.some(t => t.id === first.h) && !ts.some(t => t.id === first.h && t.side === 'att')) {
    delete play.frames[i].ball;
    play.frames[i].ball = { h: us.map(t => [t.id, dist(first.pos[t.id], first.shot ? [W / 2, 60] : first.ball)]).sort((a, b) => a[1] - b[1])[0][0] };
  }
  const had = [];
  for (let k = 0; k < 8; k++) {
    const now = resolve(play).at(-1), me = now.pos[now.h], foes = ts.filter(t => t.side === 'def' && t.pos !== 'GK').map(t => now.pos[t.id]);
    const f = blank(); play.frames.push(f); had.push(now.h);
    if ((me[1] < 21 && Math.abs(me[0] - W / 2) < 16) || k === 7) { f.ball = { x: W / 2 + (me[0] > W / 2 ? -2.6 : 2.6), y: -1.2 }; break; }
    const crossing = me[1] < 34 && Math.abs(me[0] - W / 2) > 17;
    const score = t => {
      const p = now.pos[t.id], d = dist(p, me), space = Math.min(20, ...foes.map(q => dist(q, p)));
      const lane = Math.min(9, ...foes.map(q => { const u = clamp(((q[0] - me[0]) * (p[0] - me[0]) + (q[1] - me[1]) * (p[1] - me[1])) / (d * d || 1), 0.1, 1); return dist(q, mix(me, p, u)); }));
      let v = (me[1] - p[1]) * st.gain * (1 + k * 0.12) - (d > st.ideal ? (d - st.ideal) * 1.5 : (st.ideal - d) * 0.7) - Math.max(0, 5 - space) * 3 - Math.max(0, 2.5 - lane) * 5 - (had.includes(t.id) ? 14 : 0);
      if (st.wide && me[1] > 34) v += Math.abs(p[0] - W / 2) / (W / 2) * st.wide * 1.6;
      if (crossing) v += 26 - Math.abs(p[0] - W / 2) - p[1] * 0.6;
      if (k >= 5) v += (60 - p[1]) * 1.5;
      return v;
    };
    const best = us.filter(t => t.id !== now.h).map(t => [t, score(t)]).sort((a, b) => b[1] - a[1])[0];
    const open = Math.min(30, ...foes.filter(q => q[1] < me[1] + 1).map(q => dist(q, me)));
    const carry = open > 7 && k < 5 && had.filter(x => x === now.h).length < 2 ? Math.min(9, open - 3) * st.gain - 6 : -1e9;
    if (!best || carry > best[1]) f.pos[now.h] = inside([me[0] + (W / 2 - me[0]) * 0.1, me[1] - Math.min(9, open - 2)]);
    else f.ball = { h: best[0].id };
  }
  return play.frames.length - 1;
}

export function newPlay(over = {}) {
  const p = { name: 'New play', view: 'full', us: 'att', off: [], extra: [], gear: [], at: [34, 70],
    att: { shape: '', auto: false, style: 'balanced', width: 5, fwd: 5 }, def: { shape: '', auto: true, style: 'balanced', width: 5, line: 5, press: 5 }, frames: [blank()] };
  return { ...p, ...over, att: { ...p.att, ...over.att }, def: { ...p.def, ...over.def }, frames: (over.frames || p.frames).map(f => ({ ...blank(), ...f })) };
}
const men = (side, list) => list.map(([x, y, gk], i) => ({ id: `${side[0]}x${i}`, side, n: i + 1, x, y, ...(gk ? { gk: true } : {}) }));

// Starting points. `shape` is the team's own formation.
export const STARTS = {
  match: { name: '11 v 11', what: 'Both teams, your formation against theirs.', make: shape => newPlay({ name: '11 v 11', att: { shape }, def: { shape: '4-3-3' }, frames: [{ ball: { h: 'a2' } }] }) },
  empty: { name: 'Empty field', what: 'Add players and equipment yourself.', make: () => newPlay({ name: 'New drill', view: 'half', frames: [{ ball: { x: 34, y: 30 } }] }) },
  press: { name: 'Play through the press', what: 'Build from the keeper against a high press.', make: () => { const p = newPlay({ name: 'Play through the press', att: { shape: '4-1-3-2' }, def: { shape: '4-3-3' }, at: [34, 96], frames: [
    { ball: { h: 'a0' }, pos: { a0: [34, 99], a1: [7, 80], a2: [20, 91], a3: [48, 91], a4: [61, 80], a5: [34, 80] } },
    { ball: { h: 'a2' }, pos: { a2: [15, 89] }, note: 'Keeper finds the left center back. Draw the press to one side.' },
    { ball: { h: 'a5' }, pos: { a5: [28, 76], a4: [62, 70] }, note: 'Holding midfielder shows between the lines.' },
    { ball: { h: 'a4' }, pos: { a8: [50, 48] }, note: 'Switch to the free fullback.' },
    { pos: { a4: [60, 54], a10: [47, 32] }, note: 'Drive into the space they left.' }] }); setStyle(p, 'def', 'high'); return p; } },
  overlap: { name: 'Overlap and cross', what: 'Fullback goes around, crosses to the far post.', make: () => { const p = newPlay({ name: 'Overlap and cross', view: 'half', att: { shape: '4-1-3-2' }, def: { shape: '4-4-2' }, at: [56, 38], frames: [
    { ball: { h: 'a8' }, pos: { a8: [55, 38], a4: [60, 54], a7: [36, 40], a9: [26, 24], a10: [40, 22], a5: [36, 54], a6: [14, 38] } },
    { pos: { a8: [49, 33], a4: [64, 32] }, bend: { a4: [5, 0] }, note: 'Winger carries inside. Fullback overlaps.' },
    { ball: { h: 'a4' }, pos: { a4: [63, 20] }, note: 'Slip her in behind.' },
    { pos: { a4: [61, 9], a9: [27, 9], a10: [39, 12] }, bend: { a9: [-5, 0] }, note: 'Near post, far post.' },
    { ball: { h: 'a9' }, bend: { ball: [0, -5] }, note: 'Cross to the far post.' },
    { ball: { x: 36.5, y: -1.2 }, note: 'Finish first time.' }] }); setStyle(p, 'def', 'mid'); return p; } },
  corner: { name: 'Attacking corner', what: 'Near-post flick to the back post.', make: () => newPlay({ name: 'Near-post corner', view: 'half', def: { auto: false }, at: [67, 1], extra: [
    ...men('att', [[66.5, 2], [38, 17], [33, 18], [28, 17], [42, 19], [34, 25], [50, 30]]), ...men('def', [[34, 2, true], [39, 4], [34.5, 6.5], [29.5, 5], [38, 13], [31, 13], [43, 14], [36, 20]])], frames: [
    { ball: { h: 'ax0' } }, { ball: { h: 'ax1' }, bend: { ball: [-3, 5] }, pos: { ax1: [43, 5], ax2: [32, 10], ax3: [25, 7], ax4: [37, 11], dx4: [41.5, 9], dx5: [28, 10] }, note: 'Attack the near post at pace.' },
    { ball: { h: 'ax3' }, note: 'Flick across goal.' }, { ball: { x: 32, y: -1.2 }, note: 'Finish at the back post.' }] }) },
  rondo: { name: '4 v 2 rondo', what: 'Keep the ball in a tight square.', make: () => newPlay({ name: '4 v 2 rondo', view: 'half', at: [34, 38], def: { press: 3 }, extra: [...men('att', [[34, 37], [43, 28], [34, 19], [25, 28]]), ...men('def', [[31, 29], [37, 27]])],
    gear: [{ id: 'g1', kind: 'zone', x: 26, y: 20, w: 16, h: 16 }, { id: 'g2', kind: 'cone', x: 26, y: 20 }, { id: 'g3', kind: 'cone', x: 42, y: 20 }, { id: 'g4', kind: 'cone', x: 26, y: 36 }, { id: 'g5', kind: 'cone', x: 42, y: 36 }],
    frames: [{ ball: { h: 'ax0' } }, { ball: { h: 'ax1' } }, { ball: { h: 'ax2' }, note: 'Open up to see both sides.' }, { ball: { h: 'ax0' }, note: 'Split the two defenders.' }, { ball: { h: 'ax3' } }] }) },
};
export const samplePlays = () => ['press', 'overlap', 'corner', 'rondo'].map(k => ({ id: 'b-' + k, ...STARTS[k].make() }));
