// Pinning: P turns it on and off (never while typing in a field), Escape closes the words, else turns it off. While on, a
// click on a part with an id asks for his words there instead of doing anything else; Enter sends them to the CEO the
// part belongs to through invoke("pin", {ceo, part, text}). The drops of every CEO's pins sit on their parts, in one
// layer over the column; a pin sent shows as "sent" until the book carries it. The DOM and invoke are here, pin.js is pure.
import {reach} from "./hold.js";
import {esc} from "./model.js";
import {drop, merged, next, shown, whose} from "./pin.js";

let on = false, ask = null, last = null, redraw = () => {};
const sent = new Map();  // ceo -> the pins sent from here that its book does not carry yet
const pinsOf = (m, ceo) => m.ceos.find(one => one.name === ceo)?.book?.pins ?? [];
const seen = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";
const copies = id => [...document.querySelectorAll?.("[data-pin]") ?? []].filter(el => el.dataset.pin === id && seen(el));
// A drop: the first copy. His words: the copy he clicked, known by whether it is in the project list and its rank among the
// copies on that same side, since a read of the board may show or hide a copy on the other side (a lane led by another need).
const listed = el => !!el.closest?.(".plist"), side = (all, el) => all.filter(one => listed(one) === listed(el));
const part = (id, mine) => { const all = copies(id); return (mine ? all.filter(el => listed(el) === mine.listed)[mine.nth] : null) ?? all[0]; };

// Each CEO's book with the pins sent here merged in; a pin its book now carries is no longer kept apart.
export function carry(m) {
  for (const one of m.ceos) {
    const book = one.book?.pins ?? [], mine = (sent.get(one.name) ?? []).filter(pin => !book.some(b => b.id === pin.id));
    sent.set(one.name, mine);
    if (one.book) one.book = {...one.book, pins: merged(book, mine)};
  }
  return m;
}

// After each draw: the drops layer, and the words he is typing, both placed on their parts; place() again once these moved.
export function pinned(m, now) {
  last = {m, now};
  const col = document.querySelector("#main .col");
  if (typeof col?.querySelector !== "function") return;
  col.insertAdjacentHTML("beforeend", `<div class="drops"></div>${ask ? `<div class="pinask">${drop({id: ask.n, state: "open"})}${
    ""}<input type="text" placeholder="One line" autocomplete="off" spellcheck="false">${ask.error ? `<div class="terr">${esc(ask.error)}</div>` : ""}</div>` : ""}`);
  place();  // placed first: a field focused where it is not yet placed would scroll the window to it
  const field = col.querySelector(":scope > .pinask input");
  if (field) field.value = ask.typed;
  if (field && !document.activeElement?.closest?.("#side")) field.focus({preventScroll: true});  // never out of the chat beside the dashboard
}
export function place() {
  const col = document.querySelector("#main .col"), layer = col?.querySelector(":scope > .drops");
  if (!layer || !last) return;
  const box = col.getBoundingClientRect(), list = col.querySelector(".plist")?.getBoundingClientRect(), count = new Map(), tips = [];
  const at = (where, mine) => {  // the next tip on a part: its top edge's middle, then 26 px further right for each pin before
    const el = part(where, mine), r = el?.getBoundingClientRect();  // in the list a drop needs its part's top shown, his words any of it
    if (!r || !(r.width || r.height) || (list && el.closest(".plist") && (r.top > list.bottom || (mine ? r.bottom <= list.top + .5 : r.top < list.top - .5)))) return null;
    const k = count.get(where) ?? 0;
    count.set(where, k + 1);
    return {x: r.left - box.left + r.width / 2 + 26 * k, y: r.top - box.top, under: r.bottom - box.top};
  };
  const all = last.m.ceos.flatMap(one => pinsOf(last.m, one.name).filter(pin => shown(pin, last.now)).map(pin => [one.name, pin]));
  for (const [ceo, pin] of all.sort((a, b) => a[1].id - b[1].id)) {
    const tip = at(pin.where);
    if (tip) tips.push(drop(pin, ` data-where="${esc(pin.where)}" data-ceo="${esc(ceo)}" style="left:${tip.x}px;top:${tip.y}px"`));
  }
  layer.innerHTML = tips.join("");
  const words = col.querySelector(":scope > .pinask"), tip = ask && at(ask.where, ask.mine);  // the words: under the part, the new drop's tip 11 px in
  if (words) Object.assign(words.style, tip ? {display: "", left: `${Math.max(0, Math.min(tip.x - 11, box.width - 300))}px`, top: `${tip.under + 8}px`}
    : {display: "none"});
}

async function send(mine) {
  const text = mine.typed.trim();
  if (!text || mine.busy) return;
  Object.assign(mine, {busy: true, error: text.length > 2000 ? "a pin's words are 1 to 2,000 characters" : null});
  try {
    if (mine.error) return;
    const out = String(await reach("pin", {ceo: mine.ceo, part: mine.where, text}));
    const id = Number(out.split("\n").map(l => l.trim()).filter(Boolean).pop());
    if (!(Number.isInteger(id) && id > 0)) throw new Error(`no pin number came back: ${out.trim() || "nothing"}`);
    sent.set(mine.ceo, [...(sent.get(mine.ceo) ?? []), {id, where: mine.where, words: text, at: new Date().toISOString(), state: "open"}]);
    if (ask === mine) ask = null;
  } catch (why) {
    mine.error = String((why && why.message) || why);
  } finally {
    mine.busy = false;
    redraw();
  }
}

const turn = value => { on = value; ask = on ? ask : null; document.documentElement.toggleAttribute("data-pinning", on); };
export const start = draw => { redraw = draw; };  // view.js's draw, run after each change here
// Bound as this module loads, before view.js binds its own: Escape while pinning is pinning's alone.
document.addEventListener("keydown", event => {
  const typing = !!event.target?.closest?.("input, textarea, select, [contenteditable]");
  if (event.key === "Enter" && !event.isComposing && ask && event.target.matches?.(".pinask input")) return send(ask);
  if (event.key === "Escape" && (on || ask)) {
    event.stopImmediatePropagation();
    ask ? (ask = null) : turn(false);
    return redraw();
  }
  if ((event.key === "p" || event.key === "P") && !typing && !event.metaKey && !event.ctrlKey && !event.altKey) { turn(!on); redraw(); }
});
document.addEventListener("click", event => {  // capture: a pinned part's click is his pin's alone
  const hit = on && event.target?.closest?.("[data-pin]");
  if (!hit || !last) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  const where = hit.dataset.pin, ceo = whose(where);
  ask = {where, ceo, mine: {listed: listed(hit), nth: Math.max(0, side(copies(where), hit).indexOf(hit))}, n: next(pinsOf(last.m, ceo)), typed: "", error: null, busy: false};
  redraw();
}, true);
document.addEventListener("input", event => { if (ask && event.target.matches?.(".pinask input")) ask.typed = event.target.value; });
document.addEventListener("scroll", place, true);
window.addEventListener("resize", place);
