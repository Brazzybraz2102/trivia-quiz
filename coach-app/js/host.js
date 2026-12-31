// Starts Touchline on a server: sign in, open the team, keep everyone's changes together, then run the app.
import { html, iso, hostWith } from './logic.js';
import { flatten, inflate, baseOf, diff, merge } from './sync.js';

const $ = id => document.getElementById(id), rank = r => ['parent', 'player', 'assistant', 'admin', 'superadmin'].indexOf(r);
class Refused extends Error { constructor(status, body) { super(body.error || 'Something went wrong. Try again.'); Object.assign(this, { status, need: body.need }); } }
async function api(name, body, query) {
  let res;
  try { res = await fetch(`/api/${name}${query ? `?${new URLSearchParams(query)}` : ''}`, body ? { method: 'POST', headers: { 'content-type': 'application/json', 'x-touchline': '1' }, body: JSON.stringify(body), keepalive: name === 'sync' && JSON.stringify(body).length < 60000 } : {}); }
  catch { throw new Refused(0, { error: 'Can\u2019t reach Touchline. Check your connection.' }); }
  const out = await res.json().catch(() => ({}));
  if (!res.ok) throw new Refused(res.status, out);
  return out;
}
const keep = { get: k => { try { return sessionStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { sessionStorage.setItem(k, v); } catch { /* only a convenience */ } } };

// The screens before the app: one short form at a time.
function gate(title, lead, fields, label, run, more = '') {
  document.body.classList.add('gate');
  $('main').innerHTML = String(html`<form class="signin" novalidate><h1>${title}</h1>${lead ? html`<p>${lead}</p>` : ''}${fields.map(f => html`<div class="field"><label for="g-${f.k}">${f.label}</label><input id="g-${f.k}" name="${f.k}" type="${f.type || 'text'}" value="${f.value || ''}" autocomplete="${f.auto || 'off'}" ${f.mode ? html`inputmode="${f.mode}"` : ''} ${f.read ? html`readonly` : ''} required>${f.hint ? html`<small>${f.hint}</small>` : ''}</div>`)}<p class="err" role="alert"></p>${label ? html`<button class="primary">${label}</button>` : ''}${more}</form>`);
  const form = $('main').querySelector('form'), err = form.querySelector('.err'), go = form.querySelector('button.primary');
  form.onsubmit = async e => {
    e.preventDefault(); err.textContent = '';
    const empty = fields.find(f => !form.elements[f.k].value.trim());
    if (empty) { err.textContent = `Add your ${empty.label.toLowerCase()}.`; form.elements[empty.k].focus(); return; }
    if (go) go.disabled = true;
    try { await run(Object.fromEntries(fields.map(f => [f.k, form.elements[f.k].value]))); } catch (x) { err.textContent = x.message; if (x.need === 'code') askCode(x, fields, run, form); } finally { if (go) go.disabled = false; }
  };
  form.querySelector('input:not([readonly])')?.focus();
  return form;
}
function askCode(x, fields, run, form) {
  const had = Object.fromEntries(fields.map(f => [f.k, form.elements[f.k].value]));
  if (had.code != null) { form.elements.code.value = ''; form.elements.code.focus(); return; }
  gate('Two-step sign-in', 'Open your authenticator app and type the six digits for Touchline. A recovery code works too.', [{ k: 'code', label: 'Code', auto: 'one-time-code' }], 'Continue', v => run({ ...had, ...v }));
}
const enter = () => { history.replaceState(null, '', '/'); return start(); };
const signIn = () => gate('Sign in', 'Touchline is by invitation. Ask your coach if you need one.', [{ k: 'email', label: 'Email', type: 'email', auto: 'username' }, { k: 'password', label: 'Password', type: 'password', auto: 'current-password' }], 'Sign in', async v => { await api('login', v); await enter(); }, html`<small>Forgot your password? Your coach can send you a link to set a new one.</small>`);

async function join(token) {
  let l;
  try { l = await api('link_look', { token }); } catch (x) { gate('This link doesn\u2019t work', x.message, [], '', null, html`<a class="button ghost" href="/">Go to sign in</a>`); $('main').querySelector('a').onclick = () => { setTimeout(() => location.reload()); }; return; }
  const role = { admin: 'the head coach', assistant: 'an assistant coach', player: 'a player', parent: 'a parent' }[l.role], pass = { k: 'password', type: 'password' }, fresh = { ...pass, label: 'Choose a password', auto: 'new-password', hint: 'At least 10 characters. A few random words work well.' };
  const mail = { k: 'email', label: 'Email', type: 'email', value: l.email, read: true, auto: 'username' };
  if (l.kind === 'reset') return gate('Set a new password', '', [mail, fresh], 'Save password', async v => { await api('link_use', { token, ...v }); await enter(); });
  const title = l.kind === 'owner' ? 'Set up Touchline' : `Join ${l.team}`, lead = l.kind === 'owner' ? 'This account manages every team and user.' : `You\u2019re invited as ${role}.`;
  const fields = l.hasAccount ? [mail, { ...pass, label: 'Your password', auto: 'current-password' }] : [{ k: 'name', label: 'Name', value: l.name === 'Owner' ? '' : l.name, auto: 'name' }, mail, fresh];
  return gate(title, l.hasAccount ? `${lead} You already have an account, so sign in to accept.` : lead, fields, l.hasAccount ? 'Accept' : 'Create account', async v => { const r = await api('link_use', { token, ...v }); if (r.team) keep.set('tl.team', r.team); await enter(); });
}
async function twoStep() {
  const k = await api('two_step_start', {});
  gate('Set up two-step sign-in', 'Your account can see everything on a team, so it needs a second lock. Scan this with an authenticator app, such as Google Authenticator or 1Password.', [{ k: 'code', label: 'Six digits from the app', mode: 'numeric', auto: 'one-time-code' }], 'Turn it on', async v => { showCodes((await api('two_step_confirm', v)).codes); });
  $('main').querySelector('.field').before(...node(html`<img class="qr" src="${k.qr}" alt="Code to scan with your authenticator app"><p><a href="${k.uri}">Open in an app on this phone</a></p><p>Or type this key:<br><code>${k.key.match(/.{4}/g).join(' ')}</code></p>`));
}
const node = h => { const t = document.createElement('template'); t.innerHTML = String(h); return t.content.childNodes; };
const showCodes = codes => { gate('Keep these recovery codes', 'Each one signs you in once if you lose your phone. Save them somewhere safe. They won\u2019t be shown again.', [], 'I saved them', enter); $('main').querySelector('.err').before(...node(html`<pre class="codes">${codes.join('\n')}</pre>`)); };
const noTeam = me => (me.super
  ? gate('Make your first team', 'You can add its data on the next screen.', [{ k: 'name', label: 'Team name' }, { k: 'season', label: 'Season', value: String(new Date().getFullYear()) }], 'Make the team', async v => { const t = await api('team_new', v); keep.set('tl.team', t.team); location.hash = 'data'; await start(); })
  : gate('No team to open', 'Your account works, but no team is open to you right now. Ask your coach to check your access.', [], 'Sign out', async () => { await api('logout', {}); await enter(); }));

async function start() {
  const token = /^#join=([\w-]+)$/.exec(location.hash)?.[1];
  if (token) return join(token);
  let me;
  try { me = await api('me'); } catch (x) { if (x.status === 401) return signIn(); gate('Touchline isn\u2019t answering', x.message, [], 'Try again', start); return; }
  if (me.need) return twoStep();
  const team = me.teams.find(t => String(t.id) === keep.get('tl.team')) || me.teams[0];
  if (!team) return noTeam(me);
  await open(me, team);
}

async function open(me, team) {
  const view = new URLSearchParams(location.search), as = rank(team.role) >= 3 && ['player', 'parent'].includes(view.get('as')) ? view.get('as') : null;
  const season = !as && team.seasons?.some(x => String(x.id) === keep.get('tl.season')) ? +keep.get('tl.season') : team.season;
  const query = { team: team.id, season, ...(as ? { as, pid: view.get('pid') || '' } : {}) }, role = as || team.role;
  let got;
  try { got = await api('state', null, query); } catch (x) { gate('This team didn\u2019t open', x.message, [], 'Try again', start); return; }
  const who = got.who;
  let s = inflate(got.records, team.level), base = baseOf(got.records, s), seq = got.seq, app = null, timer = 0, busy = null, why = '';
  const readonly = got.readonly || !!as, status = t => { $('saved').textContent = t; };

  const pending = () => (readonly ? [] : diff(base, app ? app.now() : s));
  /** Take in what the server has, keeping our own unsaved changes where they don't collide. */
  async function refresh(refused = []) {
    const mine = pending(); got = await api('state', null, query); seq = got.seq;
    const m = merge(got.records, mine, refused);
    s = inflate(m.records, team.level); base = baseOf(got.records, inflate(got.records, team.level)); app.replace(s);
    if (m.lost.length) app.toast('Someone else changed the same thing first, so you\u2019re seeing their version.');
  }
  async function push() {
    clearTimeout(timer); timer = 0;
    const ops = pending().slice(0, 1500); if (!ops.length) { status('Saved'); return; }
    status('Saving');
    const res = await api('sync', { team: team.id, season, ops, why }); why = '';
    const sent = new Map(ops.map(o => [`${o.k}/${o.id}`, o])), no = res.done.filter(d => d.no);
    for (const d of res.done) if (!d.no) { const o = sent.get(`${d.k}/${d.id}`); if (o.d === null) base.delete(`${d.k}/${d.id}`); else base.set(`${d.k}/${d.id}`, { v: d.v, j: JSON.stringify(o.d) }); }
    // The server signs and dates notes and announcements, so fetch those back at the next look.
    if (res.before === seq) seq = ops.some(o => o.d && ['posts', 'feedback'].includes(o.k)) ? -1 : res.seq;
    if (no.length) { await refresh(no); app.toast(no[0].no === 'changed' ? 'Someone else changed the same thing first, so you\u2019re seeing their version.' : no[0].say || 'That couldn\u2019t be saved.'); }
    if (pending().length) return push();
    status('Saved');
  }
  const flush = () => (busy ??= (async () => {
    try { await push(); } catch (x) { if (x.status === 401 || x.status === 404) { location.reload(); return; } if (x.status === 409) app.toast(x.message); status('Not saved yet'); timer = setTimeout(flush, 5000); } finally { busy = null; }
  })());
  async function poll() {
    if (document.hidden || !app || busy || timer || app.busy()) return;
    if (iso(new Date()) !== H.today && !pending().length) { location.reload(); return; }
    try { const r = await api('state', null, { ...query, since: seq }); if (r.who !== who) { if (!pending().length) location.reload(); return; } if (!r.same && !app.busy() && !timer) await refresh(); if (!timer) status(readonly ? '' : 'Saved'); } catch (x) { if (x.status === 401 || x.status === 404) location.reload(); else status('Offline'); }
  }

  const areas = { recruiting: 'recruiting', contacts: 'recruiting', scouting: 'scouting', practice: 'practice', lineup: 'lineup', gear: 'gear', travel: 'travel' };
  const staff = rank(role) >= 2, head = rank(role) >= 3, me2 = { ...me, team };
  const H = {
    today: iso(new Date()), me: me2, role, staff, head, super: me.super && !as, readonly, preview: !!as, pids: as ? [view.get('pid')] : team.pids, api, flush,
    open: id => !(role === 'assistant' && (id === 'aid' || team.off.includes(areas[id]))),
    extra: [...(staff ? [{ id: 'posts', name: 'Announcements' }, { id: 'profile', name: 'Program' }] : []), ...(head ? [{ id: 'people', name: 'People' }, { id: 'data', name: 'Data and seasons' }] : []), ...(me.super && !as ? [{ id: 'teams', name: 'Teams' }] : []), ...(as ? [] : [{ id: 'feedback', name: 'Feedback' }, { id: 'account', name: 'Your account' }])],
    state: () => s, attach: a => { app = a; }, because: x => { why = x; },
    save: () => { if (readonly) return true; status('Saving'); clearTimeout(timer); timer = setTimeout(flush, 400); return true; },
    seen: screen => { if (!as) api('seen', { team: team.id, screen }).catch(() => {}); },
    go: (t, sn) => { keep.set('tl.team', t); keep.set('tl.season', sn || ''); location.reload(); },
  };
  const pick = (id, items, on, run) => { const el = $(id); el.innerHTML = String(html`${items.map(x => html`<option value="${x.id}" ${x.id === on ? html`selected` : ''}>${x.name}</option>`)}`); el.hidden = items.length < 2; el.onchange = async () => { await flush(); run(el.value); }; };
  pick('team', as ? [] : me.teams, team.id, v => H.go(v)); pick('season', as ? [] : team.seasons || [], season, v => H.go(team.id, v));
  document.body.classList.remove('gate'); status(readonly ? '' : 'Saved');
  if (as) $('saved').innerHTML = '<a href="/#people">End preview</a>';
  hostWith(H); await import('./app.js');
  setInterval(poll, 15000); document.addEventListener('visibilitychange', () => { if (document.hidden) { if (timer) flush(); } else poll(); });
  addEventListener('beforeunload', e => { if (pending().length) { flush(); e.preventDefault(); } });
}
// On a phone, tables stack, and each cell shows its column's name.
new MutationObserver(() => { for (const c of document.querySelectorAll('.stack td:not([data-l])')) c.dataset.l = c.closest('table').rows[0].cells[c.cellIndex]?.textContent || ''; }).observe(document, { childList: true, subtree: true });
document.querySelector('.skip').onclick = e => { e.preventDefault(); $('main').focus(); };
addEventListener('hashchange', () => { if (/^#join=/.test(location.hash)) location.reload(); });
start();
