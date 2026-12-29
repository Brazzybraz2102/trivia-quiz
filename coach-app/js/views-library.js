import * as L from './logic.js';
import * as B from './library.js';
import * as P from './freeplay.js';
import * as T from './tactics.js';
import { field, map } from './board.js';
import { editor, thumb, tagPanel, top, select, who } from './views-board.js';
import { head, btn, chips, tag, empty } from './ui.js';
const { html, raw } = L;

export const tabs = tab => html`<div class="tools">${chips(Object.entries(B.TABS), tab, 'tab')}</div>`;
const TEXT = {
  set: ['Set pieces', 'Corners, free kicks and throw-ins, kept by where on the field they happen.'],
  play: ['Plays', 'Patterns for open play, drawn step by step.'],
  drill: ['Drills', 'Your collection. Build it up here, then fill your sessions from it.'],
};
const steps = p => (p.kind === 'free' ? `free play, ${P.shortRules(p.rules)}` : `${p.kind === 'set' ? `${p.us === 'def' ? 'Against us' : 'For us'}, ` : ''}${p.frames.length} ${p.frames.length === 1 ? 'step' : 'steps'}`);
const about = (s, p) => { const n = B.playersOf(p), used = B.usedIn(s, p.id); return [`${B.minutesOf(p)} min`, n ? `${n} players` : '', steps(p), used ? `in ${used} ${used === 1 ? 'session' : 'sessions'}` : ''].filter(Boolean).join(', '); };
const card = (s, p, n) => html`<div class="item"><button type="button" class="playcard" data-act="open-play" data-id="${p.id}">${thumb(s, p)}<b>${n ? `${n}. ` : ''}${p.name}</b><small>${about(s, p)}</small><span class="tags">${p.tags.map(t => tag(t))}</span></button>${btn('Add to a session', 'to-session', p.id, 'ghost')}</div>`;

/** Inside a session: pick from the collection, as many as you like. */
export function picker(s, ui, pl) {
  const kind = ui.from || 'drill', all = s.boards.filter(b => B.tabOf(b) === kind), on = (ui.pickTags || []).filter(t => B.allTags(s).includes(t)), list = B.search(B.matching(all, on), ui.dq || ''), left = (+pl.target || 0) - L.minutes(pl);
  return html`<section class="picker" id="picker"><div class="head"><div><h2>Add to ${pl.title}</h2><p>${left > 0 ? `${left} minutes left to fill.` : left === 0 ? 'The session is full.' : `${-left} minutes over.`}</p></div>${btn('Done', 'pick-done', '', 'ghost')}</div>
    ${chips(Object.entries(B.TABS).slice(1), kind, 'pick-from')}
    <div class="field"><label for="dq">Search</label><input id="dq" type="search" value="${ui.dq || ''}" placeholder="Name, tag or coaching point" autocomplete="off"></div>
    ${chipsFor(B.usedTags(s, all), on, 'pick-tag')}
    ${list.length ? html`<ul>${list.map(p => { const n = pl.blocks.filter(b => b.play === p.id).length; return html`<li><button type="button" class="mini-play" data-act="open-play" data-id="${p.id}" aria-label="Open ${p.name}">${thumb(s, p)}</button><div><b>${p.name}</b><small>${about(s, p)}</small>${n ? html`<small class="ok">Added${n > 1 ? ` ${n} times` : ''}</small>` : ''}</div>${btn('Add', 'pick-add', p.id)}</li>`; })}</ul>` : html`<p class="quiet">Nothing matches. ${all.length ? 'Try fewer tags or another word.' : ''}</p>`}
    ${btn('New drill', 'new-drill', 'session', 'ghost')}</section>`;
}
const chipsFor = (used, on, act) => (used.length ? html`<div class="chips tagset" role="group" aria-label="Filter by tag">${used.map(([t, n]) => html`<button type="button" data-act="${act}" data-id="${t}" aria-pressed="${on.includes(t)}">${t} <small>${n}</small></button>`)}</div>` : '');
const starts = (title, items) => html`<section class="starts"><h2>${title}</h2><div>${items.map(([act, k, x]) => html`<button type="button" class="ghost" data-act="${act}" data-id="${k}"><b>${x.name}</b><small>${x.what}</small></button>`)}</div></section>`;

