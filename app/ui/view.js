// The CEO app's view: it draws what model.js returns and decides nothing. It reaches Rust only through
// window.__TAURI__.core.invoke: invoke("feed") reads the board, again every 30 seconds and whenever the window comes
// back to the front. The wall of numbers is wall.js's, and a tap on a tile opens that CEO's plan over it (plan.js); the
// theme follows the system's. A thumb goes to Rust as invoke("thumb", {line}), which adds that line to thumbs.jsonl. A
// sheet's button types its message (talk.js) in that CEO's chat by invoke("chat_panes") and invoke("chat_type"), else
// copies it by invoke("chat_copy"); nothing is sent, filed or signed: the owner presses Enter in the chat himself.
import {ago, clock, day, model, thumbLine} from "./model.js";
import {plan} from "./plan.js";
import {message, route, said} from "./talk.js";
import {desk, esc} from "./wall.js";

const PULL = 30 * 1000;
let shown = "all", tab = "desk", seen = null, asked = 0, drawn = null, box = null;
const thumbs = new Map();  // each CEO's last saved thumb and what it says of it, while the app runs
const talks = new Map();  // each CEO's line of what its last pressed button did, while the app runs
const presses = new Map();  // each CEO's presses, numbered: only the newest one's line is kept
const folds = new Map();  // each CEO's folds the owner opened or closed, by key, while the app runs: a redraw keeps them
const dark = window.matchMedia("(prefers-color-scheme: dark)");

const $ = id => document.getElementById(id);

async function load() {
  const mine = ++asked;
  let feed;
  try {
    const tauri = window.__TAURI__;
    if (!(tauri && tauri.core)) throw new Error("this page runs inside the CEO app, which hands it the status files");
    feed = JSON.parse(await tauri.core.invoke("feed"));
  } catch (why) {
    feed = {dir: "", files: [], error: String((why && why.message) || why)};
  }
  if (mine !== asked) return;  // a later read is under way, and it draws
  seen = feed;
  draw();
}

function draw() {
  if (seen === null) return;
  const now = Date.now(), m = drawn = model(seen, now);
  if (!m.ceos.some(one => one.name === shown)) shown = "all";
  const one = m.ceos.find(row => row.name === shown), was = document.querySelector("aside[data-view]");
  const same = was && was.dataset.view === shown, kept = $("scroll") ? $("scroll").scrollTop : 0, top = same ? was.scrollTop : 0;
  const focused = !one && document.activeElement?.closest("[data-ceo], [data-door]");  // a door the keyboard is on stays on it
  $("main").innerHTML = desk(m, trouble(m), one ? plan(one, notes(one, now) + thumbed(one.name) + talked(one.name), !same, foldsOf(one.name)) : "", tab);
  $("scroll").scrollTop = kept;
  if (one) document.querySelector("aside[data-view]").scrollTop = top;
  if (focused) document.querySelector(focused.dataset.ceo === undefined ? "[data-door]" : `[data-ceo="${CSS.escape(focused.dataset.ceo)}"]`)?.focus();
}

const foldsOf = name => folds.get(name) || folds.set(name, new Map()).get(name);
// A fold the owner opens or closes, kept by the key plan() draws it under (one inside an intent carries the intent's key).
// A details drawn open fires toggle too: that one changes nothing unless the owner already set the fold.
document.addEventListener("toggle", event => {
  const fold = event.target, view = fold.closest?.("aside[data-view]");
  if (!view || !fold.matches("details[data-fold]")) return;
  const outer = fold.parentElement.closest("details[data-fold]"), mine = foldsOf(view.dataset.view);
  const key = outer ? `${fold.dataset.fold}@${outer.dataset.fold}` : fold.dataset.fold;
  if (fold.open !== (fold.dataset.drawn === "open") || mine.has(key)) mine.set(key, fold.open);
}, true);

// A notice above the totals when the board itself is missing or cannot be read.
function trouble(m) {
  if (m.error) return `<div class="note bad"><b>The status files cannot be read.</b> ${esc(m.error)}</div>`;
  if (!m.ceos.length && !m.unreadable.length) {
    return `<div class="note"><b>No status file yet.</b> <code>${esc(m.dir)}</code> holds none; the pull
      (<code>tools/fleet.py pull</code>) writes one for each CEO.</div>`;
  }
  return "";
}

// What the sheet says first of a CEO the desk cannot vouch for: not reached, offline, or run records unreadable.
function notes(one, now) {
  return (!one.reached ? `<div class="note"><b>${esc(one.name)} has not answered.</b> The desk has had no answer from it ${one.answered === null
      ? "yet" : `since ${day(one.answered)}, ${clock(one.answered)} (${ago(one.answered, now)})`}. The orders below are as it last answered.</div>`
    : one.online ? "" : `<div class="note"><b>${esc(one.name)} is offline.</b> ${one.tick === null ? "Its status file holds no tick."
      : `Its last tick was ${day(one.tick)}, ${clock(one.tick)} (${ago(one.tick, now)}).`} The orders below are as it left them.</div>`)
    + (one.bad ? `<div class="note bad"><b>${one.bad} of its run records cannot be read.</b> Its status file names them; the kernel reads them as none.</div>` : "");
}

