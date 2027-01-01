// The ticket: today's name, and boxes you can tick.
document.getElementById('day').textContent = new Date().toLocaleDateString('en-US', { weekday: 'long' });
const ticket = document.querySelector('.ticket');
const count = () => { const n = ticket.querySelectorAll('input:not(:checked)').length; document.getElementById('left').textContent = n ? `${n} left today` : 'All done today'; };
ticket.addEventListener('change', count); ticket.addEventListener('submit', e => e.preventDefault()); count();

// The play: PLAY (play.js) holds where everyone stands at each step.
const field = document.getElementById('field'), note = document.getElementById('note'), button = document.getElementById('play'), still = matchMedia('(prefers-reduced-motion: reduce)');
field.innerHTML = [0, 21, 42].map(y => `<path class="mow" d="M-60 ${y}h188v10.5h-188z"/>`).join('')
  + '<path class="pitch" d="M0 60V0H68V60M0 52.5H68M13.85 0V16.5H54.15V0M24.85 0V5.5H43.15V0M26.7 16.5A9.15 9.15 0 0 0 41.3 16.5M24.85 52.5A9.15 9.15 0 0 1 43.15 52.5M30.34 0V-2.4H37.66V0"/>'
  + PLAY.who.map(w => (w.us ? `<g class="us"><circle r="2.2"/><text y=".9">${w.n}</text></g>` : '<path class="them" d="M-1.4-1.4L1.4 1.4M1.4-1.4L-1.4 1.4"/>')).join('') + '<circle class="ball" r="1"/>';
const marks = [...field.querySelectorAll('.us,.them'), field.querySelector('.ball')];
const place = at => marks.forEach((m, i) => m.setAttribute('transform', `translate(${at[i][0].toFixed(2)} ${at[i][1].toFixed(2)})`));
let frame = 0, timer = 0;
function step(i) {
  note.textContent = PLAY.notes[i];
  const from = PLAY.at[i - 1], to = PLAY.at[i], start = performance.now(), last = i === PLAY.at.length - 1;
  const next = () => { if (!last) timer = setTimeout(step, still.matches ? 1600 : 450, i + 1); };
  if (still.matches) { place(to); next(); return; }
  const tick = now => {
    const t = Math.min(1, (now - start) / 1300), e = t * t * (3 - 2 * t);
    place(from.map((p, k) => [p[0] + (to[k][0] - p[0]) * e, p[1] + (to[k][1] - p[1]) * e]));
    if (t < 1) frame = requestAnimationFrame(tick); else next();
  };
  frame = requestAnimationFrame(tick);
}
function run() { cancelAnimationFrame(frame); clearTimeout(timer); place(PLAY.at[0]); note.textContent = PLAY.notes[0]; timer = setTimeout(step, 700, 1); }
button.addEventListener('click', run);
place(PLAY.at[0]); note.textContent = PLAY.notes[0];
// Runs by itself once, the first time it comes into view.
if (still.matches) button.textContent = 'Play it';
else { const seen = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) { seen.disconnect(); run(); } }, { threshold: .4 }); seen.observe(field); }
