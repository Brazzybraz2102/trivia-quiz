import * as L from './logic.js';
import { head, btn, tag, chips, empty, shareBtn, sharedTag } from './ui.js';
const { html, fmt, when, money, TODAY } = L;

const readCls = { Likely: 'ok', Borderline: 'warn', Unlikely: 'bad' };

export function recruiting(s, ui) {
  const grads = [...new Set(s.recruits.map(r => +r.grad))].sort();
  const grad = grads.includes(+ui.grad) ? +ui.grad : grads[0] || 2027;
  const list = s.recruits.filter(r => +r.grad === grad && (ui.rpos === 'All' || r.pos === ui.rpos));
  const needs = L.classNeeds(s.players, s.recruits, grad);
  return html`${head('Recruiting', 'Drag a card to move it, or open it to change the stage.', btn('Add recruit', 'recruit'))}
  <div class="tools">${chips(grads.map(g => [g, 'Class of ' + g]), grad, 'grad')}${chips([['All', 'All'], ...L.POS.map(p => [p, p])], ui.rpos, 'rpos')}</div>
  ${grad === 2027 ? html`<section class="needs"><h2>Replacing this year\u2019s seniors</h2><div>${needs.map(n => html`<p><b class="figure ${n.open ? 'late' : ''}">${n.open}</b><span>${n.pos} still needed<small>${n.leaving} leaving, ${n.coming} committed</small></span></p>`)}</div></section>` : ''}
  <div class="kan">${L.STAGES.map(st => { const c = list.filter(r => r.stage === st).sort((a, b) => b.rating - a.rating);
    return html`<section data-drop="${st}"><h2>${st} <small>${c.length}</small></h2>${c.map(r => html`<button type="button" class="card" draggable="true" data-act="recruit" data-id="${r.id}"><b>${r.name}</b><span>${r.pos}, ${r.club}</span><span>${r.rating} of 5 on the field${r.gpa ? `, ${Number(r.gpa).toFixed(1)} GPA` : ''}</span>${r.read !== 'Not sent' ? tag('Admission: ' + r.read.toLowerCase(), readCls[r.read]) : ''}${r.next && st !== 'Committed' ? html`<span class="step ${r.nextDate && r.nextDate < TODAY ? 'late' : ''}">${r.next}${r.nextDate ? ` (${when(r.nextDate)})` : ''}</span>` : ''}</button>`)}${c.length ? '' : html`<p class="quiet">None</p>`}</section>`; })}</div>`;
}

export function scouting(s, ui) {
  const os = s.opps.slice().sort((a, b) => (a.date || '9').localeCompare(b.date || '9'));
  const o = os.find(x => x.id === ui.opp) || os[0];
  const part = (t, v) => html`<section><h3>${t}</h3>${v ? html`<p class="pre">${v}</p>` : html`<p class="quiet">Not scouted yet.</p>`}</section>`;
  return html`${head('Scouting', 'One report per opponent, ready to share with the staff.', btn('Add opponent', 'opp'))}
  ${o ? html`<div class="tools">${chips(os.map(x => [x.id, x.name]), o.id, 'pick-opp')}</div>
  <article class="report"><div class="head"><div><h2>${o.name}</h2><p>${[o.date && fmt(o.date), o.shape && `plays ${o.shape}`, o.record && `record ${o.record}`].filter(Boolean).join(', ')}</p><small>${o.seen || 'No viewings logged'}</small>${sharedTag(o)}</div><div class="btns">${shareBtn('opps', o)}${btn('Edit report', 'opp', o.id, 'ghost')}</div></div>
  <div class="gameplan"><h3>Our game plan</h3>${o.plan ? html`<ul>${o.plan.split('\n').filter(Boolean).map(x => html`<li>${x}</li>`)}</ul>` : html`<p>Not written yet. Edit the report to add it.</p>`}</div>
  <div class="cols">${part('With the ball', o.ball)}${part('Without the ball', o.noball)}${part('Set pieces', o.sets)}${part('Players to know', o.keys)}</div></article>` : empty('No opponents yet', 'Add the next team you play.', 'opp', 'Add opponent')}`;
}

export const staff = s => html`${head('Staff', L.HOSTED ? 'What each person does. Who can sign in, and what they can open, is under People.' : 'What each person does and what they would be able to open. Logins come in a later version.', btn('Add staff member', 'staff'))}
  <table class="stack"><thead><tr><th>Name</th><th>Role</th><th>Can open</th><th>Responsible for</th></tr></thead><tbody>${s.staff.map(p => html`<tr><td><button type="button" class="link" data-act="staff" data-id="${p.id}">${p.name}</button></td><td>${p.role}</td><td>${p.access}</td><td>${p.duties}</td></tr>`)}</tbody></table>`;