// The owner's two thumbs on what the desk shows for one CEO, and what the sheet says of the last one saved.
const THUMBS = [["up", "I understand"], ["down", "I don't"]];
const SAID = {up: "Noted. Work is ongoing.", down: "Saved with what the desk showed. You may prompt this CEO."};
function thumbed(name) {
  const kept = thumbs.get(name) || {pressed: null, said: ""};
  return `<div class="thumbs" data-thumbs="${esc(name)}">${THUMBS.map(([thumb, words]) => `<button class="cz-btn"
    data-thumb="${thumb}" aria-pressed="${kept.pressed === thumb}">${words}</button>`).join("")}<p data-said>${esc(kept.said)}</p></div>`;
}
// A thumb saved with that CEO's row of the model last drawn; once Rust has it the sheet shows it pressed, else says why not.
async function thumb(name, pressed, note) {
  const one = drawn && drawn.ceos.find(row => row.name === name);
  try {
    if (!one) throw new Error(`the desk shows no ${name}`);
    await window.__TAURI__.core.invoke("thumb", {line: thumbLine(one, pressed, note, Date.now())});
    thumbs.set(name, {pressed, said: SAID[pressed]});
  } catch (why) {  // the pressed state read now, not at the press: a save that landed meanwhile stays pressed
    thumbs.set(name, {pressed: (thumbs.get(name) || {pressed: null}).pressed, said: `Not saved: ${String((why && why.message) || why)}`});
  }
  draw();
}
// "I don't" first asks what did not work, in a box over the page that a redraw of #main leaves open.
function ask(name) {
  box = Object.assign(document.createElement("div"), {className: "tb-scrim", innerHTML: `<div class="tb-box" role="dialog"
    aria-modal="true" aria-labelledby="tb-title"><h2 id="tb-title">What didn't work?</h2><p>Paste or type, or leave it empty.
    It is saved with what the desk showed for ${esc(name)}.</p><textarea rows="5" placeholder="Paste or type…"></textarea>
    <div class="cz-row"><button class="cz-btn" data-tb="cancel">Cancel</button><button class="cz-btn" data-tb="send">Send</button></div></div>`});
  box.dataset.name = name;
  document.body.append(box);
  box.querySelector("textarea").focus();
}
// What the sheet says, under the thumbs, of the last button pressed for this CEO.
const talked = name => talks.has(name) ? `<div class="note" data-talk-said>${esc(talks.get(name))}</div>` : "";
const why = error => String((error && error.message) || error);
// A button's message typed in that CEO's chat, found among herdr's panes; else, or when typing fails, copied.
async function talk(name, kind, data) {
  const text = message(kind, data), mine = (presses.get(name) || 0) + 1, host = drawn?.ceos.find(row => row.name === name)?.host ?? "";
  if (!text) return;
  presses.set(name, mine);
  const invoke = (command, args) => window.__TAURI__.core.invoke(command, args);
  let routed = {session: null, target: null, found: []}, failure = "", typed = false, more = "";
  try {
    const panes = JSON.parse(await invoke("chat_panes"));
    routed = route(panes, name);
    failure = panes.error || "";
  } catch (error) {
    failure = why(error);
  }
  if (routed.session && !failure) {
    try {
      await invoke("chat_type", {session: routed.session, target: routed.target, text});
      typed = true;
    } catch (error) {
      failure = why(error);
    }
  }
  if (!typed) {
    try {
      await invoke("chat_copy", {text});
    } catch (error) {
      more = ` Could not copy it either: ${why(error).replace(/[\s.]+$/, "")}.`;
    }
  }
  if (presses.get(name) !== mine) return;  // a later press is under way, and it says
  talks.set(name, said(name, host, routed, failure) + more);
  draw();
}
function unask() {
  box?.remove();
  box = null;
}

function look() {
  document.documentElement.dataset.theme = dark.matches ? "dark" : "light";
}
function open(name) {
  if (name === undefined || name === shown) return;
  shown = name;
  draw();
}

document.addEventListener("click", event => {
  if (box && (event.target === box || event.target.closest("[data-tb]"))) {
    const {name} = box.dataset, note = box.querySelector("textarea").value, send = event.target.closest('[data-tb="send"]');
    unask();
    return send ? thumb(name, "down", note) : undefined;
  }
  const hand = event.target.closest("[data-thumbs] [data-thumb]");
  if (hand) {
    const name = hand.closest("[data-thumbs]").dataset.thumbs;
    return hand.dataset.thumb === "up" ? thumb(name, "up", "") : ask(name);
  }
  const button = event.target.closest("aside[data-view] [data-talk]");  // a sheet's button: never a tile, never a close
  if (button) return talk(button.closest("aside[data-view]").dataset.view, button.dataset.talk, button.dataset);
  const tabbed = event.target.closest("[data-tab]");  // Desk or Jobs, in the header
  if (tabbed) {
    tab = tabbed.dataset.tab;
    return draw();
  }
  // The sheet's close button and the dim beside it close it; a click on a tile, or on the need-you door, opens the plan
  // it names. Both are buttons, so Enter and Space click them.
  const door = event.target.closest("[data-ceo]:not([data-unreadable]), [data-door]");
  open(event.target.closest("[data-close]") ? "all" : door ? door.dataset.ceo ?? door.dataset.door : undefined);
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && box) unask();  // Escape closes the box and never the sheet behind it
  else if (event.key === "Escape") open("all");
});
dark.addEventListener("change", look);
look();
document.addEventListener("visibilitychange", () => document.hidden || load());
window.addEventListener("focus", load);
setInterval(load, PULL);
load();
