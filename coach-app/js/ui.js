import { html, HOSTED } from './logic.js';

const dlg = () => document.getElementById('dlg');

const control = (f, v) => {
  const id = 'f-' + f.k;
  if (f.type === 'select') return html`<select id="${id}" name="${f.k}">${f.options.map(o => {
    const [val, text] = Array.isArray(o) ? o : [o, o];
    return html`<option value="${val}" ${String(val) === String(v ?? '') ? html`selected` : ''}>${text}</option>`;
  })}</select>`;
  if (f.type === 'area') return html`<textarea id="${id}" name="${f.k}" rows="${f.rows || 3}">${v ?? ''}</textarea>`;
  if (f.type === 'check') return html`<input id="${id}" name="${f.k}" type="checkbox" ${v ? html`checked` : ''}>`;
  return html`<input id="${id}" name="${f.k}" type="${f.type || 'text'}" value="${v ?? ''}" ${f.req ? html`required` : ''} ${f.min != null ? html`min="${f.min}"` : ''} ${f.max != null ? html`max="${f.max}"` : ''} ${f.step ? html`step="${f.step}"` : ''} autocomplete="off">`;
};

export const field = (f, v) => html`<div class="field ${f.wide || f.type === 'area' ? 'wide' : ''} ${f.type === 'check' ? 'check' : ''}"><label for="f-${f.k}">${f.label}</label>${control(f, v)}${f.hint ? html`<small>${f.hint}</small>` : ''}</div>`;

/** One dialog for every add and edit. check(values) may return a message that blocks saving. */
export function openForm({ title, fields, value = {}, save, del, check, extra = '', saveLabel = 'Save', locked = !!HOSTED?.readonly }) {
  if (locked) del = null;
  const d = dlg();
  d.innerHTML = String(html`<form method="dialog" novalidate><header><h2 id="dlg-t">${title}</h2><button type="button" class="ghost" data-close>Close</button></header>
    <div class="body"><div class="fields">${fields.map(f => field(f, value[f.k]))}</div>${extra}<p class="err" role="alert"></p></div>
    <footer>${del ? html`<button type="button" class="ghost danger" data-del>Delete</button>` : ''}${locked ? '' : html`<button class="primary">${saveLabel}</button>`}</footer></form>`);
  const form = d.querySelector('form');
  if (locked) for (const el of form.querySelectorAll('.fields :is(input,select,textarea)')) el.disabled = true;
  const err = m => { d.querySelector('.err').textContent = m; };
  d.querySelector('[data-close]').onclick = () => d.close();
  if (del) d.querySelector('[data-del]').onclick = () => { d.close(); del(); };
  form.onsubmit = e => {
    e.preventDefault();
    const out = {};
    for (const f of fields) {
      const el = form.elements[f.k];
      out[f.k] = f.type === 'check' ? el.checked : f.type === 'number' ? (el.value === '' ? '' : Number(el.value)) : el.value.trim();
      if (f.req && out[f.k] === '') { err(`Add ${f.label.toLowerCase()} to save.`); el.focus(); return; }
      if (!el.validity.valid) { err(`Check ${f.label.toLowerCase()}: ${el.validationMessage}`); el.focus(); return; }
    }
    const bad = check?.(out);
    if (bad) { err(bad); return; }
    d.close(); save(out);
  };
  d.showModal();
  return form;
}
export const closeDialog = () => dlg().open && dlg().close();

let timer;
export function toast(text, undo) {
  const t = document.getElementById('toast');
  t.innerHTML = String(html`<span>${text}</span>${undo ? html`<button type="button">Undo</button>` : ''}`);
  if (undo) t.querySelector('button').onclick = () => { t.hidden = true; undo(); };
  t.hidden = false;
  clearTimeout(timer); timer = setTimeout(() => { t.hidden = true; }, undo ? 9000 : 3500);
}
export const empty = (title, text, act, label) => html`<div class="empty"><h3>${title}</h3><p>${text}</p>${act ? html`<button class="primary" data-act="${act}">${label}</button>` : ''}</div>`;
export const head = (title, sub, ...btns) => html`<div class="head"><div><h1>${title}</h1><p>${sub}</p></div><div class="btns">${btns}</div></div>`;
export const btn = (label, act, id = '', cls = 'primary') => html`<button type="button" class="${cls}" data-act="${act}" data-id="${id}">${label}</button>`;
export const tag = (text, cls = '') => html`<span class="tag ${cls}">${text}</span>`;
export const chips = (items, on, act) => html`<div class="chips" role="group">${items.map(([v, t]) => html`<button type="button" data-act="${act}" data-id="${v}" aria-pressed="${String(v) === String(on)}">${t}</button>`)}</div>`;
/** On a server: lets players see one session, drawing, report or the lineup. */
export const shareBtn = (kind, rec) => (HOSTED?.staff && !HOSTED.readonly ? html`<button type="button" class="ghost" data-act="share" data-id="${kind}:${rec.id || ''}" aria-pressed="${!!rec.shared}">${rec.shared ? 'Stop sharing with players' : 'Share with players'}</button>` : '');
export const sharedTag = rec => (HOSTED?.staff && rec.shared ? tag('Players can see this', 'ok') : '');
