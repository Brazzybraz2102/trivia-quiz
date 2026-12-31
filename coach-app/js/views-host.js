// Screens that only exist on a server: people, announcements, data and seasons, teams, and your own account.
import * as L from './logic.js';
import { head, btn, tag, empty, openForm, closeDialog, toast, chips } from './ui.js';
import { flatten } from './sync.js';
const { html, HOSTED: H, fmt } = L;

const ROLE = { superadmin: 'Superadmin', admin: 'Head coach', assistant: 'Assistant coach', player: 'Player', parent: 'Parent' };
const AREA = { recruiting: 'Recruiting', scouting: 'Scouting', practice: 'Practice plans', lineup: 'Lineup', gear: 'Equipment', travel: 'Travel' };
const TO = { players: 'Players', parents: 'Parents', everyone: 'Players and parents', staff: 'Coaches only' };
const day = t => (t ? new Date(t * 1000).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) : 'Never');
const time = t => new Date(t * 1000).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
let redraw = () => {};
/** Something the server has to be asked for. Shows a waiting line first, then redraws. */
function ask(ui, name, query = { team: H.me.team.id }) {
  const got = ui.got ??= {};
  if (!(name in got)) { got[name] = null; H.api(name, null, query).then(r => { got[name] = r; redraw(); }, x => { got[name] = { error: x.message }; redraw(); }); }
  return got[name];
}
const wait = r => html`<p class="quiet">${r?.error || 'Loading'}</p>`;
const pname = (s, id) => s.players.find(p => p.id === id)?.name || 'Not on the roster';

const TABLE = [['Roster, schedule, practice, equipment, travel', 'Change', 'Change', 'See'], ['Lineup, game plans, drills and sessions', 'Change', 'Change', 'See what you share'], ['Coaching notes on players', 'Change', 'Change', 'No'], ['Head coach only notes, financial aid', 'Change', 'No', 'No'], ['Recruiting', 'Change', 'See, log contacts', 'No'], ['Adding and removing people', 'Yes', 'No', 'No']];

function people(s, ui) {
  const r = ask(ui, 'people'), top = head('People', 'Who can sign in to this team, and what they can open.', H.readonly ? '' : btn('Add a person', 'invite'));
  if (!r?.people) return html`${top}${wait(r)}`;
  const below = p => !p.super && (H.super || ['assistant', 'player', 'parent'].includes(p.role)) && p.id !== H.me.id;
  return html`${top}
  ${r.waiting.length ? html`<section class="sect"><h2>Invited, not joined yet</h2><ul class="rows">${r.waiting.map(w => html`<li><div><b>${w.name}</b><small>${ROLE[w.role]}, ${w.email}, link works until ${day(w.expires)}</small></div>${btn('Cancel', 'invite-cancel', w.id, 'ghost')}</li>`)}</ul></section>` : ''}
  ${r.people.length ? html`<table class="stack member"><thead><tr><th>Name</th><th>Access</th><th>Last here</th><th></th></tr></thead><tbody>${r.people.map(p => html`<tr><td><b>${p.name}</b><small>${p.email}</small></td>
    <td>${ROLE[p.role]}${p.stopped ? html` ${tag('Off', 'bad')}` : ''}${p.role === 'player' ? html`<small>${pname(s, p.pid)}</small>` : ''}${p.family.map(f => html`<small>${pname(s, f.pid)}: ${f.ok ? 'approved' : 'waiting for the player to approve'}</small>`)}${p.off.length ? html`<small>Can\u2019t open ${p.off.map(a => AREA[a]).join(', ')}</small>` : ''}</td>
    <td>${day(p.seen)}</td><td>${below(p) ? html`<div class="btns">${btn('Change', 'person', p.id, 'ghost')}</div>` : ''}</td></tr>`)}</tbody></table>` : empty('Nobody has joined yet', 'Add your assistants first, then players, then parents.', 'invite', 'Add a person')}
  <section class="sect"><h2>See what they see</h2><p>Open the app as a player or a parent, using the real rules.</p><div class="btns">${btn('View as a player', 'preview', 'player', 'ghost')}${btn('View as a parent', 'preview', 'parent', 'ghost')}</div></section>
  <section class="access"><h2>What each level can do</h2><table><thead><tr><th></th><th>Head coach</th><th>Assistant</th><th>Player</th></tr></thead><tbody>${TABLE.map(([a, ...x]) => html`<tr><td>${a}</td>${x.map(v => html`<td>${v}</td>`)}</tr>`)}</tbody></table><p class="quiet">Players see their own availability, attendance, equipment and trips, not other people\u2019s. Parents see matches, the roster\u2019s names and numbers, statistics, trip times and announcements for parents, once their player approves.</p></section>
  ${activity(ui)}`;
}
function activity(ui) {
  const r = ask(ui, 'log');
  const q = (ui.logq || '').toLowerCase(), list = (r?.log || []).filter(x => `${x.who} ${x.what}`.toLowerCase().includes(q));
  return html`<section class="sect"><h2>Activity</h2>${r?.log ? html`<div class="field"><label for="logq">Find</label><input id="logq" data-change="log-find" value="${ui.logq || ''}"></div><ul class="rows">${list.slice(0, 60).map(x => html`<li><div><b>${x.what}</b><small>${x.who}, ${time(x.at)}</small></div></li>`)}</ul>` : wait(r)}</section>`;
}

