// The light behind the glass (front.css's body::before) rests; board news, a piece merged or a need or an ask not there
// before, sends it on one drift of a few seconds from where it rests to its next place, where it stays. Nothing of it runs
// at rest: the glass above is blurred again on every frame the light moves.
import {readable} from "./calm.js";

const DRIFT = 8000, EASE = "cubic-bezier(.45, 0, .55, 1)";  // still at both ends
const PLACES = ["none", "translate(1.6%, -1.3%) rotate(2deg) scale(1.03)", "translate(-1.3%, 1.5%) rotate(-1.6deg) scale(1.02)"];
const last = new Map();  // each CEO as last read: {merged: pieces by intent, needs, asks}; the first two null until its book is read
let at = 0, moving = null, owed = false;

const count = value => (Number.isInteger(value) ? value : 0);
// Whether this read of the board brings news over the reads before it. A CEO, or a book, read for the first time brings
// none, and one that could not be read this time keeps what it had, so its return brings none either.
export function news(m) {
  let found = false;
  for (const one of m.ceos) {
    const was = last.get(one.name), book = readable(one.book) ? one.book : null;
    const asks = new Set(one.desk.asked.map(ask => JSON.stringify([ask.slug, ask.question])));
    const needs = book && new Set(book.needs.map(need => need.id ?? need.what));
    const pieces = book && [...book.intents.map(i => [i.intent, count(i.merged)]), ["", count(book.fixes?.built)]];
    if (was) found ||= [...asks].some(ask => !was.asks.has(ask));
    if (was?.merged && book) found ||= [...needs].some(need => !was.needs.has(need)) || pieces.some(([key, n]) => n > (was.merged.get(key) ?? 0));
    last.set(one.name, {asks, needs: needs ?? was?.needs ?? null, merged: book ? new Map(pieces) : was?.merged ?? null});
  }
  return found;
}

const rest = place => document.body.style.setProperty("--light", place);
const now = () => getComputedStyle(document.body, "::before").transform;
// Hidden, or motion turned off, in the middle of a drift: the light rests where it stands.
function stop() {
  if (!moving) return;
  rest(now());
  moving.cancel();
  moving = null;
}
// After each read of the board. News that comes while the window is hidden moves the light once he is back; news that
// comes during a drift is told by that drift.
export function light(m) {
  owed = news(m) || owed;
  if (!owed || document.hidden) return;
  owed = false;
  if (moving || !document.body?.animate) return;  // a page with no body to move, as a test's
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  if (still.matches) return;
  const from = now();
  rest(PLACES[at = (at + 1) % PLACES.length]);  // its place already, so the drift's end changes nothing
  const mine = moving = document.body.animate([{transform: from}, {transform: PLACES[at]}], {pseudoElement: "::before", duration: DRIFT, easing: EASE});
  mine.addEventListener("finish", () => { if (moving === mine) moving = null; });
  still.addEventListener("change", stop, {once: true});
  document.addEventListener("visibilitychange", stop);
}
