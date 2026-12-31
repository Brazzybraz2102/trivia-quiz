// What players and parents see. The server only sends what they may have; these screens show it, with nothing to change.
import * as L from './logic.js';
import * as T from './tactics.js';
import * as P from './freeplay.js';
import { field } from './board.js';
import { who, thumb } from './views-board.js';
import { pitch } from './views-team.js';
import { head, btn, tag, chips } from './ui.js';
const { html, raw, fmt, clock, when, TODAY, HOSTED: H } = L;

const parent = () => H.role === 'parent';
const mine = s => s.players.filter(p => H.pids.includes(p.id));
export const modules = s => (parent() && !H.pids.length ? [{ id: 'home', name: 'Today' }] : [{ id: 'home', name: 'Today' }, { id: 'schedule', name: parent() ? 'Matches' : 'Schedule' }, { id: 'roster', name: 'Roster' },
  ...(parent() ? [] : [{ id: 'practice', name: 'Practice' }, ...(s.lineup.shared ? [{ id: 'lineup', name: 'Lineup' }] : []), ...(s.opps.length ? [{ id: 'scouting', name: 'Game plans' }] : []), { id: 'mine', name: 'Yours' }])]);

const rows = list => html`<ul class="rows">${list.map(e => html`<li class="${e.type === 'Match' ? 'match' : ''}"><time>${fmt(e.date, { month: 'short', day: 'numeric' })}</time><div><b>${e.title}</b><small>${[e.type, e.start && clock(e.start), e.place].filter(Boolean).join(', ')}</small></div>${e.result ? html`<b class="res">${e.result}</b>` : ''}</li>`)}</ul>`;

function home(s) {
  if (parent() && !H.pids.length) return html`${head(s.team, 'You\u2019re signed in.')}<div class="empty"><h3>Waiting for your player</h3><p>They need to open Touchline and approve you, under Yours. After that you\u2019ll see matches, trips and announcements here.</p></div>`;
  const ahead = s.events.filter(e => e.date >= TODAY).sort(L.byTime), next = ahead.find(e => e.type === 'Match'), asks = (H.me.team.family || []).filter(f => !f.ok), trips = s.trips.filter(t => t.date >= TODAY);
  return html`${head(s.team, fmt(TODAY, { weekday: 'long', month: 'long', day: 'numeric' }))}
  ${!H.preview && asks.length ? html`<div class="notice">${asks.map(f => f.name).join(' and ')} asked to follow you as a parent. <a href="#mine">Decide</a></div>` : ''}
  ${s.posts.length ? html`<section class="sect"><h2>Announcements</h2>${s.posts.slice().reverse().map(p => html`<article><h3>${p.title}</h3><p class="pre">${p.text}</p><small>${p.by || ''} ${fmt(p.at)}</small></article>`)}</section>` : ''}
  <div class="cols two"><section><h2>Next match</h2>${next ? html`<p><b class="figure">${when(next.date)}</b></p><p>${next.title}, ${clock(next.start)}</p><p class="quiet">${next.place}</p>` : html`<p class="quiet">None on the schedule yet.</p>`}</section>
  <section><h2>${parent() ? 'Matches ahead' : 'Coming up'}</h2>${ahead.length ? rows(ahead.slice(0, 5)) : html`<p class="quiet">Nothing yet.</p>`}</section>
  ${trips.length ? html`<section><h2>Trips</h2>${tripRows(trips)}</section>` : ''}</div>`;
}
const tripRows = ts => html`<ul class="rows">${ts.map(t => html`<li><time>${fmt(t.date, { month: 'short', day: 'numeric' })}</time><div><b>${t.title}</b><small>${[t.leave && `leaves ${clock(t.leave)}`, t.back && `back ${clock(t.back)}`, t.transport, t.hotel && `hotel: ${t.hotel}`].filter(Boolean).join(', ')}</small>${t.plan ? html`<p class="pre">${t.plan}</p>` : ''}</div></li>`)}</ul>`;

