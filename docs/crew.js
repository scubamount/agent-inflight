// SPDX-License-Identifier: Apache-2.0
// The last screen of a site: a name whose letters run down to the crew. Needs crew.css, crew.png, diver.js and drip.js beside it.
//   <section class="sc-end"><h2 class="sc-name" style="--size:13.4vw">Scuba OS</h2><nav class="sc-crew">...</nav></section>
// The crew: a row of divers, one for each link in .sc-crew, and every head follows the pointer. It also stands without the name.
//   <nav class="sc-crew" aria-label="Scuba Labs projects"><canvas aria-hidden="true"></canvas><a href="..." data-d="M4 6h24v17...">Scuba OS</a>...</nav>
// class="sc-crew dark" prints on the canvas and not on Flame. Without this file or without WebGL the crew is a still print, for the six projects in their usual order.
import { cells, diver } from './diver.js';
import { drip, letters } from './drip.js';
const still = matchMedia('(prefers-reduced-motion: reduce)'), hover = matchMedia('(hover: hover)');
for (const crew of document.querySelectorAll('.sc-crew')) {
  const canvas = crew.querySelector('canvas'), all = diver(canvas, (works = true) => crew.classList.toggle('live', works)), links = [...crew.querySelectorAll('a')];
  if (!all) continue;  // the still print stays until the divers can draw, and it comes back when the graphics are lost
  canvas.addEventListener('webglcontextlost', () => crew.classList.remove('live'));
  const now = { x: 0, y: 0, on: 0 }, goal = { x: 0, y: 0, on: 0 }, dark = crew.classList.contains('dark'); let size, seen = false, frame = 0, last = 0, places = 0, spot;
  // --n in the style sheet says how many stand in a row at this width. The links get as many columns as there are divers in a row, and a place without a link shows the family.
  const measure = () => { crew.style.removeProperty('--n'); const css = (name) => parseFloat(getComputedStyle(crew).getPropertyValue(name)), rows = Math.max(1, Math.ceil(links.length / css('--n'))), strip = css('--strip'), across = Math.ceil(links.length / rows); crew.style.setProperty('--n', across); const print = cells(canvas, crew.clientWidth, crew.clientHeight - (rows > 1 ? 0 : strip)); if (places !== across * rows) all.sign(Array.from({ length: places = across * rows }, (_, i) => links[i]?.dataset.d)); size = { ...print, rows, crew: across, tail: rows > 1 ? Math.round(strip / print.cell) : 0 }; };
  const paint = () => all.draw({ ...size, look: [now.x, now.y, now.on], paper: dark ? 0 : 1, zoom: 1.36, at: [.5, .54], blocks: 0, run: scrollY / 9 });
  const tick = (t) => { frame = 0; const ms = Math.min(50, t - (last || t)), e = 1 - Math.exp(-ms / 150); last = t; let far = 0; for (const k in goal) { now[k] += (goal[k] - now[k]) * e; far += Math.abs(goal[k] - now[k]); } paint(); if (far > .02) wake(); else last = 0; };
  const wake = () => { if (still.matches) paint(); else frame ||= requestAnimationFrame(tick); };
  const aim = (x, y) => { const r = canvas.getBoundingClientRect(); goal.x = (x - r.left) / size.cell; goal.y = (r.bottom - y) / size.cell; if (!goal.on) { now.x = goal.x; now.y = goal.y; } goal.on = 1; if (seen) wake(); };
  // The page also moves under a pointer that stands still, so the last place counts. With the keyboard, all heads turn to the diver that is chosen. Without a pointer they look around on the way down, and face the reader at the end.
  const follow = () => { if (spot && !still.matches) aim(...spot); else wake(); };
  addEventListener('pointermove', (e) => { if (e.pointerType === 'touch') return; spot = [e.clientX, e.clientY]; if (seen && !still.matches) follow(); }, { passive: true });
  crew.addEventListener('focusin', (e) => { const r = e.target.getBoundingClientRect(); if (e.target.matches(':focus-visible') && !still.matches) aim(r.left + r.width / 2, r.top + r.height * .4); });
  addEventListener('scroll', () => { if (!seen || still.matches) return; if (hover.matches) return follow(); const left = document.documentElement.scrollHeight - innerHeight - scrollY; aim(innerWidth * (.5 + .45 * Math.sin(left / 140)), innerHeight * .3); if (left < 60) goal.on = 0; }, { passive: true });
  new IntersectionObserver(([e]) => { seen = e.isIntersecting; if (seen) follow(); }, { rootMargin: '100px' }).observe(crew);
  new ResizeObserver(() => requestAnimationFrame(() => { measure(); wake(); })).observe(crew); measure();  // the crew can get another height from that, so not while the browser measures it
}
// Lines run from the feet of the name, and the scroll makes them longer.
const pour = document.querySelector('.sc-end') && drip();
if (pour) for (const end of document.querySelectorAll('.sc-end')) {
  const name = end.querySelector('.sc-name'), canvas = document.createElement('canvas'), now = { reach: 0, run: 0 }; let picture, size, seen = false, frame = 0, last = 0;
  canvas.className = 'sc-pour'; canvas.setAttribute('aria-hidden', 'true'); end.prepend(canvas);
  const measure = () => { const { cell } = cells(canvas, end.clientWidth, end.clientHeight), low = canvas.getBoundingClientRect().bottom - name.getBoundingClientRect().bottom; picture = letters(name, canvas, cell, { foot: .07 }); size = { width: picture.width, height: picture.height, drop: Math.max(20, Math.round(low / cell)), bleed: .34, cover: .3, rest: .12, only: 2 }; };
  const tick = (t) => { frame = 0; const e = still.matches ? 1 : 1 - Math.exp(-Math.min(50, t - (last || t)) / 140), r = end.getBoundingClientRect(), p = Math.min(1, Math.max(0, (innerHeight - r.top) / Math.min(r.height, innerHeight))), goal = { reach: Math.min(1, Math.max(0, (p - .42) / .58)), run: p * 200 }; last = t; let far = 0; for (const k in goal) { now[k] += (goal[k] - now[k]) * e; far += Math.abs(goal[k] - now[k]); } pour.draw(canvas, picture, { ...size, ...now }); if (seen && far > .003) wake(); else last = 0; };
  const wake = () => { frame ||= requestAnimationFrame(tick); };
  addEventListener('scroll', () => { if (seen) wake(); }, { passive: true });
  new IntersectionObserver(([e]) => { seen = e.isIntersecting; if (seen) wake(); }, { rootMargin: '80px' }).observe(end);
  const sizes = new ResizeObserver(() => { measure(); wake(); }); for (const e of [end, name]) sizes.observe(e); document.fonts.ready.then(() => { measure(); wake(); }); measure();
}
