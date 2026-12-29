// Draws a play as SVG and handles dragging and animation. Rules live in tactics.js.
import * as T from './tactics.js';
import { tick, start as kickOff } from './freeplay.js';

const r1 = n => Math.round(n * 100) / 100;
export const VIEWS = { full: ['Full field', '-3 -4 74 113'], half: ['Attacking half', '-3 -4 74 62'], mid: ['Midfield', '-3 20 74 62'], own: ['Own half', '-3 47 74 62'] };
/** A free-play drill fills the picture with its own grids. */
function fit(p) {
  const zs = p.gear.filter(g => g.kind === 'zone'), a = Math.min(...zs.map(z => z.x)) - 5, b = Math.max(...zs.map(z => z.x + z.w)) + 5, c = Math.min(...zs.map(z => z.y)) - 5, d = Math.max(...zs.map(z => z.y + z.h)) + 5;
  const w = Math.max(b - a, (d - c) * 74 / 62, 34), h = w * 62 / 74; return [(a + b - w) / 2, (c + d - h) / 2, w, h].map(r1).join(' ');
}
export const GEAR = { cone: 'Cone', pole: 'Pole', goal: 'Small goal', mannequin: 'Mannequin', hurdle: 'Hurdle', ladder: 'Ladder', coach: 'Coach', zone: 'Zone' };

const FIELD = `<rect x="-3" y="-4" width="74" height="113" class="grass"/>${[0, 2, 4, 6, 8].map(i => `<rect x="-60" y="${i * 10.5}" width="188" height="10.5" class="mow"/>`).join('')}
<g class="mark"><rect width="68" height="105"/><path d="M0 52.5H68M13.85 0V16.5H54.15V0M24.85 0V5.5H43.15V0M13.85 105V88.5H54.15V105M24.85 105V99.5H43.15V105M26.7 16.5A9.15 9.15 0 0 0 41.3 16.5M26.7 88.5A9.15 9.15 0 0 1 41.3 88.5M0 1A1 1 0 0 0 1 0M67 0A1 1 0 0 0 68 1M0 104A1 1 0 0 1 1 105M67 105A1 1 0 0 1 68 104"/><circle cx="34" cy="52.5" r="9.15"/><path class="goal" d="M30.34 0V-2.4H37.66V0M30.34 105V107.4H37.66V105"/></g><g class="dot"><circle cx="34" cy="11" r=".4"/><circle cx="34" cy="94" r=".4"/><circle cx="34" cy="52.5" r=".4"/></g>`;

export const gearShape = g => ({
  cone: '<path class="cone" d="M0-1.5L1.4 1.1H-1.4Z"/>',
  pole: '<path class="pole" d="M0 1.6V-2.2"/><path class="cone" d="M0-2.4L2-1.6L0-.8Z"/>',
  goal: '<path class="mini" d="M-2.4 1V-1H2.4V1"/><path class="net" d="M-1.2-1V1M0-1V1M1.2-1V1"/>',
  mannequin: '<circle class="man" cy="-1.5" r=".8"/><path class="man" d="M-1.2 1.9V-.4H1.2V1.9Z"/>',
  hurdle: '<path class="mini" d="M-1.8 1.1V-.9H1.8V1.1"/>',
  ladder: '<path class="mini thin" d="M-1-4V4M1-4V4M-1-3H1M-1-1H1M-1 1H1M-1 3H1"/>',
  coach: '<rect class="coach" x="-1.7" y="-1.7" width="3.4" height="3.4" rx=".5"/><text y="1">C</text>',
  zone: `<rect class="zone" width="${r1(g?.w || 12)}" height="${r1(g?.h || 12)}"/>`,
}[g.kind]);
const BALL = '<circle class="ball" r="1.15"/><path class="patch" d="M0-.55L.52-.17L.32.45H-.32L-.52-.17Z"/>';

/** Offense is an O, defense is an X. */
export function symbol(t, label, ours) {
  const cls = `${t.side === 'neutral' ? 'neutral' : ours ? 'ours' : 'theirs'}${t.gk || t.pos === 'GK' ? ' gk' : ''}`;
  return t.side === 'def' ? `<g class="x ${cls}"><path d="M-1.45-1.45L1.45 1.45M1.45-1.45L-1.45 1.45"/><text x="2" y="2.6">${label}</text></g>`
    : `<g class="o ${cls}"><circle r="2.15"/><text y=".9">${label}</text></g>`;
}