const posts = s => html`${head('Announcements', 'Players and parents see these when they open Touchline. It doesn\u2019t send email or texts.', btn('New announcement', 'post'))}
  ${s.posts.length ? html`<ul class="rows">${s.posts.slice().reverse().map(p => html`<li><div><button type="button" class="link" data-act="post" data-id="${p.id}">${p.title}</button><small>${TO[p.to]}, ${p.by || ''} ${fmt(p.at)}</small><p class="pre">${p.text}</p></div></li>`)}</ul>` : empty('No announcements yet', 'Tell the team something they need to know.', 'post', 'New announcement')}`;

function data(s) {
  const ex = [...s.boards, ...s.plans].filter(x => x.example).length, now = H.me.team.seasons.find(x => x.id === H.me.team.season);
  return html`${head('Data and seasons', `The current season is ${now.name}.`)}
  ${H.readonly ? '' : html`<section class="sect filebox"><h2>Bring in a season</h2><p>Choose a Touchline season file. You\u2019ll see what it would change before anything is saved, and you can undo it.</p><label for="import-file">Season file</label><input type="file" id="import-file" accept=".json,application/json" data-change="import-file"></section>
  <section class="sect"><h2>Examples</h2><p>${ex ? `${ex} examples are in your library and sessions.` : 'Nine example drawings and one session, to show how things work.'}</p>${ex ? btn('Delete all the examples', 'examples-out', '', 'ghost danger') : btn('Add the examples', 'examples-in', '', 'ghost')}</section>
  <section class="sect"><h2>Start a new season</h2><p>Keeps ${now.name} as it is, to look back on. The roster moves up a class, and your drills, plays, set pieces, opponents, recruits and equipment come along. The schedule, sessions, statistics and trips start empty.</p>${btn('Start a new season', 'season-new', '', 'ghost')}</section>`}
  <section class="sect"><h2>Keep a copy</h2><p>Every season of this team in one file. It holds private notes, so store it carefully.</p>${btn('Download everything', 'export', '', 'ghost')}</section>
  ${H.me.team.seasons.length > 1 ? html`<section class="sect"><h2>Finished seasons</h2><p>Choose a season at the top of the screen to look at it.</p><ul class="rows">${H.me.team.seasons.filter(x => x.id !== now.id).map(x => html`<li><div><b>${x.name}</b></div>${btn('Delete', 'season-del', x.id, 'ghost danger')}</li>`)}</ul></section>` : ''}`;
}