export function library(s, ui) {
  const p = s.boards.find(b => b.id === ui.play);
  if (p) return p.kind === 'free' ? freeEditor(s, ui, p) : editor(s, ui, p);
  const tab = ui.tab, all = s.boards.filter(b => B.tabOf(b) === tab), on = (ui.tags || []).filter(t => B.allTags(s).includes(t)), list = B.matching(all, on), used = B.usedTags(s, all);
  const filter = used.length ? html`<div class="filter"><span class="lab">Show only</span>${chipsFor(used, on, 'filter-tag')}${on.length ? btn('Clear', 'clear-tags', '', 'link') : ''}</div>` : '';
  const cards = list.length ? html`<div class="gallery">${list.map((b, i) => card(s, b, tab === 'set' && i + 1))}</div>` : all.length || tab !== 'drill' ? html`<p class="quiet nothing">${all.length ? 'Nothing here has all of those tags.' : 'Nothing saved here yet.'}</p>` : empty('No drills yet', 'Add one, or start from an example below.', 'new-drill', 'New drill');
  const drills = starts('New free-play drill', Object.entries(P.FREE).map(([k, x]) => ['new-free', k, x]));
  return html`${head(...TEXT[tab], tab === 'drill' ? btn('New drill', 'new-drill') : '')}${tabs(tab)}
    ${tab === 'set' ? html`<div class="setpage">${setMap(s, ui, list)}<div>${filter}${cards}</div></div>` : html`${filter}${cards}`}
    ${tab === 'drill' ? html`${drills}${starts('New step-by-step drill', B.startsFor('drill').map(k => ['new-play', k, T.STARTS[k]]))}` : tab === 'play' ? starts('New play', B.startsFor('play').map(k => ['new-play', k, T.STARTS[k]])) : ''}`;
}

const AREAS = [['', 'Choose'], ...[['Attacking third', 24], ['Midfield', 50], ['Defensive third', 82]].flatMap(([n, y]) => [['Left', 7], ['Middle', 34], ['Right', 61]].map(([m, x]) => [`${x},${y}`, `${m}, ${n.toLowerCase()}`]))];
function setMap(s, ui, list) {
  const type = ui.setType || 'corner', us = ui.setUs || 'att', spot = ui.spot && B.snap(type, ui.spot);
  return html`<section class="setnew"><h2>New set piece</h2>
    <div class="field"><span class="lab">Kind</span>${chips(Object.entries(B.SETS), type, 'set-type')}</div>
    <div class="field"><span class="lab">Who takes it</span>${chips([['att', 'We do'], ['def', 'They do']], us, 'set-us')}</div>
    <div class="two-f">${select('set-spot', 'Where', AREAS, ui.spot ? ui.spot.join() : '', 'set-spot')}<div class="make">${btn(spot ? 'Set it up' : 'Pick a spot first', 'new-set', '', 'primary')}</div></div>
    <p class="hint">${spot ? B.setName(type, spot, us) : 'Numbers on the field are your saved set pieces. Tap one to open it.'}</p>
    ${raw(map(list.map((b, i) => ({ id: b.id, n: i + 1, at: B.spotOf(b), ours: b.us === 'att' })), spot, true))}
    <small>The team taking it attacks the top goal.</small></section>`;
}

