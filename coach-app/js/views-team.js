import * as L from './logic.js';
import { head, btn, tag, chips, empty, shareBtn, sharedTag } from './ui.js';
import { library, tabs, picker } from './views-library.js';
import { thumb } from './views-board.js';
const { html, fmt, clock, when, TODAY } = L;

const player = (s, id) => s.players.find(p => p.id === id);
const last = (p, s) => L.shortName(p, s.players);
const place = p => (p.also ? `${p.pos}, ${p.also}` : p.pos);
const statusCls = { Available: 'ok', Limited: 'warn', Out: 'bad' };

export function pitch(s, editable, name = editable ? s.lineup.shape : s.lineup.primary) {
  const shape = L.SHAPES[name], all = s.lineup.slots[name];
  return html`<div class="pitch" ${editable ? '' : html`aria-label="Starting eleven"`}>
    <svg viewBox="0 0 68 88" preserveAspectRatio="none" aria-hidden="true"><g><rect x="2" y="2" width="64" height="84"/><path d="M2 44H66M14 2V15H54V2M24 2V7H44V2M14 86V73H54V86M24 86V81H44V86"/><circle cx="34" cy="44" r="8"/></g></svg>
    ${shape.map(([pos, x, y], i) => {
      const a = player(s, all[i][0]), b = player(s, all[i][1]);
      const body = html`<span class="shirt ${a ? statusCls[a.status] : 'none'}">${a ? a.num : '+'}</span><b>${a ? last(a, s) : pos}</b>${editable ? html`<small>${pos}${b ? html`, <span class="then">then </span>#${b.num}` : ''}</small>` : ''}`;
      return html`<${html`${editable ? 'button' : 'div'}`} class="spot" style="left:${x}%;top:${y}%" ${editable ? html`type="button" data-act="slot" data-id="${i}" aria-label="${pos}: ${a ? a.name : 'empty'}"` : ''}>${body}</${html`${editable ? 'button' : 'div'}`}>`;
    })}</div>`;
}
const squad = s => html`<div class="kit" aria-label="Squad by shirt number">${s.players.slice().sort((a, b) => a.num - b.num).map(p => html`<div><span class="shirt ${statusCls[p.status]}">${p.num}</span><small>${last(p, s)}</small></div>`)}</div>`;

export function home(s) {
  const ev = s.events.slice().sort(L.byTime);
  const next = ev.find(e => e.type === 'Match' && e.date >= TODAY && !e.result);
  const today = ev.filter(e => e.date === TODAY);
  const away = s.players.filter(p => p.status !== 'Available');
  const gear = L.has(s.level, 'gear') ? L.overdueGear(s.gear, TODAY) : [];
  const calls = L.has(s.level, 'recruiting') ? L.recruitsDue(s.recruits, TODAY) : [];
  const board = L.has(s.level, 'lineup');
  const n = next && L.daysTo(next.date);
  const yr = L.season(s.events), over = !next && yr.all.w + yr.all.l + yr.all.t > 0, sg = L.seniorGoals(s.players);
  const top = s.players.filter(p => +p.g > 0).sort((a, b) => b.g - a.g || b.a - a.a).slice(0, 6);
  const opp = next && L.has(s.level, 'scouting') && s.opps.find(o => o.date === next.date);
  return html`<section class="hero"><div class="next">
      <p>${fmt(TODAY, { weekday: 'long', month: 'long', day: 'numeric' })}</p>
      ${next ? html`<h1>${s.team} ${next.title}</h1><p class="big">${n === 0 ? 'Today' : n === 1 ? 'Tomorrow' : `In ${n} days`}, ${clock(next.start)}</p><p>${next.place}</p>` : over ? html`<h1>${s.team}</h1><p class="big">${L.wlt(yr.all)} overall${s.events.some(e => e.conf) ? `, ${L.wlt(yr.conf)} in conference` : ''}</p><p>${yr.all.gf} goals scored, ${yr.all.ga} allowed. No matches scheduled yet.</p>` : html`<h1>${s.team}</h1><p>No matches ahead. Add the next one to the schedule.</p>`}
      <p>${s.players.filter(p => p.status === 'Available').length} of ${s.players.length} players available</p>
      <div class="btns">${board ? html`<a class="button" href="#lineup">Set the lineup</a>` : html`<a class="button" href="#roster">Update availability</a>`}${opp ? html`<a class="button line" href="#scouting">Read the scouting report</a>` : html`<a class="button line" href="#schedule">See the schedule</a>`}</div>
    </div>${board ? pitch(s, false) : squad(s)}</section>
  ${over ? html`<div class="cols season"><section><h2>Home and away</h2><p><b class="figure">${L.wlt(yr.home)}</b> at home</p><p><b class="figure">${L.wlt(yr.away)}</b> on the road</p></section>
    ${sg.leaving ? html`<section><h2>Goals to replace</h2><p><b class="figure">${sg.leaving}</b> of ${sg.all} goals came from seniors</p><p>${s.players.filter(p => ['Sr', 'Gr'].includes(p.year)).length} seniors on the roster</p></section>` : ''}
    ${top.length ? html`<section><h2>Top scorers</h2>${top.map(p => html`<p class="score"><span>${p.name}${p.year === 'Sr' ? html`<small>Senior</small>` : ''}</span><i style="width:${p.g / top[0].g * 45}%"></i><b>${p.g}</b></p>`)}</section>` : ''}</div>` : ''}
  <div class="cols two">
    <section><h2>Today</h2>${today.length ? html`<ul class="rows">${today.map(e => html`<li><time>${clock(e.start)}</time><div><b>${e.title}</b><small>${e.type}${e.conf ? ', conference' : ''}${e.note ? `, ${e.note}` : ''}, ${e.place}</small></div></li>`)}</ul>` : html`<p class="quiet">Nothing scheduled today.</p>`}</section>
    <section><h2>Not fully available</h2>${away.length ? html`<ul class="rows">${away.map(p => html`<li>${tag(p.status, statusCls[p.status])}<div><b>${p.name}</b><small>${p.pos}${p.back ? html`, back ${fmt(p.back)}` : ''}</small></div></li>`)}</ul>` : html`<p class="quiet">Everyone is available.</p>`}</section>
    ${L.has(s.level, 'recruiting') ? html`<section><h2>Recruits to follow up</h2>${calls.length ? html`<ul class="rows">${calls.map(r => html`<li><time class="${r.nextDate < TODAY ? 'late' : ''}">${when(r.nextDate)}</time><div><button type="button" class="link" data-act="recruit" data-id="${r.id}">${r.name}</button><small>${r.next}</small></div></li>`)}</ul>` : html`<p class="quiet">No follow-ups due.</p>`}</section>` : ''}
    ${L.has(s.level, 'gear') ? html`<section><h2>Overdue equipment</h2>${gear.length ? html`<ul class="rows">${gear.map(g => html`<li><time class="late">${fmt(g.due, { month: 'short', day: 'numeric' })}</time><div><b>${g.item} ${g.tag}</b><small>${player(s, g.holder)?.name}</small></div>${btn('Return', 'gear-in', g.id, 'ghost')}</li>`)}</ul>` : html`<p class="quiet">Everything is back on time.</p>`}</section>` : ''}
  </div>`;
}

export function roster(s, ui) {
  const q = (ui.q || '').toLowerCase();
  const stats = s.players.some(p => p.gp != null);
  const list = s.players.filter(p => (ui.pos === 'All' || p.pos === ui.pos || p.also === ui.pos) && (p.name + ' ' + p.num).toLowerCase().includes(q)).sort((a, b) => a.num - b.num);
  return html`${head('Roster', `${s.players.length} players. Change availability here and it updates everywhere.`, btn('Add player', 'player'))}
  <div class="tools"><input id="q" type="search" placeholder="Find by name or number" aria-label="Find a player" value="${ui.q || ''}">${chips([['All', 'All'], ...L.POS.map(p => [p, p])], ui.pos, 'pos')}</div>
  ${list.length ? html`<table class="stack squad"><thead><tr><th>No.</th><th>Player</th><th>Position</th><th>Class</th><th>Availability</th>${stats ? html`<th>Played, started</th><th>Goals</th><th>Assists</th>` : html`<th>Attendance</th>`}</tr></thead><tbody>${list.map(p => {
    const a = L.attendance(p.id, s.events);
    return html`<tr><td class="num">${p.num}</td><td><button type="button" class="link" data-act="player" data-id="${p.id}">${p.name}</button><small class="brief">${place(p)}, ${p.year}${stats ? `, ${p.gp || 0} played, ${p.g || 0} G, ${p.a || 0} A` : a === null ? '' : `, ${a}% attendance`}</small>${p.town ? html`<small>${p.town}</small>` : ''}${p.note ? html`<small>${p.note}</small>` : ''}${p.private ? html`<small><b>Head coach only:</b> ${p.private}</small>` : ''}</td><td>${place(p)}</td><td>${p.year}</td>
    <td><select class="st ${statusCls[p.status]}" id="st-${p.id}" data-change="status" data-id="${p.id}" aria-label="Availability for ${p.name}">${['Available', 'Limited', 'Out'].map(o => html`<option ${o === p.status ? html`selected` : ''}>${o}</option>`)}</select>${p.status !== 'Available' && p.back ? html`<small>Back ${fmt(p.back)}</small>` : ''}</td>${stats ? html`<td>${p.gp || 0}, ${p.gs || 0}</td><td>${p.gaa != null ? '' : p.g || 0}${p.gaa != null ? `${p.gaa} against avg` : ''}</td><td>${p.gaa != null ? `${p.sv} saves` : p.a || 0}</td>` : html`<td>${a === null ? 'None yet' : a + '%'}</td>`}</tr>`;
  })}</tbody></table>` : s.players.length ? html`<p class="quiet">No player matches. Clear the search or pick another position.</p>` : empty('No players yet', 'Add your first player to start the roster.', 'player', 'Add player')}`;
}

export function schedule(s, ui) {
  ui.past ??= s.events.some(e => e.date >= TODAY) ? '' : '1';
  const list = s.events.filter(e => (ui.past ? e.date < TODAY : e.date >= TODAY) && (ui.type === 'All' || e.type === ui.type)).sort(L.byTime);
  if (ui.past) list.reverse();
  const days = [...new Set(list.map(e => e.date))];
  return html`${head('Schedule', 'Matches, practices, lifts and meetings.', btn('Add event', 'event'))}
  <div class="tools">${chips([['', 'Coming up'], ['1', 'Past']], ui.past, 'past')}${chips(['All', 'Match', 'Practice', 'Lift', 'Meeting'].map(t => [t, t === 'All' ? 'All types' : t]), ui.type, 'type')}</div>
  ${days.length ? html`<div class="days">${days.map(d => html`<section class="${d === TODAY ? 'today' : ''}"><h2>${when(d)}${Math.abs(L.daysTo(d)) < 2 ? html`<small>${fmt(d)}</small>` : ''}</h2><ul class="rows">${list.filter(e => e.date === d).map(e => {
    const v = Object.values(e.att || {}), here = v.filter(x => x === 'Present' || x === 'Late').length;
    return html`<li class="${e.type === 'Match' ? 'match' : ''}"><time>${clock(e.start)}</time><div><button type="button" class="link" data-act="event" data-id="${e.id}">${e.title}</button><small>${e.type}${e.conf ? ', conference' : ''}${e.note ? `, ${e.note}` : ''}, ${e.place}${e.end ? `, until ${clock(e.end)}` : ''}</small></div>${e.result ? html`<b class="res">${e.result}</b>` : ''}${e.date <= TODAY && (v.length || !e.result) ? btn(v.length ? `${here} of ${v.length} there` : 'Take attendance', 'attend', e.id, 'ghost') : ''}</li>`;
  })}</ul></section>`)}</div>` : html`<p class="quiet">Nothing here. Add an event or change the filter.</p>`}`;
}

export function lineup(s) {
  const used = new Set(L.slots(s).map(x => x[0])), depth = new Set(L.slots(s).flat());
  const issues = L.slots(s).map((x, i) => [L.SHAPES[s.lineup.shape][i][0], player(s, x[0]), player(s, x[1])]);
  const gaps = issues.filter(([, a, b]) => !a || a.status === 'Out' || !b || b.status === 'Out');
  const rest = s.players.filter(p => !used.has(p.id));
  return html`${head('Lineup', 'Tap a position to choose the starter and the backup. Each formation keeps its own eleven.', chips(Object.keys(L.SHAPES).sort((a, b) => (b === s.lineup.primary) - (a === s.lineup.primary)).map(k => [k, k === s.lineup.primary ? `${k}, primary` : k]), s.lineup.shape, 'shape'))}
  ${s.lineup.guess ? html`<div class="notice">This lineup is a guess from last season\u2019s starts. Check each position.${btn('It\u2019s right now', 'lineup-ok', '', 'line')}</div>` : ''}${L.HOSTED?.staff ? html`<div class="btns sharing">${shareBtn('lineup', s.lineup)}${sharedTag(s.lineup)}</div>` : ''}
  <div class="board">${pitch(s, true)}<div>
    ${s.lineup.shape !== s.lineup.primary ? html`<div class="setp">${btn(`Make ${s.lineup.shape} our primary`, 'primary', '', 'ghost')}<small>Your primary shows on the Today screen.</small></div>` : ''}
    <h2>Needs a decision</h2>${gaps.length ? html`<ul class="rows">${gaps.map(([pos, a, b]) => html`<li><b class="pos">${pos}</b><div>${!a ? 'No starter' : a.status === 'Out' ? `${a.name} is out` : !b ? `No backup for ${a.name}` : `Backup ${b.name} is out`}</div></li>`)}</ul>` : html`<p class="quiet">Every position has an available starter and backup.</p>`}
    <h2>Bench</h2><div class="kit left">${rest.map(p => html`<div class="${depth.has(p.id) ? '' : 'dim'}"><span class="shirt ${statusCls[p.status]}">${p.num}</span><small>${last(p, s)}</small></div>`)}</div><p class="quiet">Faded shirts aren\u2019t in the depth chart yet.</p></div></div>`;
}

export function practice(s, ui) {
  if (ui.tab && ui.tab !== 'sessions') return library(s, ui);
  const pl = s.plans.find(p => p.id === ui.plan) || s.plans[0];
  const total = pl && L.minutes(pl), over = pl && total - (+pl.target || 0);
  return html`${head('Practice plans', 'Fill a session from your drills and see where the time goes.', btn('New plan', 'plan'))}${tabs('sessions')}
  ${pl ? html`<div class="tools">${chips(s.plans.slice().sort((a, b) => a.date.localeCompare(b.date)).map(p => [p.id, `${fmt(p.date)}: ${p.title}`]), pl.id, 'pick-plan')}</div>
  <section class="plan"><div class="head"><div><h2>${pl.title}</h2><p>${pl.focus}</p>${sharedTag(pl)}</div><div class="btns">${shareBtn('plans', pl)}${btn('Copy plan', 'dup-plan', pl.id, 'ghost')}${btn('Edit details', 'plan', pl.id, 'ghost')}</div></div>
  <p><b class="figure">${total}</b> of ${pl.target} minutes planned${over > 0 ? html`. <b class="late">${over} over</b>` : over < 0 ? `. ${-over} left` : ''}</p>
  <ol class="blocks">${pl.blocks.map((b, i) => html`<li><span class="min" style="--h:${Math.max(48, b.min * 3.2)}px"><b>${b.min}</b> min</span><div><button type="button" class="link" data-act="block" data-id="${i}">${b.name}</button><small>${b.note}</small></div>${(d => (d ? html`<button type="button" class="mini-play" data-act="open-play" data-id="${d.id}" aria-label="Open the play ${d.name}">${thumb(s, d)}</button>` : btn('Save to drills', 'keep-block', i, 'ghost')))(s.boards.find(x => x.id === b.play))}<span class="btns"><button type="button" class="ghost" data-act="up" data-id="${i}" aria-label="Move ${b.name} up" ${i ? '' : html`disabled`}>Up</button><button type="button" class="ghost" data-act="down" data-id="${i}" aria-label="Move ${b.name} down" ${i < pl.blocks.length - 1 ? '' : html`disabled`}>Down</button></span></li>`)}</ol>${ui.picking ? picker(s, ui, pl) : html`<div class="btns">${btn('Add drills', 'pick-open')}${btn('Add a plain block', 'block', '', 'ghost')}</div>`}</section>`
  : empty('No practice plans', 'Start with the next session on your schedule.', 'plan', 'New plan')}`;
}

export function gear(s, ui) {
  const late = new Set(L.overdueGear(s.gear, TODAY).map(g => g.id));
  const f = { All: () => true, Out: g => g.holder, In: g => !g.holder, Overdue: g => late.has(g.id), Repair: g => g.cond === 'Repair' }[ui.gear];
  const list = s.gear.filter(f).sort((a, b) => late.has(b.id) - late.has(a.id) || a.item.localeCompare(b.item));
  return html`${head('Equipment', `${s.gear.filter(g => g.holder).length} of ${s.gear.length} items are checked out. ${late.size} overdue.`, btn('Add item', 'gear'))}
  <div class="tools">${chips([['All', 'All'], ['Out', 'Checked out'], ['In', 'On the shelf'], ['Overdue', 'Overdue'], ['Repair', 'Needs repair']], ui.gear, 'gear-f')}</div>
  ${list.length ? html`<table class="stack"><thead><tr><th>Item</th><th>Tag</th><th>Size</th><th>Condition</th><th>With</th><th>Due</th><th></th></tr></thead><tbody>${list.map(g => html`<tr><td><button type="button" class="link" data-act="gear" data-id="${g.id}">${g.item}</button></td><td>${g.tag}</td><td>${g.size}</td><td>${g.cond === 'Good' ? g.cond : tag(g.cond, g.cond === 'Repair' ? 'bad' : 'warn')}</td><td>${player(s, g.holder)?.name || 'On the shelf'}</td><td class="${late.has(g.id) ? 'late' : ''}">${g.due ? fmt(g.due, { month: 'short', day: 'numeric' }) : ''}</td><td>${g.holder ? btn('Return', 'gear-in', g.id, 'ghost') : g.cond === 'Repair' ? '' : btn('Check out', 'gear-out', g.id, 'ghost')}</td></tr>`)}</tbody></table>` : html`<p class="quiet">No equipment matches this filter.</p>`}`;
}