function arrow(l, runSolid) {
  const gap = l.id === 'ball' ? 1.4 : 2.7, n = 40, pts = [];
  for (let k = 0; k <= n; k++) pts.push(T.along(l.from, l.mid, l.to, k / n));
  let len = 0; const at = [0];
  for (let k = 1; k <= n; k++) at.push(len += Math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1]));
  const stop = len - (l.type === 'shot' ? 0 : gap), start = Math.min(gap * 0.9, len / 4);
  const point = d => { let k = at.findIndex(x => x >= d); k = k < 1 ? 1 : k; const u = (d - at[k - 1]) / (at[k] - at[k - 1] || 1), a = pts[k - 1], b = pts[k], g = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1; return [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, (b[0] - a[0]) / g, (b[1] - a[1]) / g]; };
  if (stop - start < 1) return '';
  const path = shift => { const out = []; const m = Math.max(12, Math.ceil((stop - start) * 3)); for (let k = 0; k <= m; k++) { const d = start + (stop - 1.2 - start) * k / m, [x, y, dx, dy] = point(d), s = typeof shift === 'function' ? shift(d - start, stop - 1.2 - start) : shift; out.push(`${r1(x - dy * s)} ${r1(y + dx * s)}`); } return 'M' + out.join('L'); };
  const [x, y, dx, dy] = point(stop), tip = `<path class="tip" d="M${r1(x)} ${r1(y)}L${r1(x - dx * 1.9 - dy)} ${r1(y - dy * 1.9 + dx)}L${r1(x - dx * 1.9 + dy)} ${r1(y - dy * 1.9 - dx)}Z"/>`;
  const dash = (l.type === 'run') !== !!runSolid && l.type !== 'dribble' && l.type !== 'shot' ? ' dash' : '';
  const body = l.type === 'dribble' ? `<path d="${path((d, all) => Math.sin(d * 2) * 0.75 * Math.min(1, d, all - d))}"/>` : l.type === 'shot' ? `<path d="${path(0.42)}"/><path d="${path(-0.42)}"/>` : `<path d="${path(0)}"/>`;
  return `<g class="ln ${l.type}${dash}${l.faint ? ' faint' : ''}">${body}${tip}</g>`;
}
/** Small standalone sample of a line type for the key. */
export const lineSample = (type, runSolid) => `<svg viewBox="0 0 16 5" class="field key" aria-hidden="true">${arrow({ id: 'ball', type, from: [0, 2.5], to: [15.5, 2.5], mid: [8, 2.5] }, runSolid)}</svg>`;

/** Everything that moves or can be picked up. */
export function live(play, states, i, o) {
  const st = states[i], ls = o.lines === false ? [] : T.lines(play, states, i), ts = T.tokens(play);
  const wrap = (id, name, p, body, hit) => `<g class="tok${o.sel === id ? ' sel' : ''}" data-tok="${id}" transform="translate(${r1(p[0])} ${r1(p[1])})"${o.edit ? ` tabindex="0" role="button" aria-label="${name}"` : ''}>${hit}${body}</g>`;
  const gear = g => wrap(g.id, GEAR[g.kind], [g.x, g.y], gearShape(g) + (g.kind === 'zone' && o.sel === g.id ? `<rect class="grip" data-grip="${g.id}" x="${g.w - 1.5}" y="${g.h - 1.5}" width="3" height="3"/>` : ''), g.kind === 'zone' ? '' : '<circle class="hit" r="3"/>');
  const zones = play.gear.filter(g => g.kind === 'zone'), rest = play.gear.filter(g => g.kind !== 'zone');
  return zones.map(gear).join('') + rest.map(gear).join('') + `<g class="lines">${ls.map(l => arrow(l, o.runSolid)).join('')}</g>`
    + ts.map(t => { const w = o.who(t); return wrap(t.id, `${t.side === 'def' ? 'Defense' : t.side === 'att' ? 'Offense' : 'Neutral'} ${w.label}`, st.pos[t.id], symbol(t, t.side === 'def' && !w.ours ? '' : w.label, w.ours), '<circle class="hit" r="3.3"/>'); }).join('')
    + (o.edit ? ls.filter(l => !l.faint && Math.hypot(l.from[0] - l.to[0], l.from[1] - l.to[1]) > 7).map(l => { const p = T.along(l.from, l.mid, l.to, 0.5); return `<circle class="bend" data-bend="${l.id}" cx="${r1(p[0])}" cy="${r1(p[1])}" r="1"/>`; }).join('') : '')
    + wrap('ball', 'Ball', st.ball, BALL, '<circle class="hit" r="2.4"/>');
}
export function field(play, states, i, o = {}) {
  return `<svg ${o.id ? `id="${o.id}"` : ''} class="field" viewBox="${play.kind === 'free' ? fit(play) : (VIEWS[play.view] || VIEWS.half)[1]}" ${o.edit ? 'role="group" aria-label="Field"' : 'aria-hidden="true"'}>${FIELD}<g class="live">${live(play, states, i, o)}</g></svg>`;
}

