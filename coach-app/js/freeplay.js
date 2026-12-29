// Free-play drills: no steps, just rules. The rules lay out the grids and then drive a live run of the drill.
// Sizes are in yards for the coach and meters on the field.
const YD = 0.9144, CX = 34, CY = 27, GAP = 7;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
const many = (n, one, more = one + 's') => `${n} ${n === 1 ? one : more}`;

export const RULES = { sides: 2, off: 4, def: 2, neu: 0, w: 15, h: 15, spots: 'outside', touch: 2, win: 'switch', score: 'passes', need: 6, bonus: 1, rounds: 4, mins: 3, rest: 1, custom: '' };
export const RANGE = { off: [1, 11], def: [1, 10], neu: [0, 4], w: [6, 60], h: [6, 50], need: [2, 20], bonus: [0, 5], rounds: [1, 12], mins: [1, 20], rest: [0, 5] };
/** What happens when the defense wins the ball. `sides` is how many grids it needs. */
export const WIN = {
  switch: { sides: 2, name: 'Play it to teammates in the other grid', text: 'Win it and play it to your teammates in the other grid. The defenders waiting there press.' },
  chase: { sides: 2, name: 'Play it across, and the other team chases', text: 'Win it and play it to your teammates in the other grid. The team that lost it sends its pressers across.' },
  swap: { sides: 1, name: 'Swap with whoever lost it', text: 'The defender who wins it swaps with whoever lost it.' },
  keep: { sides: 1, name: 'Keep it: the teams change roles', text: 'Win it and keep it. The teams change roles straight away.' },
  restart: { sides: 1, name: 'Coach plays a new ball', text: 'The coach plays a new ball to the offense.' },
};
export const SPOTS = { outside: 'Around the outside', inside: 'Anywhere in the grid' };

/** Change one rule and bring the others into line with it. */
export function setRule(rules, k, v) {
  const r = { ...RULES, ...rules, [k]: v };
  for (const [key, [a, b]] of Object.entries(RANGE)) r[key] = clamp(Math.round(+r[key]) || a, a, b);
  r.touch = +r.touch || 0; r.sides = +r.sides === 1 ? 1 : 2;
  if (!WIN[r.win] || WIN[r.win].sides !== r.sides) r.win = r.sides === 2 ? 'switch' : 'swap';
  if (r.sides === 2) r.w = Math.min(r.w, 30);
  if (r.win === 'chase') { r.off = Math.max(2, r.off); r.def = Math.min(r.def, r.off - 1); }
  if (r.score === 'goals' && r.win !== 'keep') r.score = 'passes';
  if (r.score === 'goals') r.spots = 'inside';
  return r;
}
export const headcount = r => r.sides * r.neu + (r.win === 'chase' ? 2 * r.off : r.sides * (r.off + r.def));
export const totalMinutes = r => r.rounds * r.mins + (r.rounds - 1) * r.rest;
export const shortRules = r => `${r.off} v ${r.def}${r.neu ? ` + ${r.neu}` : ''}${r.sides === 2 ? ' on each side' : ''}`;

export function ruleText(r) {
  const touch = r.touch ? `${many(r.touch, 'touch', 'touches')} at most.` : 'Unlimited touches.';
  return [
    `${r.sides === 2 ? 'Two grids side by side, each' : 'One grid,'} ${r.w} by ${r.h} yards.`,
    r.win === 'chase' ? `${r.off} players per team, each team at home in one grid. ${many(r.def, 'player')} cross${r.def === 1 ? 'es' : ''} over to press.` : `${r.sides === 2 ? 'On each side: ' : ''}${r.off} on offense, ${r.def} on defense.`,
    r.neu ? `${many(r.neu, 'neutral player')}${r.sides === 2 ? ' on each side' : ''}, always with the team on the ball.` : '',
    r.spots === 'outside' ? 'Offense plays from the outside lines.' : 'Offense can move anywhere in the grid.',
    touch, WIN[r.win].text,
    r.score === 'passes' ? `${r.need} passes in a row is 1 point.` : r.score === 'goals' ? 'Score in the other team\u2019s small goal for 1 point.' : 'No scoring.',
    r.bonus && r.sides === 2 && r.score !== 'none' ? `Winning it and finding the other grid is ${many(r.bonus, 'point')}.` : '',
    `${many(r.rounds, 'round')} of ${many(r.mins, 'minute')}${r.rounds > 1 && r.rest ? ` with ${many(r.rest, 'minute')} of rest` : ''}: ${many(totalMinutes(r), 'minute')} in all.`,
    ...String(r.custom || '').split('\n').map(x => x.trim()),
  ].filter(Boolean);
}

