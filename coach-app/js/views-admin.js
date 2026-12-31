import * as L from './logic.js';
import { PROGRAM } from './program.js';
import { head, btn, tag, chips } from './ui.js';
const { html } = L;

export function feedback(s, ui) {
  const list = s.feedback.filter(f => ui.fb === 'All' || f.kind === ui.fb);
  const ask = ['Which screen would you open first on a match day? What is missing from it?', 'What do you still keep on paper, in a spreadsheet or in your head?', 'Do the recruiting stages match how Division III recruiting and admission really work?',
    'Which season and practice-day limits do you have to track?', 'Which level would your program buy, and at what price would you say no?', 'What would a rec or high school coach find confusing here?'];
  return html`${head('Feedback', L.HOSTED ? (L.HOSTED.head ? 'Notes from everyone on this team.' : 'Your notes. The head coach and the superadmin can read them.') : 'Notes are kept in this browser only. Copy them and send them on when you finish.', s.feedback.length ? btn('Copy all notes', 'copy') : '', btn('Add a note', 'note', '', s.feedback.length ? 'ghost' : 'primary'))}
  <div class="board fb"><div>${s.feedback.length ? html`<div class="tools">${chips(['All', ...KINDS].map(k => [k, k]), ui.fb, 'fb')}</div><ul class="rows">${list.map(f => html`<li>${tag(f.kind, { Works: 'ok', Change: 'warn', Missing: 'bad' }[f.kind])}<div><b>${f.screen}${f.must ? ', must have' : ''}</b><p class="pre">${f.text}</p>${f.by ? html`<small>${f.by}, ${L.fmt(f.at)}</small>` : ''}</div>${btn('Delete', 'del-note', f.id, 'ghost')}</li>`)}</ul><label for="copybox">All notes as text</label><textarea id="copybox" rows="6" readonly>${L.feedbackText(s.feedback)}</textarea>` : html`<div class="empty"><h3>No notes yet</h3><p>Use \u201cGive feedback\u201d on any screen. Each note remembers where you were.</p></div>`}</div>
  ${L.HOSTED && !L.HOSTED.head ? '' : html`<section><h2>Questions for a head coach</h2><ul class="asks">${ask.map(q => html`<li>${q}</li>`)}</ul></section>`}</div>`;
}
export const KINDS = ['Works', 'Change', 'Missing'];

export const profile = (s, ui) => html`${head(s.profile.name || 'Your profile', [s.profile.title, s.team].filter(Boolean).join(', '), btn('Edit profile', 'profile'))}
  <div class="cols"><section><h2>Program</h2><dl><dt>Team</dt><dd>${s.team}</dd><dt>Conference</dt><dd>${s.profile.conference || 'Not added'}</dd><dt>Home field</dt><dd>${s.profile.field || 'Not added'}</dd><dt>Roster</dt><dd>${s.players.length} players</dd></dl></section>
  <section><h2>How we want to play</h2>${s.profile.style ? html`<p class="pre">${s.profile.style}</p>` : html`<p class="quiet">Not written yet. Edit the profile to add it.</p>`}</section>
  ${s.profile.source ? html`<section><h2>Where this data came from</h2><p class="pre">${s.profile.source}</p></section>` : ''}
  ${L.active?.source ? html`<section><h2>Where this data came from</h2><p class="pre">${L.active.source}</p></section>` : ''}</div>
  ${PROGRAM ? html`<section class="reset"><h2>Program shown</h2><p>${L.active ? 'Switch to the invented Larkfield Herons to show the app without real names. Each program keeps its own changes.' : `You\u2019re looking at the invented sample.`}</p>${L.active ? btn('Show the sample program', 'program', 'sample', 'ghost') : btn(`Show ${PROGRAM.team}`, 'program', PROGRAM.id)}</section>` : ''}`;

export const plans = (s, ui) => html`${head('Plans', 'Each level includes everything before it. These prices are a starting point to test, not a final offer.')}
  ${ui.locked ? html`<p class="notice">${ui.locked.name} starts at the ${L.LEVELS.find(l => l.id === ui.locked.from).name} level. Choose it below to try it.</p>` : ''}
  <div class="levels">${L.LEVELS.map(l => html`<section class="${l.id === s.level ? 'on' : ''}"><h2>${l.name}</h2><p class="price"><b>${l.price ? L.money(l.price) : 'Free'}</b>${l.price ? ' a month' : ''}</p><p>${l.pitch}</p><small>${l.who}</small>
  <ul>${L.MODULES.filter(m => m.from === l.id).map(m => html`<li><b>${m.name}</b><span>${m.what}</span></li>`)}</ul>${l.id === s.level ? html`<p class="cur">You\u2019re viewing this level</p>` : btn(`View as ${l.name}`, 'level', l.id)}</section>`)}</div>
  <section class="reset"><h2>Sample data</h2><p>${L.active ? 'Restoring puts back the program as it was first loaded.' : 'Larkfield Herons, its players, recruits and opponents are invented.'} The calendar is held at ${L.fmt(L.TODAY, { month: 'long', day: 'numeric', year: 'numeric' })} so every part of the season is active. Please don\u2019t enter real student details in this version.</p>${btn('Restore the sample', 'reset', '', 'ghost danger')}</section>`;