/** Wire up the editor's field. ctx: { play, i, opts, change(fn), select(id) } */
export function mount(svg, ctx) {
  const spot = e => { const m = svg.getScreenCTM().inverse(), p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m); return [p.x, p.y]; };
  const paint = p => { svg.querySelector('.live').innerHTML = live(p, T.resolve(p), ctx.i, ctx.opts); };
  let d = null;
  /** What a press means: the nearest thing to the finger, with room for a fingertip. */
  const pick = e => {
    const grip = e.target.dataset?.grip, p = spot(e), px = 1 / svg.getScreenCTM().a;
    if (grip) return { grip };
    const st = T.resolve(ctx.play)[ctx.i], all = [...Object.entries(st.pos).map(([id, q]) => [{ id }, q, Math.max(3.3, 22 * px)]), [{ id: 'ball' }, st.ball, Math.max(2.4, 20 * px)],
      ...ctx.play.gear.filter(g => g.kind !== 'zone').map(g => [{ id: g.id }, [g.x, g.y], Math.max(3, 20 * px)]),
      ...[...svg.querySelectorAll('.bend')].map(c => [{ bend: c.dataset.bend }, [+c.getAttribute('cx'), +c.getAttribute('cy')], Math.max(1.5, 14 * px)])];
    const near = all.map(([x, q, r]) => [x, Math.hypot(q[0] - p[0], q[1] - p[1]), r]).filter(x => x[1] <= x[2]).sort((a, b) => a[1] - b[1])[0];
    return near?.[0] || { id: e.target.closest?.('.tok')?.dataset.tok };
  };
  // Stops the page scrolling under a finger that is on a player; empty grass still scrolls.
  svg.addEventListener('touchstart', e => { const t = e.touches[0], x = pick({ target: e.target, clientX: t.clientX, clientY: t.clientY }); if (!ctx.busy() && (x.id || x.bend || x.grip)) e.preventDefault(); }, { passive: false });
  const apply = (play, d, p) => {
    if (d.bend) T.bendLine(play, ctx.i, d.bend, p);
    else if (d.grip) { const g = play.gear.find(x => x.id === d.grip); g.w = Math.max(3, p[0] - g.x); g.h = Math.max(3, p[1] - g.y); }
    else if (d.id === 'ball') T.moveBall(play, ctx.i, p);
    else { const g = play.gear.find(x => x.id === d.id), at = [p[0] - d.off[0], p[1] - d.off[1]]; if (g) [g.x, g.y] = at.map((v, k) => Math.min([71, 108][k], Math.max([-2, -3][k], v))); else T.moveToken(play, ctx.i, d.id, at); }
  };
  svg.addEventListener('pointerdown', e => {
    if (ctx.busy() || e.button) return;
    const { bend, grip, id } = pick(e);
    if (!bend && !grip && !id) { ctx.select(null); return; }
    const p = spot(e), st = T.resolve(ctx.play)[ctx.i], g = ctx.play.gear.find(x => x.id === id);
    const at = g ? [g.x, g.y] : st.pos[id] || p;
    d = { bend, grip, id, off: [p[0] - at[0], p[1] - at[1]], x: e.clientX, y: e.clientY, moved: false };
    svg.setPointerCapture(e.pointerId); e.preventDefault();
  });
  svg.addEventListener('pointermove', e => {
    if (!d) return;
    if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 5) return;
    d.moved = true; d.draft = structuredClone(ctx.play); apply(d.draft, d, spot(e)); paint(d.draft);
  });
  const finish = e => {
    if (!d) return;
    const was = d; d = null;
    if (e.type === 'pointercancel') { paint(ctx.play); return; }
    if (was.moved) ctx.change(p => Object.assign(p, was.draft)); else if (was.id) ctx.select(was.id);
  };
  svg.addEventListener('pointerup', finish); svg.addEventListener('pointercancel', finish);
  svg.addEventListener('keydown', e => {
    const id = e.target.dataset?.tok, k = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!id || ctx.busy()) return;
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); ctx.select(id); return; }
    if (!k) return;
    e.preventDefault();
    const g = ctx.play.gear.find(x => x.id === id), st = T.resolve(ctx.play)[ctx.i], at = g ? [g.x, g.y] : id === 'ball' ? st.ball : st.pos[id], by = id === 'ball' ? 4 : 1.5;
    ctx.change(p => apply(p, { id, off: [0, 0] }, [at[0] + k[0] * by, at[1] + k[1] * by]));
  });
  return { paint };
}