/** Grids as { x, y, w, h } in meters. */
export function grids(r) {
  const w = r.w * YD, h = r.h * YD, all = r.sides * w + (r.sides - 1) * GAP;
  return Array.from({ length: r.sides }, (_, i) => ({ x: CX - all / 2 + i * (w + GAP), y: CY - h / 2, w, h }));
}
const mid = z => [z.x + z.w / 2, z.y + z.h / 2];
function ring(z, n, k, size) {
  const a = Math.PI / 2 + (k * 2 * Math.PI) / n, dx = Math.cos(a), dy = Math.sin(a), [cx, cy] = mid(z);
  if (size === 1) { const s = 1 / Math.max(Math.abs(dx) / (z.w / 2), Math.abs(dy) / (z.h / 2)); return [cx + dx * s, cy + dy * s]; }
  return [cx + dx * z.w / 2 * size, cy + dy * z.h / 2 * size];
}
function spots(r, z, role, n) {
  const size = role === 'att' ? (r.spots === 'outside' ? 1 : 0.68) : role === 'neutral' ? (r.spots === 'outside' ? (n === 1 ? 0 : 0.35) : 1) : 0.36;
  const inner = role === 'att' && size < 1 && n > 5 ? Math.floor(n / 3) : 0;
  return Array.from({ length: n }, (_, k) => (k < n - inner ? ring(z, n - inner, k, size) : ring(z, inner, k - n + inner, 0.25)));
}

/** Players and equipment for the starting picture, in the same form a drawn play uses. */
export function layout(r) {
  const zs = grids(r), extra = [], count = { us: 0, them: 0, neutral: 0 };
  const add = (z, role, team, n) => spots(r, zs[z], role, n).forEach(([x, y]) => extra.push({ id: `f${extra.length}`, side: role, team, z, n: role === 'neutral' ? 'N' : ++count[team], x, y }));
  zs.forEach((_, z) => {
    const home = z ? 'them' : 'us', away = z ? 'us' : 'them';
    if (r.win === 'chase' && z) add(z, 'att', home, r.off - r.def); else add(z, 'att', home, r.off);
    if (!(r.win === 'chase' && z)) add(z, 'def', away, r.def);
    if (r.neu) add(z, 'neutral', 'neutral', r.neu);
  });
  const gear = [];
  zs.forEach((z, i) => {
    gear.push({ id: `z${i}`, kind: 'zone', ...z });
    [[0, 0], [1, 0], [0, 1], [1, 1]].forEach(([a, b], k) => gear.push({ id: `c${i}${k}`, kind: 'cone', x: z.x + a * z.w, y: z.y + b * z.h }));
    if (r.score === 'goals') gear.push({ id: 'gt', kind: 'goal', x: CX, y: z.y - 0.8 }, { id: 'gb', kind: 'goal', x: CX, y: z.y + z.h + 0.8 });
  });
  return { extra, gear };
}

/** Small repeatable random source, so a run can be tested. */
const random = seed => () => { seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };

/** A live run. Call tick(run, seconds) to move it on. */
export function start(r, seed = Date.now()) {
  const g = { r, zs: grids(r), rnd: random(seed), t: 0, z: 0, hold: 0, contact: 0, streak: 0, best: 0, passes: 0, wins: 0, points: { us: 0, them: 0 }, say: 'Play!',
    men: layout(r).extra.map(e => ({ ...e, p: [e.x, e.y], home: [e.x, e.y] })) };
  g.ball = { p: [0, 0], h: active(g, 'att')[0].id, fly: null }; g.last = g.ball.h; g.ball.p = foot(man(g, g.ball.h));
  return g;
}
const man = (g, id) => g.men.find(m => m.id === id);
const foot = m => [m.p[0] + 1, m.p[1] - 1];
const active = (g, role) => g.men.filter(m => m.z === g.z && (m.side === role || (role === 'att' && m.side === 'neutral')));
const poss = g => active(g, 'att').find(m => m.team !== 'neutral')?.team || 'us';

function settle(g, z, role) { // give a group fresh places, each to whoever is nearest
  const group = g.men.filter(m => m.z === z && m.side === role), free = spots(g.r, g.zs[z], role, group.length);
  for (const m of group) { free.sort((a, b) => dist(a, m.p) - dist(b, m.p)); m.home = free.shift(); }
}
const kick = (g, to, target, o = {}) => { const from = g.ball.p; g.ball.h = null; g.ball.fly = { from, to, target, t: 0, dur: Math.max(0.25, dist(from, target) / 14), tried: new Set(), ...o }; };
const take = (g, m) => { g.ball.h = m.id; g.ball.fly = null; g.hold = 0; g.contact = 0; g.wait = [1.7, 0.45, 0.8, 1.2][g.r.touch] ?? 1.2; g.wait *= 0.8 + g.rnd() * 0.5; g.last = m.id; };
const point = (g, team, n) => { if (g.r.score !== 'none' && n) g.points[team] += n; };

