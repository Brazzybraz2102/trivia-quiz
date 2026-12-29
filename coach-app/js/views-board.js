import * as L from './logic.js';
import * as T from './tactics.js';
import { field, lineSample, symbol, gearShape, VIEWS, GEAR } from './board.js';
import { head, btn, chips } from './ui.js';
const { html, raw } = L;

export const tabs = tab => html`<div class="tools">${chips([['sessions', 'Sessions'], ['plays', 'Plays']], tab, 'tab')}</div>`;

/** Who a token is: our side takes shirt numbers from the lineup for that formation. */
export function who(s, play) {
  const shape = play[play.us].shape;
  let all = s.lineup.slots[shape];
  if (shape && !all) { const c = structuredClone({ players: s.players, lineup: s.lineup }); L.setShape(c, shape); all = L.slots(c); }
  return t => {
    const ours = t.side === play.us, p = ours && all && t.slot != null ? s.players.find(x => x.id === all[t.slot][0]) : null;
    return { ours, name: p?.name || '', label: L.esc(p ? p.num : t.n ?? (t.slot != null ? t.slot + 1 : '')) };
  };
}
export const thumb = (s, p) => { const st = T.resolve(p), i = Math.min(1, st.length - 1); return raw(field(p, st, i, { who: who(s, p), runSolid: s.runSolid })); };

const slider = (side, k, label, v, low, high) => html`<div class="sl"><label for="sl-${side}-${k}">${label} <b>${v}</b></label><input type="range" min="1" max="10" id="sl-${side}-${k}" value="${v}" data-live="${side}.${k}" data-change="slide" data-id="${side}.${k}"><small><span>${low}</span><span>${high}</span></small></div>`;
const select = (id, label, opts, v, act) => html`<div class="field"><label for="${id}">${label}</label><select id="${id}" data-change="${act}" data-id="${id}">${opts.map(([k, t]) => html`<option value="${k}" ${k === v ? html`selected` : ''}>${t}</option>`)}</select></div>`;
const shapes = s => [['', 'No formation'], ...Object.keys(L.SHAPES).map(k => [k, k === s.lineup.primary ? `${k} (our primary)` : k])];
const styles = o => Object.entries(o).map(([k, x]) => [k, x.name]);
const icon = body => raw(`<svg viewBox="-3 -3 6 6" class="field ic" aria-hidden="true">${body}</svg>`);

export function plays(s, ui) {
  const p = s.boards.find(b => b.id === ui.play);
  if (!p) return html`${head('Plays', 'Draw it once, then press play to show the team how it moves.')}${tabs('plays')}
    ${s.boards.length ? html`<div class="gallery">${s.boards.map(b => html`<button type="button" class="playcard" data-act="open-play" data-id="${b.id}">${thumb(s, b)}<b>${b.name}</b><small>${b.frames.length} ${b.frames.length === 1 ? 'step' : 'steps'}</small></button>`)}</div>` : ''}
    <section class="starts"><h2>Start a new play</h2><div>${Object.entries(T.STARTS).map(([k, x]) => html`<button type="button" class="ghost" data-act="new-play" data-id="${k}"><b>${x.name}</b><small>${x.what}</small></button>`)}</div></section>`;

  const i = ui.step = Math.min(ui.step || 0, p.frames.length - 1), st = T.resolve(p), w = who(s, p), f = p.frames[i];
  const t = T.tokens(p).find(x => x.id === ui.sel), g = p.gear.find(x => x.id === ui.sel), wt = t && w(t);
  const hint = i ? 'Drag a player to make a run. Drag the ball to a teammate to pass, or into the goal to shoot.' : 'Set up where everyone starts, then tap Add step.';
  return html`<div class="head"><div><button type="button" class="link" data-act="close-play">All plays</button><h1>${p.name}</h1></div><div class="btns">${btn('Rename', 'name-play', p.id, 'ghost')}${btn('Copy', 'dup-play', p.id, 'ghost')}${btn('Delete', 'del-play', p.id, 'ghost danger')}</div></div>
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
  </div>
  <div class="side">
    <div class="peek">${raw(field(p, st, i, { who: w, runSolid: s.runSolid }))}</div>
    <div class="field"><span class="lab">We are</span>${chips([['att', 'Attacking'], ['def', 'Defending']], p.us, 'us')}</div>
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
