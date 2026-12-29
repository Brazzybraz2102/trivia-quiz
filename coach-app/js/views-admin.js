import * as L from './logic.js';
import { head, btn, tag, chips } from './ui.js';
const { html } = L;

export function feedback(s, ui) {
  const list = s.feedback.filter(f => ui.fb === 'All' || f.kind === ui.fb);
  const ask = ['Which screen would you open first on a match day? What is missing from it?', 'What do you still keep on paper, in a spreadsheet or in your head?', 'Do the recruiting stages match how Division III recruiting and admission really work?',
    'Which season and practice-day limits do you have to track?', 'Which level would your program buy, and at what price would you say no?', 'What would a rec or high school coach find confusing here?'];
  return html`${head('Feedback', 'Notes are kept in this browser only. Copy them and send them on when you finish.', s.feedback.length ? btn('Copy all notes', 'copy') : '', btn('Add a note', 'note', '', s.feedback.length ? 'ghost' : 'primary'))}
  <div class="board fb"><div>${s.feedback.length ? html`<div class="tools">${chips(['All', ...KINDS].map(k => [k, k]), ui.fb, 'fb')}</div><ul class="rows">${list.map(f => html`<li>${tag(f.kind, { Works: 'ok', Change: 'warn', Missing: 'bad' }[f.kind])}<div><b>${f.screen}${f.must ? ', must have' : ''}</b><p class="pre">${f.text}</p></div>${btn('Delete', 'del-note', f.id, 'ghost')}</li>`)}</ul><label for="copybox">All notes as text</label><textarea id="copybox" rows="6" readonly>${L.feedbackText(s.feedback)}</textarea>` : html`<div class="empty"><h3>No notes yet</h3><p>Use \u201cGive feedback\u201d on any screen. Each note remembers where you were.</p></div>`}</div>
  <section><h2>Questions for a head coach</h2><ul class="asks">${ask.map(q => html`<li>${q}</li>`)}</ul></section></div>`;
}
export const KINDS = ['Works', 'Change', 'Missing'];

export const plans = (s, ui) => html`${head('Plans', 'Each level includes everything before it. These prices are a starting point to test, not a final offer.')}
  ${ui.locked ? html`<p class="notice">${ui.locked.name} starts at the ${L.LEVELS.find(l => l.id === ui.locked.from).name} level. Choose it below to try it.</p>` : ''}
  <div class="levels">${L.LEVELS.map(l => html`<section class="${l.id === s.level ? 'on' : ''}"><h2>${l.name}</h2><p class="price"><b>${l.price ? L.money(l.price) : 'Free'}</b>${l.price ? ' a month' : ''}</p><p>${l.pitch}</p><small>${l.who}</small>
  <ul>${L.MODULES.filter(m => m.from === l.id).map(m => html`<li><b>${m.name}</b><span>${m.what}</span></li>`)}</ul>${l.id === s.level ? html`<p class="cur">You\u2019re viewing this level</p>` : btn(`View as ${l.name}`, 'level', l.id)}</section>`)}</div>
  <section class="reset"><h2>Sample data</h2><p>Larkfield Herons, its players, recruits and opponents are invented, and the calendar is held at October 13, 2026 so every part of the season is active. Please don\u2019t enter real student details in this version.</p>${btn('Restore the sample', 'reset', '', 'ghost danger')}</section>`;