export function contacts(s, ui) {
  const all = s.recruits.flatMap(r => r.log.map(l => ({ ...l, r }))).sort((a, b) => b.date.localeCompare(a.date));
  const types = [...new Set(all.map(l => l.type))];
  const list = all.filter(l => ui.ctype === 'All' || l.type === ui.ctype);
  return html`${head('Contact log', 'Every contact the staff has recorded. A record to check against the rules, not a compliance ruling.', btn('Log a contact', 'log'))}
  <div class="tools">${chips([['All', `All ${all.length}`], ...types.map(t => [t, `${t} ${all.filter(l => l.type === t).length}`])], ui.ctype, 'ctype')}</div>
  ${list.length ? html`<table class="stack"><thead><tr><th>Date</th><th>Recruit</th><th>Class</th><th>Contact</th><th>By</th><th>Notes</th></tr></thead><tbody>${list.map(l => html`<tr><td>${fmt(l.date)}</td><td><button type="button" class="link" data-act="recruit" data-id="${l.r.id}">${l.r.name}</button></td><td>${l.r.grad}</td><td>${l.type}</td><td>${l.by}</td><td>${l.text}</td></tr>`)}</tbody></table>` : html`<p class="quiet">No contacts of this type.</p>`}`;
}

export function aid(s) {
  const t = L.aidTotals(s.players), staying = s.players.filter(p => !['Sr', 'Gr'].includes(p.year));
  const coming = s.recruits.filter(r => r.stage === 'Committed' && +r.grad === 2027).length;
  const next = staying.length + coming, bar = (n, max) => html`<span class="bar"><i class="${n > max ? 'over' : ''}" style="width:${Math.min(100, max > 0 ? n / max * 100 : n && 100)}%"></i></span>`;
  return html`${head('Roster and aid', `Women\u2019s soccer rosters are capped at ${L.ROSTER_CAP} at Division I schools covered by the House settlement.`, btn('Change aid budget', 'aid-budget', '', 'ghost'))}
  <div class="cols meters"><section><h2>This season</h2><p><b class="figure">${s.players.length}</b> of ${L.ROSTER_CAP} roster spots</p>${bar(s.players.length, L.ROSTER_CAP)}</section>
  <section><h2>Fall 2027 so far</h2><p><b class="figure">${next}</b> of ${L.ROSTER_CAP} roster spots</p>${bar(next, L.ROSTER_CAP)}<small>${staying.length} returning, ${coming} committed</small></section>
  <section><h2>Athletic aid</h2><p><b class="figure ${t.full > s.aidBudget ? 'late' : ''}">${t.full.toFixed(2)}</b> of ${s.aidBudget} full scholarships</p>${bar(t.full, s.aidBudget)}<small>${t.onAid} players on aid</small></section></div>
  <table><thead><tr><th>Player</th><th>Position</th><th>Class</th><th>Aid</th></tr></thead><tbody>${s.players.slice().sort((a, b) => (b.aid || 0) - (a.aid || 0)).map(p => html`<tr><td>${p.name}</td><td>${p.pos}</td><td>${p.year}</td><td><input class="pct" id="aid-${p.id}" type="number" min="0" max="100" value="${p.aid || 0}" data-change="aid" data-id="${p.id}" aria-label="Aid percent for ${p.name}">%</td></tr>`)}</tbody></table>`;
}

export const travel = s => html`${head('Travel', 'Itinerary, travel party and cost for each trip.', btn('Add trip', 'trip'))}
  ${s.trips.length ? s.trips.slice().sort((a, b) => a.date.localeCompare(b.date)).map(t => html`<article class="report"><div class="head"><div><h2>${t.title}</h2><p>${fmt(t.date)}, leaves ${L.clock(t.leave)}</p></div><div class="btns">${btn('Travel party', 'party', t.id, 'ghost')}${btn('Edit trip', 'trip', t.id, 'ghost')}</div></div>
  <div class="cols"><section><h3>Itinerary</h3><p class="pre">${t.plan || 'Not written yet.'}</p></section><section><h3>Getting there</h3><p>${t.transport}</p><p>${t.hotel ? 'Hotel: ' + t.hotel : 'No hotel needed'}</p></section>
  <section><h3>Travel party</h3><p><b class="figure">${t.party.length}</b> players</p><p class="quiet">${t.party.map(id => s.players.find(p => p.id === id)?.num).filter(n => n != null).sort((a, b) => a - b).map(n => '#' + n).join(', ') || 'Nobody picked yet.'}</p></section>
  <section><h3>Budget</h3><p><b class="figure ${+t.spent > +t.budget ? 'late' : ''}">${money(t.spent)}</b> of ${money(t.budget)}</p></section></div></article>`) : empty('No trips yet', 'Add your next away match.', 'trip', 'Add trip')}`;