function teams(s, ui) {
  const r = ask(ui, 'usage', {}), weeks = [...new Set((r?.usage || []).map(x => x.week))].slice(0, 8), week = weeks.includes(ui.week) ? ui.week : weeks[0], rows = (r?.usage || []).filter(x => x.week === week), screens = [...new Set(rows.map(x => x.screen))];
  return html`${head('Teams', 'Only you can see this. Opening a team\u2019s records is written in its activity.', btn('Make a team', 'team-new'))}
  <table class="stack"><thead><tr><th>Team</th><th>Level</th><th></th></tr></thead><tbody>${H.me.teams.map(t => html`<tr><td><b>${t.name}</b></td><td>${L.LEVELS.find(l => l.id === t.level).name}</td><td><div class="btns">${t.id === H.me.team.id ? tag('Open now', 'ok') : btn('Open', 'team-open', t.id, 'ghost')}${btn('Change level', 'team-level', t.id, 'ghost')}${btn('Delete', 'team-del', t.id, 'ghost danger')}</div></td></tr>`)}</tbody></table>
  <section><h2>What gets used</h2><p class="quiet">How often each screen was opened, by level, across every team. No names.</p>${!r?.usage ? wait(r) : rows.length ? html`<div class="tools">${chips(weeks.map(w => [w, `Week ${w.slice(-2)}, ${w.slice(0, 4)}`]), week, 'week')}</div><table><thead><tr><th>Screen</th>${['admin', 'assistant', 'player', 'parent'].map(x => html`<th>${ROLE[x]}</th>`)}</tr></thead><tbody>${screens.map(x => html`<tr><td>${x[0].toUpperCase() + x.slice(1)}</td>${['admin', 'assistant', 'player', 'parent'].map(l => html`<td>${rows.find(y => y.screen === x && y.role === l)?.n || 0}</td>`)}</tr>`)}</tbody></table>` : html`<p class="quiet">Nothing yet.</p>`}</section>`;
}

export const account = () => html`${head('Your account', `${H.me.name}, ${H.me.email}. ${ROLE[H.role]} for ${H.me.team.name}.`, btn('Sign out', 'sign-out', '', 'ghost'))}
  <section class="sect"><h2>Password</h2>${btn('Change your password', 'password', '', 'ghost')}</section>
  <section class="sect"><h2>Two-step sign-in</h2><p>${H.me.twoStep ? `On. ${H.me.codesLeft} recovery codes left.` : 'Off. A code from your phone keeps others out even if they learn your password.'}</p>${btn(H.me.twoStep ? 'Set it up again' : 'Turn it on', 'two-step', '', 'ghost')}</section>
  <section class="sect"><h2>Signed in on</h2><ul class="rows">${H.me.devices.map(d => html`<li><div><b>${d.device}</b><small>${d.here ? 'This device' : `Last used ${time(d.seen)}`}</small></div></li>`)}</ul>${H.me.devices.length > 1 ? btn('Sign out everywhere else', 'devices-out', '', 'ghost') : ''}</section>`;
export const views = { people, posts, data, teams, account };

