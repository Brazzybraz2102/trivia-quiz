import * as L from './logic.js';
import * as T from './tactics.js';
import { field, lineSample, symbol, gearShape, VIEWS, GEAR } from './board.js';
import * as B from './library.js';
import { btn, chips, shareBtn, sharedTag } from './ui.js';
const { html, raw } = L;

/** Who a token is: our side takes shirt numbers from the lineup for that formation. */
export function who(s, play) {
  const shape = play[play.us].shape;
  let all = s.lineup.slots[shape];
  if (shape && !all) { const c = structuredClone({ players: s.players, lineup: s.lineup }); L.setShape(c, shape); all = L.slots(c); }
  return t => {
    const ours = t.team ? t.team === 'us' : t.side === play.us, p = ours && all && t.slot != null ? s.players.find(x => x.id === all[t.slot][0]) : t.pid ? s.players.find(x => x.id === t.pid) : null;
    return { ours, name: p?.name || '', label: L.esc(p ? p.num : t.n ?? (t.slot != null ? t.slot + 1 : '')) };
  };
}
export const thumb = (s, p) => { const st = T.resolve(p), i = Math.min(1, st.length - 1); return raw(field(p, st, i, { who: who(s, p), runSolid: s.runSolid })); };

const slider = (side, k, label, v, low, high) => html`<div class="sl"><label for="sl-${side}-${k}">${label} <b>${v}</b></label><input type="range" min="1" max="10" id="sl-${side}-${k}" value="${v}" data-live="${side}.${k}" data-change="slide" data-id="${side}.${k}"><small><span>${low}</span><span>${high}</span></small></div>`;
export const select = (id, label, opts, v, act) => html`<div class="field"><label for="${id}">${label}</label><select id="${id}" data-change="${act}" data-id="${id}">${opts.map(([k, t]) => html`<option value="${k}" ${k === v ? html`selected` : ''}>${t}</option>`)}</select></div>`;
const shapes = s => [['', 'No formation'], ...Object.keys(L.SHAPES).map(k => [k, k === s.lineup.primary ? `${k} (our primary)` : k])];
const styles = o => Object.entries(o).map(([k, x]) => [k, x.name]);
const icon = body => raw(`<svg viewBox="-3 -3 6 6" class="field ic" aria-hidden="true">${body}</svg>`);

/** Name, tags and the buttons every kind of drawing has. */
export const top = (p, more = '') => html`<div class="head"><div><button type="button" class="link" data-act="close-play">All ${B.TABS[B.tabOf(p)].toLowerCase()}</button><h1>${p.name}</h1>${sharedTag(p)}</div><div class="btns">${btn('Add to a session', 'to-session', p.id)}${shareBtn('boards', p)}${btn('Rename', 'name-play', p.id, 'ghost')}${btn('Copy', 'dup-play', p.id, 'ghost')}${more}${btn('Delete', 'del-play', p.id, 'ghost danger')}</div></div>`;
export const tagPanel = (s, p) => html`<details open id="d-tags"><summary>Tags</summary>
  ${[['Where', B.WHERE], ['What for', B.TOPIC], ['Your tags', s.tags]].map(([n, list]) => (list.length ? html`<div><span class="lab">${n}</span><div class="chips" role="group" aria-label="${n}">${list.map(t => html`<button type="button" data-act="toggle-tag" data-id="${t}" aria-pressed="${p.tags.includes(t)}">${t}</button>`)}</div></div>` : ''))}
  <div class="newtag"><div class="field"><label for="new-tag">New tag</label><input id="new-tag" maxlength="30" data-enter="add-tag" placeholder="Such as Rainy day" autocomplete="off"></div>${btn('Add tag', 'add-tag', '', 'ghost')}</div>
  ${s.tags.length ? btn('Edit your tags', 'edit-tags', '', 'link') : ''}</details>`;