function schedule(s, ui) {
  ui.past ??= s.events.some(e => e.date >= TODAY) ? '' : '1';
  const list = s.events.filter(e => (ui.past ? e.date < TODAY : e.date >= TODAY)).sort(L.byTime); if (ui.past) list.reverse();
  return html`${head(parent() ? 'Matches' : 'Schedule', '')}<div class="tools">${chips([['', 'Coming up'], ['1', 'Past']], ui.past, 'past')}</div>${list.length ? rows(list) : html`<p class="quiet">Nothing here yet.</p>`}`;
}
function roster(s) {
  const stats = s.players.some(p => p.gp != null);
  return html`${head('Roster', `${s.players.length} players`)}<table class="stack"><thead><tr><th>No.</th><th>Player</th><th>Position</th><th>Class</th>${stats ? html`<th>Played</th><th>Goals</th><th>Assists</th>` : ''}</tr></thead><tbody>${s.players.slice().sort((a, b) => a.num - b.num).map(p => html`<tr><td class="num">${p.num}</td><td><b>${p.name}</b></td><td>${p.pos}${p.also ? `, ${p.also}` : ''}</td><td>${p.year}</td>${stats ? html`<td>${p.gp || 0}</td><td>${p.g || 0}</td><td>${p.a || 0}</td>` : ''}</tr>`)}</tbody></table>`;
}

