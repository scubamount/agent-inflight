// SPDX-License-Identifier: Apache-2.0
// Scenes: a part of the page stands still while the page goes on, the scroll plays it, and the next part comes up over it with a glow of dots. Needs scene.css and diver.js.
//   import { hold, glow } from './scene.js';
//   hold(box, (p) => { ... });   box is taller than the window, and its child .pin is sticky. p goes from 0, when it comes to a stand, to 1. Then the scene rests, and after that the next part arrives.
//   glow(part);                  part has position: relative, and nothing that cuts what stands above it.
//   stay(parts);                 keeps the visitor at the same place when the window gets another size.
// The scroll stays the browser's own. With less motion, and in a low window, nothing holds: paint(1) shows the end.
import { cells } from './diver.js';

/** Scenes hold under this condition. The style sheet of the site gives them their height under the same one. */
export const MOVES = matchMedia('(min-height: 620px) and (prefers-reduced-motion: no-preference)');
const part = (t, a, b) => Math.min(1, Math.max(0, (t - a) / (b - a)));
/** A scene that is taller than its window gets smaller type and less air until it fits, so its headline stays in view while it holds. --fit on its box says how small, from 1 down to this, and the style sheet of the site says what it makes smaller. */
const LEAST = .6;
/** A scene follows the scroll like an eye follows a hand: quickly, and never faster than the whole way in `pace` seconds. So people who fling through the page still see what happens. */
export const chase = (was, to, seconds, pace) => { const most = seconds / pace, v = was + Math.min(most, Math.max(-most, (to - was) * (1 - Math.exp(-seconds / .075)))); return Math.abs(to - v) < .0005 ? to : v; };
/** How much of the end of a scene the next part covers: its margin at the end is negative by as much. */
const covered = (e) => Math.max(0, -(parseFloat(getComputedStyle(e).marginBottom) || 0));

/** All scenes and glows of the page share one frame: first each one looks where it stands, and then each one paints. If one looked after another had painted, the browser would work out the whole page once more. look(now) returns what there is to paint. */
const due = new Set(), run = (f) => { try { f?.(); } catch (e) { reportError(e); } }; let turn = 0;
const soon = (look) => { due.add(look); turn ||= requestAnimationFrame((now) => { turn = 0; const all = [...due]; due.clear(); all.map((f) => f(now)).forEach(run); }); };
/** Calls f when nothing has called it for so many milliseconds. One clock runs, however often the scroll calls. */
const quiet = (f, ms) => { let last = 0, clock = 0; const look = () => { const left = Math.ceil(last + ms - performance.now()); clock = left > 0 ? setTimeout(look, left) : 0; if (!clock) f(); }; return () => { last = performance.now(); clock ||= setTimeout(look, ms); }; };
/** What is near the window hears the scroll, and nothing else does. */
const awake = new Set(), rested = quiet(() => { for (const e of awake) e.rests?.(); }, 320);
addEventListener('scroll', () => { for (const e of awake) e.moved(); }, { passive: true });

/** paint(p, enter, holds) hears how far a scene is each time that changes, how far it has come into the window, and if it holds at all: then its box is taller than what stands in it.
 * stops: the places where the scene has finished something, as a list or a function that gives one. A place can be a stretch, [from, to], where somebody reads and nothing plays on. When the scroll rests between two of them, the scene plays on to the next one, so nobody looks at half a sentence. The page itself does not move. What is left of the way then plays what is left of the scene.
 * pace: a scene never takes less than so many seconds for its whole way. own: how many seconds it takes when it plays by itself. rest: for how much of a window everything stands there before the next part covers it. still: the page stands still for the whole visit. need: by how many pixels the scene is too tall for the window, if that is not the height of .pin.
 * Returns a function that goes to the place of the scroll at once and paints again. */