function won(g, d) {
  const { r } = g, lost = poss(g); g.wins++; g.streak = 0; g.ball.p = foot(d);
  if (r.win === 'switch' || r.win === 'chase') {
    const from = g.z; g.z = 1 - from;
    if (r.win === 'chase') {
      for (const m of g.men) if (m.team === d.team) { m.side = 'att'; m.z = g.z; }
      g.men.filter(m => m.team === lost).sort((a, b) => dist(a.p, mid(g.zs[g.z])) - dist(b.p, mid(g.zs[g.z]))).slice(0, r.def).forEach(m => { m.side = 'def'; m.z = g.z; });
      settle(g, g.z, 'att'); settle(g, g.z, 'def'); settle(g, from, 'att');
    }
    point(g, d.team, r.bonus);
    const mates = active(g, 'att').filter(m => m.id !== d.id && m.team === d.team), to = mates.sort((a, b) => dist(a.p, d.p) - dist(b.p, d.p))[Math.floor(g.rnd() * Math.min(2, mates.length))] || d;
    kick(g, to.id, to.home, { free: true }); g.say = 'Won it! Out to the other grid';
  } else if (r.win === 'swap') {
    let l = man(g, g.last); if (!l || l.side !== 'att') l = active(g, 'att').filter(m => m.side === 'att').sort((a, b) => dist(a.p, d.p) - dist(b.p, d.p))[0];
    [d.side, l.side] = [l.side, d.side]; [d.team, l.team] = [l.team, d.team]; [d.home, l.home] = [l.home, d.home]; [d.n, l.n] = [l.n, d.n];
    take(g, d); g.say = 'Won it! They swap';
  } else if (r.win === 'keep') { flip(g); take(g, d); g.say = 'Won it! Roles change'; }
  else { const a = active(g, 'att'), m = a[Math.floor(g.rnd() * a.length)]; g.ball.p = [mid(g.zs[g.z])[0], g.zs[g.z].y - 3]; kick(g, m.id, m.home, { free: true }); g.say = 'Won it! New ball from the coach'; }
}
function flip(g) { for (const m of g.men) if (m.side !== 'neutral') m.side = m.side === 'att' ? 'def' : 'att'; settle(g, g.z, 'att'); settle(g, g.z, 'def'); }