/** Hand over a one-time link. Touchline doesn't send email. */
function handOver(title, path, to, line) {
  const url = location.origin + path, form = openForm({ title, fields: [], locked: true, extra: html`<div class="linkbox"><p>${line}</p><label for="onelink">Link</label><textarea id="onelink" rows="3" readonly>${url}</textarea><div class="btns"><button type="button" class="primary" id="copylink">Copy the link</button><a class="button ghost" href="mailto:${encodeURIComponent(to)}?subject=${encodeURIComponent('Your Touchline link')}&body=${encodeURIComponent(`Open this link to get into Touchline. It works once, so please don't forward it.\n\n${url}`)}">Write an email</a></div></div>` });
  form.querySelector('#copylink').onclick = async () => { const box = form.querySelector('#onelink'); try { await navigator.clipboard.writeText(url); toast('Copied. Send it only to them.'); } catch { box.focus(); box.select(); } };
}
/** A form whose answer comes from the server: it stays open, with the reason, when the server says no. */
function serverForm(o, run) {
  const form = openForm({ locked: false, ...o, save: () => {} }), own = form.onsubmit;
  form.onsubmit = e => {
    const values = {}; let ok = false; o.fields.forEach(f => { const el = form.elements[f.k]; values[f.k] = f.type === 'check' ? el.checked : el.value.trim(); });
    e.preventDefault(); const d = form.closest('dialog'), shut = d.close; d.close = () => { ok = true; }; own.call(form, e); d.close = shut; delete d.close;
    if (!ok) return;
    const go = form.querySelector('footer .primary'); go.disabled = true;
    run(values).then(v => { if (v !== 'open') closeDialog(); }, x => { d.querySelector('.err').textContent = x.message; go.disabled = false; });
  };
  return form;
}

/** What the buttons on these screens do. c gives the app's state and helpers. */
export function actions(c) {
  redraw = c.render;
  const { ui, F, sel } = c, team = H.me.team.id, tell = (p, msg) => p.then(() => { ui.got = {}; c.render(); if (msg) toast(msg); }, x => toast(x.message));
  // Coming back to this tab shows who has joined since.
  document.addEventListener('visibilitychange', () => { if (!document.hidden && !document.getElementById('dlg').open && ['#people', '#teams'].includes(location.hash)) { ui.got = {}; c.render(); } });
  const roster = () => c.s.players.slice().sort((a, b) => a.num - b.num);
  const below = H.super ? ['admin', 'assistant', 'player', 'parent'] : ['assistant', 'player', 'parent'];
  const who = role => (role === 'player' ? [sel('pid', 'Who they are on the roster', [['', 'Choose'], ...roster().map(p => [p.id, `${p.num} ${p.name}`])], { wide: true, req: true })] : role === 'parent' ? roster().map(p => F(`p_${p.id}`, `${p.num} ${p.name}`, 'check')) : []);
  const pidsOf = (role, v) => (role === 'player' ? [v.pid] : role === 'parent' ? roster().filter(p => v[`p_${p.id}`]).map(p => p.id) : []);
  const levels = html`<p class="quiet">Assistants run the team but don\u2019t manage people or see aid. Players see what you share. Parents see matches and announcements once their player approves.</p>`;
  const inviteForm = (role, value = {}) => serverForm({ title: `Add ${{ admin: 'a head coach', assistant: 'an assistant coach', player: 'a player', parent: 'a parent' }[role]}`, saveLabel: 'Make the invitation', value, fields: [F('name', 'Name', 'text', { req: true }), F('email', 'Email', 'email', { req: true }), ...who(role)] },
    async v => { const r = await H.api('invite', { team, name: v.name, email: v.email, role, pids: pidsOf(role, v) }); ui.got = {}; c.render(); closeDialog(); handOver(`Invitation for ${v.name}`, r.path, v.email, 'Send this link to them yourself. It works once, for 7 days, and only for that email.'); return 'open'; });
  const person = id => ui.got.people.people.find(p => p.id === +id);
  return {
    week: v => { ui.week = v; c.render(); },
    invite: () => { openForm({ title: 'Add a person', locked: false, saveLabel: 'Next', value: { role: 'assistant' }, fields: [sel('role', 'They are', below.map(r => [r, ROLE[r]]), { wide: true })], extra: levels, save: v => inviteForm(v.role) }); },
    'invite-cancel': id => tell(H.api('invite_cancel', { team, id: +id }), 'Invitation cancelled. The link no longer works.'),
    person: id => {
      const p = person(id), d = openForm({ title: p.name, locked: true, fields: [], extra: html`<div class="linkbox"><p>${ROLE[p.role]}, ${p.email}</p><div class="btns">${btn('Change access', 'person-role', id, 'ghost')}${p.role === 'assistant' ? btn('Choose what they can open', 'person-areas', id, 'ghost') : ''}${btn('Password link', 'person-reset', id, 'ghost')}${btn(p.stopped ? 'Turn access back on' : 'Turn access off', 'person-stop', id, 'ghost')}${btn('Remove from the team', 'person-out', id, 'ghost danger')}</div></div>` });
      return d;
    },
    'person-role': id => { const p = person(id); closeDialog(); openForm({ title: `Access for ${p.name}`, locked: false, saveLabel: 'Next', value: p, fields: [sel('role', 'They are', below.map(r => [r, ROLE[r]]), { wide: true })], extra: levels, save: v => {
      const send = x => H.api('person_change', { team, user: p.id, role: v.role, pids: pidsOf(v.role, x) }).then(() => { ui.got = {}; c.render(); toast('Access changed'); });
      if (who(v.role).length) serverForm({ title: `${p.name}, ${ROLE[v.role].toLowerCase()}`, value: { pid: p.pid, ...Object.fromEntries(p.family.map(f => [`p_${f.pid}`, true])) }, fields: who(v.role) }, send); else send({}).catch(x => toast(x.message)); } }); },
    'person-areas': id => { const p = person(id); closeDialog(); serverForm({ title: `What ${p.name} can open`, value: Object.fromEntries(Object.keys(AREA).map(a => [a, !p.off.includes(a)])), fields: Object.entries(AREA).map(([a, n]) => F(a, n, 'check')) }, async v => { await H.api('person_change', { team, user: p.id, off: Object.keys(AREA).filter(a => !v[a]) }); ui.got = {}; c.render(); toast('Saved'); }); },
    'person-reset': async id => { const p = person(id); closeDialog(); try { const r = await H.api('person_reset', { team, user: p.id }); handOver(`Password link for ${p.name}`, r.path, p.email, 'Send this to them yourself. It works once, for one day, and signs them out everywhere.'); } catch (x) { toast(x.message); } },
    'person-stop': id => { const p = person(id); closeDialog(); tell(H.api('person_change', { team, user: p.id, stopped: !p.stopped }), p.stopped ? `${p.name} can sign in again` : `${p.name} is signed out and can\u2019t get back in`); },
    'person-out': id => { const p = person(id); closeDialog(); sure(`Remove ${p.name}?`, 'They lose access now. Everything they added to the team stays.', 'Remove', () => H.api('person_remove', { team, user: p.id }).then(() => { ui.got = {}; c.render(); })); },
    preview: role => openForm({ title: `View as a ${role}`, locked: false, saveLabel: 'Open', fields: [sel('pid', role === 'player' ? 'Which player' : 'Whose parent', roster().map(p => [p.id, `${p.num} ${p.name}`]), { wide: true })], save: async v => { await H.flush(); location.href = `/?as=${role}&pid=${encodeURIComponent(v.pid)}`; } }),
    family: id => { const f = H.me.team.family.find(x => x.user === +id); H.api('family', { team, user: f.user, ok: !f.ok }).then(() => { f.ok = f.ok ? 0 : 1; c.render(); toast(f.ok ? `${f.name} can follow you now` : `${f.name} can no longer follow you`); }, x => toast(x.message)); },

    'examples-in': () => { const x = c.exampleSet(); c.commitUndo(() => { c.s.boards.push(...x.boards); c.s.plans.push(...x.plans); }, 'Examples added'); },
    'examples-out': () => c.commitUndo(() => { const gone = new Set(c.s.boards.filter(b => b.example).map(b => b.id)); c.s.boards = c.s.boards.filter(b => !b.example); c.s.plans = c.s.plans.filter(p => !p.example); for (const p of c.s.plans) for (const b of p.blocks) if (gone.has(b.play)) b.play = ''; }, 'Examples deleted'),
    export: async () => { try { await H.flush(); const r = await H.api('export', null, { team }), a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify(r, null, 1)], { type: 'application/json' })); a.download = `touchline-${r.made}.json`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); } catch (x) { toast(x.message); } },
    'season-new': () => { const old = roster().filter(p => ['Sr', 'Gr'].includes(p.year)); serverForm({ title: 'Start a new season', saveLabel: 'Start the season', value: { name: String(+(/\d{4}/.exec(H.me.team.seasons.find(x => x.id === H.me.team.season).name)?.[0] || new Date().getFullYear() - 1) + 1), ...Object.fromEntries(old.map(p => [`x_${p.id}`, true])) },
      fields: [F('name', 'Name of the season', 'text', { req: true, wide: true, hint: old.length ? 'Tick the players who are leaving. They stay in the old season, and lose access to the new one.' : '' }), ...old.map(p => F(`x_${p.id}`, `${p.name}, ${p.year} is leaving`, 'check'))] },
    async v => { await H.flush(); const r = await H.api('season_new', { team, season: H.me.team.season, name: v.name, records: c.nextSeason(c.s, old.filter(p => v[`x_${p.id}`]).map(p => p.id)) }); H.go(team, r.season); }); },
    'season-del': id => { const x = H.me.team.seasons.find(y => y.id === +id); sure(`Delete ${x.name}?`, 'Its roster, results, sessions and notes are gone for good. Download everything first if you might want them.', 'Delete the season', () => H.api('season_delete', { team, season: x.id }).then(() => H.go(team))); },

    'team-open': id => H.flush().then(() => H.go(id)),
    'team-new': () => serverForm({ title: 'Make a team', value: { season: H.today.slice(0, 4), level: 'college' }, fields: [F('name', 'Team name', 'text', { req: true, wide: true }), F('season', 'Season', 'text', { req: true }), sel('level', 'Level', L.LEVELS.map(l => [l.id, l.name])), F('demo', 'Fill it with an invented team, for showing people', 'check', { wide: true })] }, async v => {
      const t = await H.api('team_new', v);
      if (v.demo) { const ops = flatten({ ...c.demoState(), team: v.name }).filter(r => r.d != null).map(r => ({ ...r, v: r.id === 'team' && r.k === 'one' ? 1 : 0 })); const r = await H.api('sync', { team: t.team, season: t.season, ops }); const bad = r.done.find(d => d.no); if (bad) throw new Error(`The team was made, but part of the example data wasn\u2019t saved: ${bad.say || bad.no}`); }
      await H.flush(); H.go(t.team); }),
    'team-level': id => openForm({ title: 'Level', locked: false, value: H.me.teams.find(t => t.id === +id), fields: [sel('level', 'What this team gets', L.LEVELS.map(l => [l.id, l.name]), { wide: true })], save: v => H.api('team_level', { team: +id, level: v.level }).then(() => location.reload(), x => toast(x.message)) }),
    'team-del': id => { const t = H.me.teams.find(x => x.id === +id); serverForm({ title: `Delete ${t.name}?`, saveLabel: 'Delete the team', fields: [F('name', 'Type the team\u2019s name to delete it and every season', 'text', { req: true, wide: true })] }, v => H.api('team_delete', { team: t.id, name: v.name }).then(() => H.go(''))); },

    'sign-out': async () => { await H.flush(); await H.api('logout', {}).catch(() => {}); location.href = '/'; },
    password: () => serverForm({ title: 'Change your password', fields: [F('password', 'Password now', 'password', { req: true, wide: true }), F('new', 'New password', 'password', { req: true, wide: true, hint: 'At least 10 characters. Other devices are signed out.' })] }, async v => { await H.api('password', v); toast('Password changed'); }),
    'devices-out': () => H.api('devices_out', {}).then(() => { H.me.devices = H.me.devices.filter(d => d.here); c.render(); toast('Signed out everywhere else'); }, x => toast(x.message)),
    'two-step': () => { const scan = async password => { const k = await H.api('two_step_start', { password }); closeDialog(); serverForm({ title: 'Two-step sign-in', saveLabel: 'Turn it on', fields: [F('code', 'Six digits from the app', 'text', { req: true, wide: true })], extra: html`<div class="linkbox"><p>Scan this with an authenticator app.</p><img class="qr" src="${k.qr}" alt="Code to scan"><a href="${k.uri}">Open in an app on this phone</a><p>Or type this key: <code>${k.key.match(/.{4}/g).join(' ')}</code></p></div>` }, async v => { const r = await H.api('two_step_confirm', v); H.me.twoStep = true; H.me.codesLeft = r.codes.length; c.render(); closeDialog(); openForm({ title: 'Keep these recovery codes', locked: true, fields: [], extra: html`<p>Each one signs you in once if you lose your phone. They won\u2019t be shown again.</p><pre class="codes">${r.codes.join('\n')}</pre>` }); return 'open'; }); return 'open'; };
      if (H.me.twoStep) serverForm({ title: 'Check it\u2019s you', saveLabel: 'Next', fields: [F('password', 'Your password', 'password', { req: true, wide: true })] }, v => scan(v.password)); else scan('').catch(x => toast(x.message)); },
  };
}
/** Ask before something that can't be undone. */
const sure = (title, text, label, run) => serverForm({ title, saveLabel: label, fields: [], extra: html`<p>${text}</p>` }, run);

/** Read a season file, show what it would do, and save only after a yes. */
export async function importFile(file, s, preview, commitUndo) {
  let p;
  try { if (file.size > 3e6) throw new Error('That file is too large.'); let j; try { j = JSON.parse(await file.text()); } catch { throw new Error('That file isn\u2019t readable. Choose the .json file.'); } p = preview(j, s); } catch (x) { toast(x.message); return; }
  openForm({ title: p.total ? 'Bring this in?' : 'Nothing new in this file', saveLabel: 'Bring it in', locked: !p.total, fields: [], extra: html`<ul class="asks">${p.lines.map(l => html`<li>${l}</li>`)}</ul>`, save: () => { H.because('import'); commitUndo(p.apply, 'Season brought in'); } });
}