export function hold(box, paint, { pace = 1.4, own = pace * 3, rest = .4, still = false, stops = [], need } = {}) {
  const pin = box.querySelector('.pin'), more = need ?? (() => pin.offsetHeight - (parseFloat(getComputedStyle(pin).minHeight) || innerHeight)), set = {}, write = (name, v) => { if (set[name] !== v) box.style.setProperty(name, set[name] = v); }, fit = (v) => write('--fit', `${v}`); let size = '', was = -1, goal = -1, from = 0, on = 0, alone = false, key = '', last = 0, near = false, known = null;
  /** What only another size changes. It is read when it is needed for the first time after that, and not in each frame. */
  const form = () => known ??= { top: parseFloat(getComputedStyle(pin).top) || 0, over: covered(box), high: box.offsetHeight, pin: pin.offsetHeight };
  const holds = () => MOVES.matches && form().high > form().pin + 40;
  /** Where the scene is for a place of the scroll. The scroll rested at `from`, and the scene has played on to `on`. */
  const place = (to) => !on ? to : to > from ? on + (to - from) * (1 - on) / (1 - from) : from ? to * on / from : on;
  /** The scene gets the size that fits. What is still too tall stands with its lower end in the window, at --top. What has data-leaves then goes out of the window as a whole, so no line stands there cut in half. Returns what sets --top. */
  const seat = () => {
    known = null; const at = (y) => () => { known = null; write('--top', `${y}px`); };
    if (still || !MOVES.matches || getComputedStyle(pin).position !== 'sticky') { size = ''; fit(1); return at(0); } const now = `${innerWidth} ${innerHeight}`;
    if (now !== size || more() > 0) { size = now; fit(1); if (more() > 0) { let low = LEAST, high = 1; for (let i = 0; i < 6; i++) { const m = (low + high) / 2; fit(m); if (more() > 0) high = m; else low = m; } fit(low); } }
    const s = getComputedStyle(pin), left = more(), ends = left > 0 ? [...pin.querySelectorAll('[data-leaves]')].map((e) => { let y = e.offsetHeight; for (let x = e; x && x !== pin; x = x.offsetParent) y += x.offsetTop; return y - parseFloat(s.paddingTop) + 20; }) : [];
    return at(left > 0 ? -(ends.find((y) => y >= left) ?? left) : 0);
  };
  const step = (now) => {
    const b = box.getBoundingClientRect(), { top, over, high, pin: stands } = form(), way = high - stands - over - (over && innerHeight * rest), tied = !still && MOVES.matches && way >= 40, to = tied ? part(top - b.top, 0, way) : 1, enter = tied ? part(innerHeight - b.top, innerHeight * .35, innerHeight) : 1;
    const jump = was < 0 || !tied || Math.abs(to - goal) * way > innerHeight * 1.2 || b.top > innerHeight || b.bottom < 0; if (jump || b.top > top + innerHeight * .15) on = 0; if (jump || Math.abs(to - goal) > .0005) alone = false; goal = to;  // a jump to another place is no fling, and shows its place at once
    const end = place(to); was = jump ? end : chase(was, end, Math.min(.05, last ? (now - last) / 1000 : .016), alone && end > was ? own : pace); last = was === end ? 0 : now;
    const fresh = key !== `${was} ${enter}`, held = fresh && holds(); key = `${was} ${enter}`; return () => { if (fresh) paint(was, enter, held); if (was !== end) draw(); };
  }, draw = () => soon(step), reseat = () => { const put = seat(); key = ''; draw(); return put; }, again = () => { seat()(); key = ''; was = -1; draw(); };  // it also draws while it is far away, so a jump never shows an old state
  const rests = () => { if (still || !MOVES.matches || goal < 0 || goal >= 1 || box.getBoundingClientRect().top > form().top + 2) return; const here = place(goal), all = typeof stops === 'function' ? stops() : stops, next = all.some((s) => here > (s[0] ?? s) - .006 && here < (s[1] ?? s) + .006) ? 0 : all.map((s) => s[0] ?? s).find((s) => s > here); if (next) { from = goal; on = next; alone = true; draw(); } };
  const me = { rests, moved: () => { draw(); if (!still) rested(); } };
  addEventListener('resize', () => { seat()(); draw(); }); MOVES.addEventListener('change', again); new IntersectionObserver((l) => { near = l.at(-1).isIntersecting; if (near) awake.add(me); else awake.delete(me); draw(); if (near) me.moved(); }, { rootMargin: '30% 0px' }).observe(box);  // a jump to this place has only one scroll event, and it comes before this
  // Somebody who goes through the page with the keyboard comes to a control that the next part already covers. Then the page goes to where the scene rests.
  box.addEventListener('focusin', (e) => { const next = box.getBoundingClientRect().bottom - covered(box); if (next < innerHeight && e.target.getBoundingClientRect().bottom > next && e.target.matches(':focus-visible')) scrollBy({ top: next - innerHeight, behavior: 'instant' }); });
  new ResizeObserver(() => soon(reseat)).observe(pin); new ResizeObserver(() => { known = null; draw(); }).observe(box); fit(1); addEventListener('beforeprint', () => { known = null; paint(1, 1, holds()); }); addEventListener('afterprint', again);  // paper shows the end, and a print does not wait for the next frame
  return again;
}