const step = (r, k, label, unit = '') => html`<div class="rule"><span id="l-${k}">${label}</span><div role="group" aria-labelledby="l-${k}"><button type="button" class="ghost" data-act="rule" data-id="${k}:-1" aria-label="Less" ${r[k] <= P.RANGE[k][0] ? html`disabled` : ''}>−</button><output>${r[k]}${unit}</output><button type="button" class="ghost" data-act="rule" data-id="${k}:1" aria-label="More" ${r[k] >= P.RANGE[k][1] ? html`disabled` : ''}>+</button></div></div>`;
function freeEditor(s, ui, p) {
  const r = p.rules, st = T.resolve(p), each = r.sides === 2 ? (r.win === 'chase' ? 'per team' : 'per side') : '';
  const wins = Object.entries(P.WIN).filter(([, x]) => x.sides === r.sides).map(([k, x]) => [k, x.name]);
  return html`${top(p, btn('Draw it in steps', 'free-steps', p.id, 'ghost'))}
  <div class="editor"><div class="stage">
    ${raw(field(p, st, 0, { id: 'free', lines: false, who: who(s, p) }))}
    <div class="controls"><button type="button" class="primary" id="play" data-act="run-free">Run the drill</button>${chips([['0.6', 'Slow'], ['1', 'Normal'], ['1.7', 'Fast']], ui.speed || '1', 'speed')}<button type="button" class="ghost" data-act="undo-play" ${ui.hist?.length ? '' : html`disabled`}>Undo</button></div>
    <div class="tally" id="score"><p id="hint">${P.headcount(r)} players, ${P.totalMinutes(r)} minutes. Nothing to draw: it plays by the rules.</p></div>
    <section class="rules"><h2>Rules</h2><ul>${P.ruleText(r).map(x => html`<li>${x}</li>`)}</ul></section>
    <div class="field note"><label for="free-points">Coaching points</label><textarea id="free-points" rows="3" data-change="free-points">${p.points || ''}</textarea></div>
  </div>
  <div class="side">
    <details open id="d-setup"><summary>Players</summary>
      <div class="field"><span class="lab">Grids</span>${chips([['1', 'One'], ['2', 'Two sides']], r.sides, 'rule-sides')}</div>
      ${step(r, 'off', r.win === 'chase' ? 'Players per team' : `Offense ${each}`)}${step(r, 'def', r.win === 'chase' ? 'Players who press' : `Defense ${each}`)}${step(r, 'neu', `Neutral ${r.sides === 2 ? 'per side' : ''}`)}
      ${step(r, 'w', 'Grid width', ' yd')}${step(r, 'h', 'Grid length', ' yd')}</details>
    <details open id="d-rules"><summary>How it plays</summary>
      ${select('rule-win', 'When the defense wins it', wins, r.win, 'rule-set')}
      ${select('rule-spots', 'Offense plays', Object.entries(P.SPOTS), r.spots, 'rule-set')}
      ${select('rule-touch', 'Touches', [[0, 'Unlimited'], [1, 'One touch'], [2, 'Two touch'], [3, 'Three touch']], r.touch, 'rule-set')}
      ${select('rule-score', 'Scoring', [['passes', 'Passes in a row'], ...(r.win === 'keep' ? [['goals', 'Small goals']] : []), ['none', 'No scoring']], r.score, 'rule-set')}
      ${r.score === 'passes' ? step(r, 'need', 'Passes for a point') : ''}${r.sides === 2 && r.score !== 'none' ? step(r, 'bonus', 'Points for winning it and switching') : ''}</details>
    <details open id="d-time"><summary>Time</summary>${step(r, 'rounds', 'Rounds')}${step(r, 'mins', 'Minutes each')}${step(r, 'rest', 'Rest between')}</details>
    <details open id="d-own"><summary>Your own rules</summary><div class="field"><label for="rule-custom">One per line</label><textarea id="rule-custom" rows="3" data-change="rule-set" data-id="rule-custom" placeholder="Such as: weak foot only">${r.custom}</textarea></div><small>These show in the rules list. The animation can’t act them out.</small></details>
    ${tagPanel(s, p)}
  </div></div>`;
}
