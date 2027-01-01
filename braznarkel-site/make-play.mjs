// Writes play.js from one of Touchline's own sample plays: node make-play.mjs
import { writeFileSync } from 'node:fs';
import { samples } from '../coach-app/js/library.js';
import { tokens, resolve } from '../coach-app/js/tactics.js';
const play = samples().find(p => p.id === 'b-overlap'), states = resolve(play), all = tokens(play).filter(t => states.every(s => s.pos[t.id]));
const NUMBER = { GK: 1, RB: 2, LB: 3, LCB: 4, RCB: 5, CB: 5, DM: 6, RM: 7, RW: 7, CM: 8, LCM: 8, RCM: 10, AM: 10, LM: 11, LW: 11 };
let st = 9; const r = n => Math.round(n * 10) / 10;
const who = all.map(t => (t.side === 'att' ? { us: 1, n: NUMBER[t.pos] ?? (st === 9 ? st++ : 10) } : {}));
writeFileSync(new URL('play.js', import.meta.url), `// Made by make-play.mjs from Touchline's sample play. Positions are meters on the field; the ball is last.\nconst PLAY = ${JSON.stringify({ who, notes: states.map((_, i) => play.frames[i].note || (i ? '' : play.name)), at: states.map(s => [...all.map(t => s.pos[t.id].map(r)), s.ball.map(r)]) })};\n`);