/** Animate from step `from` to the end. Returns stop(). */
export function run(svg, play, o) {
  const states = T.resolve(play), g = svg.querySelector('.live');
  let i = o.from, began = null, raf, over = false;
  const scene = () => {
    g.innerHTML = live(play, states, i, { ...o.opts, edit: false, sel: null, lines: false });
    const ls = T.lines(play, states, i + 1).map(l => arrow(l, o.opts.runSolid)).join('');
    g.querySelector('.lines').innerHTML = ls; o.onstep(i + 1);
  };
  const tick = now => {
    if (over || !svg.isConnected) return;
    began ??= now;
    const t = Math.min(1, (now - began) / o.ms()), at = T.between(play, states, i, t);
    for (const el of g.querySelectorAll('[data-tok]')) { const p = el.dataset.tok === 'ball' ? at.ball : at.pos[el.dataset.tok]; if (p) el.setAttribute('transform', `translate(${r1(p[0])} ${r1(p[1])})`); }
    if (t === 1) { if (now - began < o.ms() + 350) { raf = requestAnimationFrame(tick); return; } i++; began = null; if (i >= states.length - 1) { if (!o.loop()) { over = true; o.done(); return; } i = 0; } scene(); }
    raf = requestAnimationFrame(tick);
  };
  scene(); raf = requestAnimationFrame(tick);
  return () => { over = true; cancelAnimationFrame(raf); return i; };
}

/** The whole field with a mark for each set piece where it is taken. */
export function map(marks, ghost, choosing) {
  const at = {}, ball = p => `<g transform="translate(${r1(p[0])} ${r1(p[1])}) scale(1.5)">${BALL}</g>`;
  return `<svg id="map" class="field${choosing ? ' choosing' : ''}" viewBox="${VIEWS.full[1]}" aria-hidden="true">${FIELD}${marks.map(m => {
    const k = `${Math.round(m.at[0] / 4)},${Math.round(m.at[1] / 4)}`, n = at[k] = (at[k] ?? -1) + 1, x = m.at[0] + (m.at[0] > 34 ? -1 : 1) * n * 6;
    return `<g class="mk ${m.ours ? 'ours' : 'theirs'}" data-act="open-play" data-id="${m.id}" transform="translate(${r1(Math.min(65.5, Math.max(2.5, x)))} ${r1(Math.min(102, Math.max(2.5, m.at[1])))})"><circle r="4.5" class="hit"/><circle r="2.6"/><text y="1">${m.n}</text></g>`;
  }).join('')}${ghost ? ball(ghost) : ''}</svg>`;
}
export const pointOn = (svg, e) => { const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse()); return [p.x, p.y]; };

/** Run a free-play drill live. Returns stop(). */
export function runFree(svg, play, o) {
  const g = kickOff(play.rules), box = svg.querySelector('.live'), gear = [...box.querySelectorAll('[data-tok]')].filter(x => play.gear.some(y => y.id === x.dataset.tok)).map(x => x.outerHTML).join('');
  let was = null, raf, over = false, said = '';
  const frame = now => {
    if (over || !svg.isConnected) return;
    let left = Math.min(0.1, was ? (now - was) / 1000 : 0) * o.speed(); was = now;
    while (left > 0) { tick(g, Math.min(0.04, left)); left -= 0.04; }
    box.innerHTML = gear + g.men.map(m => `<g transform="translate(${r1(m.p[0])} ${r1(m.p[1])})"${m.z === g.z ? '' : ' class="idle"'}>${symbol(m, o.label(m), m.team === 'us')}</g>`).join('') + `<g transform="translate(${r1(g.ball.p[0])} ${r1(g.ball.p[1])})">${BALL}</g>`;
    const line = [g.say, g.points.us, g.points.them, g.best, g.wins].join(); if (line !== said) { said = line; o.onsay(g); }
    raf = requestAnimationFrame(frame);
  };
  raf = requestAnimationFrame(frame);
  return () => { over = true; cancelAnimationFrame(raf); };
}
