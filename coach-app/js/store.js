import { seed } from './seed.js';

export const KEY = 'touchline.v1';
const LISTS = ['players', 'events', 'plans', 'gear', 'recruits', 'opps', 'staff', 'trips', 'feedback'];
const box = () => { try { return globalThis.localStorage; } catch { return null; } };

export function load(store = box()) {
  try {
    const s = JSON.parse(store.getItem(KEY));
    if (s?.v === 1 && s.lineup?.slots?.[s.lineup.shape] && LISTS.every(k => Array.isArray(s[k]))) return s;
  } catch { /* missing, corrupt or blocked: open on the sample */ }
  return seed();
}
export function save(s, store = box()) {
  try { store.setItem(KEY, JSON.stringify(s)); return true; } catch { return false; }
}