/** Our people in this set piece, who they are and what they do. */
const jobs = (s, p, w) => { const mine = T.tokens(p).filter(t => t.side === p.us && t.slot == null); return mine.length ? html`<section class="jobs"><h2>Jobs</h2><ul>${mine.map(t => { const e = p.extra.find(x => x.id === t.id); return html`<li><span class="num">${raw(w(t).label)}</span><div class="field"><label for="who-${t.id}" class="sr">Player in spot ${t.n}</label><select id="who-${t.id}" data-change="job-who" data-id="${t.id}"><option value="">Choose a player</option>${s.players.slice().sort((a, b) => a.num - b.num).map(x => html`<option value="${x.id}" ${x.id === e.pid ? html`selected` : ''}>${x.num} ${x.name}</option>`)}</select></div><div class="field"><label for="job-${t.id}" class="sr">Job in spot ${t.n}</label><input id="job-${t.id}" data-change="job" data-id="${t.id}" value="${e.job || ''}" placeholder="Job" autocomplete="off"></div></li>`; })}</ul></section>` : ''; };

export function editor(s, ui, p) {
  const i = ui.step = Math.min(ui.step || 0, p.frames.length - 1), st = T.resolve(p), w = who(s, p), f = p.frames[i];
  const t = T.tokens(p).find(x => x.id === ui.sel), g = p.gear.find(x => x.id === ui.sel), wt = t && w(t);
  const hint = i ? 'Drag a player to make a run. Drag the ball to a teammate to pass, or into the goal to shoot.' : 'Set up where everyone starts, then tap Add step.';
  return html`${top(p, btn('Mirror it', 'mirror', p.id, 'ghost'))}
  <div class="editor"><div class="stage">
    ${raw(field(p, st, i, { id: 'board', edit: true, sel: ui.sel, who: w, runSolid: s.runSolid }))}
    <div class="controls"><button type="button" class="primary" id="play" data-act="play" ${p.frames.length < 2 ? html`disabled` : ''}>Play</button>
      <div class="chips" role="group" aria-label="Steps">${p.frames.map((_, k) => html`<button type="button" data-act="step" data-id="${k}" aria-pressed="${k === i}" aria-label="Step ${k + 1}">${k + 1}</button>`)}</div>
      <button type="button" class="bib" data-act="add-step">Add step</button></div>
    <p class="hint" id="hint">${hint}</p>
    ${t || g || ui.sel === 'ball' ? html`<div class="selbar"><b>${t ? `${t.side === 'att' ? 'Offense' : t.side === 'def' ? 'Defense' : 'Neutral'} ${wt.label === '' ? '' : '#' + wt.label}${wt.name ? ', ' + wt.name : ''}${t.pos ? ', ' + t.pos : ''}` : g ? GEAR[g.kind] : 'Ball'}</b>
      ${t && st[i].h !== t.id ? btn('Give the ball', 'give', t.id, 'ghost') : ''}${i && (f.pos[ui.sel] || (ui.sel === 'ball' && f.ball)) ? btn('Undo this move', 'unmove', ui.sel, 'ghost') : ''}${t || g ? btn('Remove', 'remove-tok', ui.sel, 'ghost danger') : ''}</div>` : ''}
    <div class="field note"><label for="step-note">Coaching point for step ${i + 1}</label><input id="step-note" data-change="step-note" data-id="${i}" value="${f.note || ''}" placeholder="Shown while the play runs" autocomplete="off"></div>
    <div class="controls">${chips([['0.6', 'Slow'], ['1', 'Normal'], ['1.7', 'Fast']], ui.speed || '1', 'speed')}<button type="button" class="ghost" data-act="loop" aria-pressed="${!!ui.loop}">Repeat ${ui.loop ? 'on' : 'off'}</button><button type="button" class="ghost" data-act="undo-play" ${ui.hist?.length ? '' : html`disabled`}>Undo</button>${p.frames.length > 1 ? btn(`Delete step ${i + 1}`, 'del-step', '', 'ghost danger') : ''}</div>
    ${p.kind === 'set' ? jobs(s, p, w) : ''}
  </div>
  <div class="side">
    <div class="peek">${raw(field(p, st, i, { who: w, runSolid: s.runSolid }))}</div>
    <div class="field"><span class="lab">We are</span>${chips([['att', 'Attacking'], ['def', 'Defending']], p.us, 'us')}</div>
    ${p.kind === 'drill' ? html`<details open id="d-drill"><summary>Drill details</summary>
      <div class="two-f"><div class="field"><label for="dr-min">Minutes</label><input id="dr-min" type="number" min="1" max="180" value="${B.minutesOf(p)}" data-change="drill" data-id="min"></div><div class="field"><label for="dr-players">Players needed</label><input id="dr-players" type="number" min="1" max="60" value="${p.players || ''}" placeholder="${B.playersOf(p) || ''}" data-change="drill" data-id="players"></div></div>
      <div class="field"><label for="dr-needs">Equipment</label><input id="dr-needs" value="${p.needs || ''}" data-change="drill" data-id="needs" placeholder="Such as 8 cones, 2 small goals" autocomplete="off"></div>
      <div class="field"><label for="dr-points">Coaching points</label><textarea id="dr-points" rows="3" data-change="drill" data-id="points">${p.points || ''}</textarea></div></details>` : ''}
    ${tagPanel(s, p)}
    <details open id="d-att"><summary>Offense${p.us === 'att' ? ' (us)' : ' (opponent)'}</summary>
      <div class="two-f">${select('att-shape', 'Formation', shapes(s), p.att.shape, 'team-shape')}${select('att-style', 'Style of play', styles(T.OFFENSE), p.att.style, 'team-style')}</div>
      <p class="quiet">${T.OFFENSE[p.att.style].what}</p>${slider('att', 'width', 'Width', p.att.width, 'Narrow', 'Wide')}${slider('att', 'fwd', 'Players forward', p.att.fwd, 'Stay home', 'Commit')}
      <label class="ck"><input type="checkbox" id="att-auto" data-change="auto" data-id="att" ${p.att.auto ? html`checked` : ''}>Teammates move with the ball by themselves</label>
      ${btn(`Simulate the attack from step ${i + 1}`, 'simulate')}<small>Adds the steps for you, up to a shot. Edit anything after.</small></details>
    <details open id="d-def"><summary>Defense${p.us === 'def' ? ' (us)' : ' (opponent)'}</summary>
      <div class="two-f">${select('def-shape', 'Formation', shapes(s), p.def.shape, 'team-shape')}${select('def-style', 'Style of play', styles(T.DEFENSE), p.def.style, 'team-style')}</div>
      <p class="quiet">${T.DEFENSE[p.def.style].what}</p>${slider('def', 'width', 'Width', p.def.width, 'Narrow', 'Wide')}${slider('def', 'line', 'Line height', p.def.line, 'Deep', 'High')}${slider('def', 'press', 'Pressure', p.def.press, 'Contain', 'Hunt the ball')}
      <label class="ck"><input type="checkbox" id="def-auto" data-change="auto" data-id="def" ${p.def.auto ? html`checked` : ''}>Defenders react to the ball by themselves</label></details>
    <details open id="d-add"><summary>Add to the field</summary><div class="palette">${[['att', 'Attacker', symbol({ side: 'att' }, '', true)], ['def', 'Defender', symbol({ side: 'def' }, '', false)], ['neutral', 'Neutral', symbol({ side: 'neutral' }, '', false)], ...Object.entries(GEAR).map(([k, n]) => [k, n, k === 'zone' ? '<rect class="zone" x="-2.3" y="-2.3" width="4.6" height="4.6"/>' : k === 'ladder' ? '<g transform="scale(.65)">' + gearShape({ kind: k }) + '</g>' : gearShape({ kind: k })])].map(([k, n, body]) => html`<button type="button" class="ghost" data-act="add-tok" data-id="${k}">${icon(body)}${n}</button>`)}</div></details>
    <details open id="d-view"><summary>Field and symbols</summary>${chips(Object.entries(VIEWS).map(([k, v]) => [k, v[0]]), p.view, 'field-view')}
      <ul class="legend"><li>${icon(symbol({ side: 'att' }, '', true))}Offense</li><li>${icon(symbol({ side: 'def' }, '', false))}Defense</li>${[['run', 'Run without the ball'], ['pass', 'Pass'], ['dribble', 'Dribble'], ['shot', 'Shot']].map(([k, n]) => html`<li>${raw(lineSample(k, s.runSolid))}${n}</li>`)}</ul>
      <label class="ck"><input type="checkbox" id="run-solid" data-change="run-solid" ${s.runSolid ? html`checked` : ''}>Swap them: solid runs, dashed passes</label></details>
  </div></div>`;
}