export function tick(g, dt) {
  g.t += dt;
  const { r, ball, zs } = g, z = zs[g.z], us = active(g, 'att'), them = active(g, 'def'), goals = r.score === 'goals';
  const h = ball.h && man(g, ball.h), up = poss(g) === 'us' ? -1 : 1, goal = [CX, up < 0 ? z.y - 0.8 : z.y + z.h + 0.8];
  const near = (p, list) => list.map(m => [m, dist(m.p, p)]).sort((a, b) => a[1] - b[1]);
  const order = near(ball.p, them).map(x => x[0]), covered = new Set();
  for (const [i, m] of g.men.entries()) {
    const wob = [Math.sin(g.t * 0.9 + i * 2.1) * 0.6, Math.cos(g.t * 0.7 + i * 1.3) * 0.6];
    let to = [m.home[0] + wob[0], m.home[1] + wob[1]], v = 3.6;
    if (m.z === g.z && m.side === 'def') {
      const k = order.indexOf(m);
      if (k < (them.length > 3 ? 2 : 1)) { to = ball.fly ? ball.fly.target : ball.p; v = k ? 4.4 : 5.2; }
      else {
        const t = near(ball.p, us).map(x => x[0]).find(x => x !== h && !covered.has(x));
        if (t) { covered.add(t); to = mix(ball.p, t.p, goals ? 0.75 : 0.5); }
        v = 4.4;
      }
    } else if (m.z === g.z) {
      const [d, gap] = near(m.p, them)[0] || [];
      if (goals && m.side === 'att') to = [to[0], clamp(to[1] + up * z.h * 0.16, z.y, z.y + z.h)];
      if (d && gap < 5) { const s = (5 - gap) * (r.spots === 'outside' ? 0.5 : 0.8); to = [to[0] + (m.p[0] - d.p[0]) / (gap || 1) * s, to[1] + (m.p[1] - d.p[1]) / (gap || 1) * s]; }
      if (m === h) { v = 2; if (goals) { to = mix(m.p, goal, 0.4); v = 3.2; } }
      if (ball.fly?.to === m.id) { to = ball.fly.target; v = 6; }
      to = [clamp(to[0], z.x, z.x + z.w), clamp(to[1], z.y, z.y + z.h)];
    }
    if (m.z != null && dist(m.p, to) > 9) v = 6.8; // changing grids
    const d = dist(m.p, to), go = Math.min(d, v * dt * Math.min(1, 0.25 + d / 2));
    if (d > 0.01) m.p = mix(m.p, to, go / d);
  }
  for (const a of them) for (const b of them) if (a !== b) { const d = dist(a.p, b.p) || 0.1; if (d < 3.4) b.p = [clamp(b.p[0] + (b.p[0] - a.p[0] || 0.1) / d * dt * 3, 1, 67), clamp(b.p[1] + (b.p[1] - a.p[1]) / d * dt * 3, 0, 57)]; }
  if (ball.fly) {
    const f = ball.fly; f.t += dt; const u = Math.min(1, f.t / f.dur); ball.p = mix(f.from, f.target, u);
    if (!f.free) for (const d of them) if (u > 0.12 && !f.tried.has(d.id) && dist(d.p, ball.p) < 1) { f.tried.add(d.id); if (g.rnd() < 0.5) { won(g, d); return g; } }
    if (u < 1) return g;
    if (f.shot) { const team = poss(g), hit = g.rnd() < 0.5; if (hit) point(g, team, 1); g.streak = 0; flip(g); take(g, near(ball.p, active(g, 'att').filter(m => m.side === 'att'))[0][0]); g.say = hit ? 'Goal!' : 'Saved. The other team goes'; return g; }
    take(g, man(g, f.to));
    if (!f.free) { g.passes++; g.streak++; g.best = Math.max(g.best, g.streak); g.say = many(g.streak, 'pass', 'passes') + ' in a row'; if (r.score === 'passes' && g.streak % r.need === 0) { point(g, poss(g), 1); g.say = `${g.streak} in a row: 1 point`; } }
    return g;
  }
  ball.p = foot(h); g.hold += dt;
  const [d, gap] = near(h.p, them)[0] || [null, 99];
  g.contact = gap < 1.4 ? g.contact + dt : 0;
  if (g.contact > 0.6 && g.rnd() < dt * 0.9) { won(g, d); return g; }
  if (goals && dist(h.p, goal) < 9 && g.hold > 0.4) { kick(g, null, goal, { shot: true }); return g; }
  if (g.hold < g.wait && !(gap < 2.4 && g.hold > 0.3)) return g;
  const best = us.filter(m => m !== h).map(m => {
    const L = dist(h.p, m.p) || 1, lane = Math.min(4, ...them.map(q => { const u = clamp(((q.p[0] - h.p[0]) * (m.p[0] - h.p[0]) + (q.p[1] - h.p[1]) * (m.p[1] - h.p[1])) / (L * L), 0.1, 1); return dist(q.p, mix(h.p, m.p, u)); }));
    return [m, lane * 2 + Math.min(9, ...them.map(q => dist(q.p, m.p))) - Math.abs(L - 9) * 0.15 + g.rnd() * 2.5 + (goals ? up * (m.p[1] - h.p[1]) * 0.35 : 0)];
  }).sort((a, b) => b[1] - a[1])[0];
  // Passes go astray, more so under pressure, first time, or over distance.
  const slip = 0.012 + (gap < 3 ? 0.04 : 0) + (r.touch === 1 ? 0.1 : 0) + (best && dist(h.p, best[0].p) > 18 ? 0.03 : 0);
  if (d && gap < 9 && g.rnd() < slip) { won(g, d); return g; }
  if (best) kick(g, best[0].id, best[0].p.slice());
  return g;
}

export const FREE = {
  trans: { name: 'Transitional rondo', what: 'Two grids. 4 offense and 2 defense on each side. Win it, play it across.', rules: {} },
  chase: { name: 'Transitional rondo, chasing', what: 'Two teams of 4. Lose it and two of you chase into the other grid.', rules: { win: 'chase', bonus: 2, need: 5 } },
  r42: { name: '4 v 2 rondo', what: 'One grid. Lose it and swap with the defender.', rules: { sides: 1, win: 'swap', w: 12, h: 12 } },
  r443: { name: '4 v 4 + 3 possession', what: 'Three neutrals help whichever team has it.', rules: { sides: 1, off: 4, def: 4, neu: 3, w: 30, h: 25, spots: 'inside', win: 'keep', need: 8, rounds: 4, mins: 4 } },
  ssg: { name: 'Small-sided game', what: '4 v 4 to small goals.', rules: { sides: 1, off: 4, def: 4, w: 30, h: 40, spots: 'inside', win: 'keep', score: 'goals', touch: 0, rounds: 5, mins: 4 } },
};
export const rulesFor = o => Object.entries(o).reduce((r, [k, v]) => setRule(r, k, v), { ...RULES, ...o });