function practice(s, ui) {
  const b = s.boards.find(x => x.id === ui.play), pl = s.plans.find(x => x.id === ui.plan);
  if (b) return drawing(s, ui, b, pl);
  if (pl) return html`<button type="button" class="link" data-act="close-plan">All sessions</button>${head(pl.title, `${fmt(pl.date)}, ${L.minutes(pl)} minutes. ${pl.focus || ''}`)}
    <ol class="blocks">${pl.blocks.map(x => { const d = s.boards.find(y => y.id === x.play); return html`<li><span class="min" style="--h:${Math.max(48, x.min * 3.2)}px"><b>${x.min}</b> min</span><div><b>${x.name}</b><small>${x.note}</small></div>${d ? html`<button type="button" class="mini-play" data-act="open-shared" data-id="${d.id}" aria-label="Open ${d.name}">${thumb(s, d)}</button>` : ''}</li>`; })}</ol>`;
  const plans = s.plans.slice().sort((a, c) => c.date.localeCompare(a.date)), boards = s.boards.filter(x => x.shared);
  return html`${head('Practice', 'Sessions and drawings your coaches have shared.')}
    <section class="sect"><h2>Sessions</h2>${plans.length ? html`<ul class="rows">${plans.map(p => html`<li><time>${fmt(p.date, { month: 'short', day: 'numeric' })}</time><div><button type="button" class="link" data-act="open-plan" data-id="${p.id}">${p.title}</button><small>${p.focus}</small></div></li>`)}</ul>` : html`<p class="quiet">Nothing shared yet.</p>`}</section>
    ${boards.length ? html`<h2>Drills, plays and set pieces</h2><div class="gallery">${boards.map(x => html`<button type="button" class="playcard" data-act="open-shared" data-id="${x.id}">${thumb(s, x)}<b>${x.name}</b></button>`)}</div>` : ''}`;
}
function drawing(s, ui, p, pl) {
  const i = ui.step = Math.min(ui.step || 0, p.frames.length - 1), st = T.resolve(p), free = p.kind === 'free', w = who(s, p), speed = chips([['0.6', 'Slow'], ['1', 'Normal'], ['1.7', 'Fast']], ui.speed || '1', 'speed');
  const jobs = p.extra.filter(e => e.job || e.pid);
  return html`<button type="button" class="link" data-act="close-play">${pl ? pl.title : 'Practice'}</button>${head(p.name, p.points || '')}
  <div class="editor"><div class="stage">${raw(field(p, st, i, { id: free ? 'free' : 'board', who: w, runSolid: s.runSolid, lines: free ? false : undefined }))}
    ${free ? html`<div class="controls"><button type="button" class="primary" id="play" data-act="run-free">Run the drill</button>${speed}</div><div class="tally" id="score"><p id="hint">${P.headcount(p.rules)} players, ${P.totalMinutes(p.rules)} minutes</p></div>`
    : html`<div class="controls"><button type="button" class="primary" id="play" data-act="play" ${p.frames.length < 2 ? html`disabled` : ''}>Play</button><div class="chips" role="group" aria-label="Steps">${p.frames.map((_, k) => html`<button type="button" data-act="step" data-id="${k}" aria-pressed="${k === i}" aria-label="Step ${k + 1}">${k + 1}</button>`)}</div></div><p class="hint" id="hint">${p.frames[i].note || `Step ${i + 1}`}</p><div class="controls">${speed}</div>`}</div>
  <div class="side">${free ? html`<section class="rules"><h2>Rules</h2><ul>${P.ruleText(p.rules).map(x => html`<li>${x}</li>`)}</ul></section>` : ''}
    ${jobs.length ? html`<section><h2>Jobs</h2><ul class="rows">${jobs.map(e => { const x = s.players.find(y => y.id === e.pid); return html`<li>${x && H.pids.includes(x.id) ? tag('You', 'ok') : ''}<div><b>${x ? `${x.num} ${x.name}` : `Spot ${e.n}`}</b><small>${e.job || ''}</small></div></li>`; })}</ul></section>` : ''}</div></div>`;
}
const lineup = s => html`${head('Lineup', s.lineup.shape)}<div class="board">${pitch(s, false, s.lineup.shape)}</div>`;
function scouting(s, ui) {
  const o = s.opps.find(x => x.id === ui.opp) || s.opps[0]; if (!o) return html`${head('Game plans', 'Nothing shared yet.')}`;
  const part = (t, v) => (v ? html`<section><h3>${t}</h3><p class="pre">${v}</p></section>` : '');
  return html`${head('Game plans', 'Reports your coaches have shared.')}<div class="tools">${chips(s.opps.map(x => [x.id, x.name]), o.id, 'pick-opp')}</div><article class="report"><h2>${o.name}</h2><p>${[o.date && fmt(o.date), o.shape && `plays ${o.shape}`].filter(Boolean).join(', ')}</p>${o.plan ? html`<div class="gameplan"><h3>Our game plan</h3><ul>${o.plan.split('\n').filter(Boolean).map(x => html`<li>${x}</li>`)}</ul></div>` : ''}<div class="cols">${part('With the ball', o.ball)}${part('Without the ball', o.noball)}${part('Set pieces', o.sets)}${part('Players to know', o.keys)}</div></article>`;
}
function own(s) {
  const p = mine(s)[0]; if (!p) return head('Yours', 'You\u2019re not linked to the roster yet.');
  const a = L.attendance(p.id, s.events), fam = H.me.team.family || [];
  return html`${head(p.name, `Number ${p.num}, ${p.pos}`)}<div class="stats2"><p><b class="figure">${p.status || 'Available'}</b><small>Availability, set by your coaches</small></p><p><b class="figure">${a == null ? 'None yet' : `${a}%`}</b><small>Attendance</small></p></div>
  <section class="sect"><h2>Equipment you have</h2>${s.gear.length ? html`<ul class="rows">${s.gear.map(g => html`<li><div><b>${g.item} ${g.tag}</b><small>${g.due ? `Due back ${fmt(g.due)}` : ''}</small></div></li>`)}</ul>` : html`<p class="quiet">Nothing checked out.</p>`}</section>
  ${s.trips.length ? html`<section class="sect"><h2>Your trips</h2>${tripRows(s.trips)}</section>` : ''}
  ${H.preview ? '' : html`<section class="sect"><h2>Parents</h2><p>A parent you approve sees matches, trip times, the roster and announcements for parents. They never see your attendance, availability or coaching notes. You can end it any time.</p>${fam.length ? html`<ul class="rows">${fam.map(f => html`<li><div><b>${f.name}</b><small>${f.ok ? 'Approved' : 'Waiting for you'}</small></div>${btn(f.ok ? 'End access' : 'Approve', 'family', f.user, f.ok ? 'ghost' : 'primary')}</li>`)}</ul>` : html`<p class="quiet">Nobody has asked.</p>`}</section>`}`;
}
export const views = { home, schedule, roster, practice, lineup, scouting, mine: own };
