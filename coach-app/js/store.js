import { seed } from './seed.js';
import { migrate } from './library.js';
import { active, startState, withPrimary, SHAPES, HOSTED } from './logic.js';

export const KEY = active ? `touchline.${active.id}.v1` : 'touchline.v1';
export const start = () => startState(seed(), active);
const LISTS = ['players', 'events', 'plans', 'gear', 'recruits', 'opps', 'staff', 'trips', 'feedback'];
const box = () => { try { return globalThis.localStorage; } catch { return null; } };

export function load(store = box()) {
  if (HOSTED) return HOSTED.state();
  try {
    const s = JSON.parse(store.getItem(KEY));
    if (s?.v === 1 && SHAPES[s.lineup?.shape] && s.lineup.slots?.[s.lineup.shape] && LISTS.every(k => Array.isArray(s[k]))) { const first = start(); s.profile ??= first.profile; if (!Array.isArray(s.boards)) s.boards = first.boards; migrate(s); return withPrimary(s, first.lineup.primary); }
  } catch { /* missing, corrupt or blocked: open on the sample */ }
  return start();
}
export function save(s, store = box()) {
  if (HOSTED) return HOSTED.save(s);
  try { store.setItem(KEY, JSON.stringify(s)); return true; } catch { return false; }
}