/** Another size of the window gives the page another length, for example when somebody turns a phone. The visitor then stays at the same place of the same part. parts: all that has a place of its own on the page, in the order of the page. The bar of a phone that comes and goes changes nothing here. */
export function stay(parts) {
  const LINE = 72, all = [...parts], probe = document.createElement('i'), shape = () => `${innerWidth} ${probe.offsetHeight} ${MOVES.matches}`; let was = '', place = null, end = 0;
  probe.setAttribute('aria-hidden', 'true'); probe.style.cssText = 'position:fixed;top:0;left:0;width:0;height:100svh;visibility:hidden'; document.body.append(probe); was = shape();
  const note = () => { if (was !== shape()) return; const e = all.findLast((x) => { const b = x.getBoundingClientRect(); return b.top <= LINE && b.bottom > LINE; }), b = e?.getBoundingClientRect(); place = scrollY > 2 && e ? [e, (LINE - b.top) / b.height] : null; };
  const back = () => { if (place) { const b = place[0].getBoundingClientRect(); scrollTo({ top: scrollY + b.top + place[1] * b.height - LINE, behavior: 'instant' }); } };
  const turned = () => { if (was === shape()) return; requestAnimationFrame(back); clearTimeout(end); end = setTimeout(() => { end = 0; back(); was = shape(); note(); }, 250); };  // once at once, and once more when everything has its new size
  const own = () => { if (end) { clearTimeout(end); end = 0; was = shape(); } };  // whoever goes on in between, with a link or with the scroll, is not brought back
  for (const e of ['click', 'wheel', 'touchmove']) addEventListener(e, own, { capture: true, passive: true });
  addEventListener('scroll', quiet(note, 120), { passive: true }); addEventListener('resize', turned); MOVES.addEventListener('change', turned);
}

/** Dots of Flame at the upper edge of a part that comes up over the page: close together at the edge, thin above it. They grow while the part rises. height: its share of the window, and most: its limit in pixels. On a phone it is half as high, because there it lies on the page and not on a scene that stands still. Leave that much room under the text above it. */
export function glow(part_, { height = .2, most = 190 } = {}) {
  const to = document.createElement('canvas'), x = to.getContext('2d'), less = matchMedia('(prefers-reduced-motion: reduce)'); let w = 0, h = 0, was = -1, picture, dots, rows;
  to.className = 'sc-glow'; to.setAttribute('aria-hidden', 'true'); part_.append(to);
  // The dots repeat after eight columns, so a row is eight bits. Only rows that got other dots are filled again.
  const step = () => {
    const s = less.matches ? .6 : part(innerHeight - part_.getBoundingClientRect().top, -h * .4, innerHeight * .8); if (s === was || !w) return; was = s; return () => {
      const top = .3 + .7 * s; let first = h, end = 0;
      for (let j = 0; j < h; j++) {
        const v = ((j + 1) / h - 1 + top) / top; let row = 0; if (v > 0) for (let a = 0; a < 8; a++) { const b = j & 7, q = a ^ b; if ((((q & 1) << 5) | ((b & 1) << 4) | (((q >> 1) & 1) << 3) | (((b >> 1) & 1) << 2) | (((q >> 2) & 1) << 1) | ((b >> 2) & 1)) / 64 < v * v * .94) row |= 1 << a; }
        if (row === rows[j]) continue; rows[j] = row; first = Math.min(first, j); end = j + 1; const from = j * w; for (let i = 0; i < w && i < 8; i++) dots[from + i] = row >> i & 1 ? 0xff3978ff : 0; for (let n = 8; n < w; n *= 2) dots.copyWithin(from + n, from, from + Math.min(n, w - n));
      }
      if (end) x.putImageData(picture, 0, 0, 0, first, w, end - first);
    };
  }, draw = () => soon(step), me = { moved: draw };
  new IntersectionObserver((l) => { if (l.at(-1).isIntersecting) awake.add(me); else awake.delete(me); draw(); }, { rootMargin: '80px 0px' }).observe(to);
  new ResizeObserver(() => { const W = part_.clientWidth, s = cells(to, W, Math.min(most, innerHeight * height * (innerWidth < 761 ? .5 : 1))); w = to.width = s.width; h = to.height = s.height; to.style.width = `${W}px`;  // a whole number of dots is a little wider than the part, and the style sheet cuts that off
    picture = x.createImageData(w, h); dots = new Uint32Array(picture.data.buffer); rows = new Uint8Array(h); was = -1; draw(); }).observe(part_);
}
