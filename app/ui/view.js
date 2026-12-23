// The CEO app's view: it draws the calm column (calm.js) from what model.js returns and decides nothing. It reaches Rust
// only through window.__TAURI__.core.invoke: invoke("feed") reads the board, again every 10 seconds (PULL) and whenever the
// window comes back to the front; invoke("open_link", {url}) opens a need's one link; invoke("remove", {project, intent,
// word}) removes an intent or an old project on the word he typed (remove.js); his line to a CEO, and a
// press on one, open the conversation with it, a page of its own over this one or beside it (side.js); invoke("pin", {ceo, part, text}) leaves his pin
// on a part (pinning.js), whose drops are placed after each draw; invoke("staff_run", {ceo, name, line}) runs the open
// member on his line, after which alone invoke("staff", {ceo}) reads that project's staff, shown until a newer board comes;
// invoke("staff_made", {ceo, name}) opens what it made and invoke("staff_dismiss", {ceo, name}) lets it go, read likewise, as when one
// is added (assign.js). All he opened, folded, typed, picked, sent or pinned stays, and so do the keyboard and the scroll; what Rust
// answers while his mouse button is down is taken once the press is over (hold.js: reach, still).
import {answered, begin as sheet, follow, taken} from "./press.js";  // before all that listens: its sheet hears a press and a key first
import {arrived, begin as adding} from "./assign.js";
import {esc, model} from "./model.js";
import {calm} from "./calm.js";
import {ask, going, hide, key, keys, menu, ready} from "./remove.js";
import {begin, open as converse, send as say_to, showing, unsent as failed} from "./side.js";  // before pinning.js: it hears a key first
import {home, line} from "./tell.js";
import {carry, pinned, place, start} from "./pinning.js";
import {chat, members, newest} from "./staff.js";
import {planets} from "./planet.js";
import {failed as whether, hold, reach, still} from "./hold.js";
import {light} from "./light.js";
import {drew, left, returned, unseen, watch} from "./since.js";

const PULL = 10 * 1000, AGES = 30 * 1000;  // the board is read this often; a page nothing changed on is drawn anew for its ages this often
let seen = null, asked = 0, said = null, aged = 0;  // said: all the last read said but its ages; aged: when the page was last drawn
const bare = ({tick, answered, age, ...one}) => one;
const says = m => JSON.stringify([m.dir, m.error, m.ceos.map(bare), m.unreadable.map(bare)]);
// What he opened: one project at most, more the rest of it, the lanes and the old CEOs unfolded.
const ui = {open: new Set(), more: false, lanes: new Set(), olds: false};
// The one row whose "…" was pressed: {k, kind, proj, what, title, step: menu | ask | said, typed, text}; the rows leaving,
// by key: {text, out}; the keys gone, hidden until a read of the board no longer lists them.
let del = null, focus = false, drawn = null;
// The line: whom he picked in the chooser {ceo, to: null}, the chooser open, what he typed, the CEO the line was kept on.
const say = {pick: null, menu: false, typed: "", kept: null, member: null};
// Whom the line goes to (order 968, Table A): the open member, else the CEO he picked, else the CEO it was kept on, else
// home() of the rows he opened; ceoOf is that CEO alone, a member's too. fresh: a read of the board not drawn yet;
// went: the CEO the line went to at the last draw.
const ceoOf = m => (say.member ? {ceo: say.member.ceo, to: null} : say.pick ?? {ceo: say.kept ?? home(m, ui.open), to: null});
const whom = m => (say.member ? {ceo: say.member.ceo, to: say.member.name} : ceoOf(m));
let fresh = false, went = null, grown = false;
const leaving = new Map(), gone = new Set();
// The staff is the board's. told: what each project's newest read since said, {staff, at: its board's time then, mine: the read's
// number}; each member's lines under way and what failed, and why what it made was not opened, by run key; the open member
// {ceo, name} is say.member.
const told = new Map(), runs = new Map(), notes = new Map(), rk = (ceo, name) => `${ceo}\n${name}`;
const crew = ceo => drawn?.ceos.find(one => one.name === ceo)?.staff ?? [];
let reads = 0;

const $ = id => document.getElementById(id);

// poll: by the clock alone, so what he sees is drawn anew only when the read says something else, or its ages are old.
async function load(poll) {
  const mine = ++asked;
  let feed;
  try {
    const tauri = window.__TAURI__;
    if (!(tauri && tauri.core)) throw new Error("this page runs inside the CEO app, which hands it the status files");
    feed = JSON.parse(await reach("feed"));
  } catch (why) {
    feed = {dir: "", files: [], error: String((why && why.message) || why)};
  }
  if (mine !== asked) return;  // a later read is under way, and it draws
  const was = said;
  [seen, said] = [feed, says(model(feed, Date.now()))];
  if (poll !== true || said !== was || Date.now() - aged >= AGES) { fresh = true; draw(); }
  light(drawn);
  drew(drawn.ceos);
}
function read(ceo) {  // a failed read changes nothing, nor does one that a later read has overtaken
  const mine = ++reads;
  return reach("staff", {ceo}).then(text => {
    const staff = members(String(text));
    if (!staff || told.get(ceo)?.mine > mine) return;
    told.set(ceo, {staff, at: Math.max(drawn.ceos.find(one => one.name === ceo)?.answered ?? 0, told.get(ceo)?.at ?? 0), mine}); draw();
  }, () => {});
}

// look: after a press, brings what it opened into sight once the page is drawn, before anything slides.
function draw(look) {
  if (seen === null) return;
  const now = aged = Date.now(), m = carry(model(seen, now)), listed = keys(m);
  for (const one of m.ceos) {
    Object.assign(one, {staff: answered(newest(one, told.get(one.name))), fresh: unseen(one)});
    if (Array.isArray(one.book?.needs)) one.book.needs = one.book.needs.filter(n => n?.kind !== "press" || !taken(one.name, n.id));
  }
  const writing = !!document.activeElement?.matches?.("#main .give input");
  for (const k of gone) listed.has(k) || gone.delete(k);
  drawn = m;
  if (fresh) [fresh] = [false, board(m)];
  if (say.member && !crew(say.member.ceo).some(one => one.name === say.member.name)) shut(true);  // it was let go
  const w = whom(m);
  const at = went = w.ceo, staff = crew(at);  // the line's project, its staff
  const open = say.member?.name ?? null, talking = open !== null;
  const one = staff.find(s => s.name === open);
  const run = {...runs.get(rk(at, open)) ?? {pending: null, failed: null}, note: notes.get(rk(at, open))}, aim = {...say, pick: w};
  const hand = hold([...ui.open, ui.more, talking].join("\n")), busy = (ceo, name) => !!runs.get(rk(ceo, name))?.going;
  const field = lay(trouble(m) + calm(hide(m, gone), now, {...ui, member: say.member, busy}), line(m, ui.open, aim,
    {at, names: staff.map(s => s.name), chat: one ? chat(one, run) : ""}));
  $("main").classList?.toggle("grow", !grown && !document.hidden && !!document.hasFocus?.());  // bars grow once, at rest after
  grown = true;
  document.querySelector("#main .col")?.classList.toggle("talking", talking);
  if (writing) field.focus?.();
  for (const {ceo, failed: {text, why}} of failed()) document.querySelector(".say")?.insertAdjacentHTML("beforeend", `<div class="terr">Unsent to ${esc(ceo)}'s CEO: ${esc(text)} (${esc(why)})</div>`);

  for (const [k, one] of leaving) leave(rowOf(k), one);
  const row = del && rowOf(del.k);
  if (row && del.step === "menu") row.insertAdjacentHTML("beforeend", menu());
  if (row && del.step === "said") row.insertAdjacentHTML("afterend", `<div class="said">${esc(del.text)}</div>`);
  if (row && del.step === "ask") row.insertAdjacentHTML("afterend", ask(del.kind, del.proj, del.title));
  const typed = row && del.step === "ask" ? Object.assign(row.nextElementSibling.querySelector("input"), {value: del.typed}) : null;
  if (typed) mark(typed);
  hand.back();  // after the menu is in: a list that ends in it keeps its scroll on each redraw
  look?.();
  pinned(m, now);  // on the list as it shows: a pin sent and not in the book yet is kept across each read
  if (del?.step !== "menu") hand.move(place);  // last: a drop is placed on a part at rest, and a menu opens over parts at rest
  follow();
  planets($("main"));  // the last of all: however long new ones take to paint, the slide still begins at its beginning
  for (const one of m.ceos) arrived(one.name, one.staff);
  if (!row) return;
  // A menu just opened under the list's last row would hang below what shows: the list scrolls just enough to show it.
  if (del.step === "menu" && del.fresh) {
    del.fresh = false;
    row.querySelector(".mmenu").scrollIntoView({block: "nearest"});
  }
  if (!typed) return;
  if (focus) typed.focus();
  focus = false;
}
// The page and his line drawn, his field returned. A field whose text the page leaves alone stays the same one, and never
// leaves the document: the browser's undo of what he typed goes with it. A text set here has a new field, with no undo.
function lay(page, words) {
  const main = $("main"), his = document.querySelector("#main .give input"), same = !!his && his.value === say.typed;
  const next = same && main.cloneNode ? main.cloneNode(false) : main;
  next.innerHTML = page;
  (next === main ? document.querySelector("#main .col") : next.querySelector(".col"))?.insertAdjacentHTML("beforeend", words);
  const blank = next === main ? document.querySelector("#main .give input") : next.querySelector(".give input");
  if (same && blank && next !== main) graft(main, next, his, blank);
  else if (next !== main) main.replaceChildren(...next.childNodes);  // no line to draw now
  else if (same && blank && blank !== his) blank.replaceWith(his);  // a page with no tree to clone, as a test's: put back whole
  return Object.assign((same && blank ? his : blank) ?? {}, same ? {} : {value: say.typed});
}
// next's nodes in place of old's, all but those his field is in: these stay, take their new attributes and are drawn within.
function graft(old, next, his, blank) {
  const kept = [...old.childNodes].find(n => n.contains(his)), nodes = [...next.childNodes], at = nodes.findIndex(n => n.contains(blank));
  for (const n of [...old.childNodes]) if (n !== kept) n.remove();
  kept.before(...nodes.slice(0, at));
  kept.after(...nodes.slice(at + 1));
  if (kept === his) return;
  for (const {name} of [...kept.attributes]) if (!nodes[at].hasAttribute(name)) kept.removeAttribute(name);
  for (const {name, value} of nodes[at].attributes) kept.setAttribute(name, value);
  graft(kept, nodes[at], his, blank);
}
// A read of the board: a member, pick or kept CEO whose status file is gone from it is dropped; with none of them, a line
// typed or a conversation open over the page keeps the line on the CEO it went to before.
function board(m) {
  const on = ceo => m.ceos.some(one => one.name === ceo);
  if (say.member && !on(say.member.ceo)) shut();
  if (say.pick && !on(say.pick.ceo)) say.pick = null;
  if (say.kept && !on(say.kept)) say.kept = null;
  else if (!say.member && !say.pick && !say.kept && (say.typed.trim() || showing()) && on(went)) say.kept = went;
}
// He opened or closed a project's row: the kept CEO is dropped, and the open member closed unless its project stays the line's.
function rowed() {
  say.kept = null;
  if (say.member && drawn && say.member.ceo !== (say.pick?.ceo ?? home(drawn, ui.open))) shut();
}

// Each row by its "…", and what a press does to it.
const keyOf = b => key(b.dataset.kind, b.dataset.proj, b.dataset.what);
const rowOf = k => [...document.querySelectorAll("#main .more")].find(b => keyOf(b) === k)?.parentElement;
const leave = (row, one) => row && Object.assign(row, {className: `${row.className} going${one.out ? " out" : ""}`,
  innerHTML: `<span class="gone">${esc(one.text)}</span>`});
const mark = typed => { typed.nextElementSibling.disabled = !ready(typed.value);  // the .kill after the input
  typed.closest(".confirm").classList.toggle("typing", typed.value !== ""); };
function deleting(pressed) {
  if (pressed.matches(".more")) {
    const k = keyOf(pressed), {kind, proj, what} = pressed.dataset, title = pressed.parentElement.querySelector(".t, .pn").textContent;
    del = del?.step === "menu" && del.k === k ? null : {k, kind, proj, what, title, step: "menu", fresh: true};
  } else if (pressed.matches(".mdel")) [del, focus] = [{...del, step: "ask", typed: ""}, true];
  else if (pressed.matches(".confirm .cancel")) del = null;
  else if (pressed.matches(".confirm .kill")) send(del);
  else return false;
  return true;
}
function send(it) {
  const one = {text: going(), out: false};
  leaving.set(it.k, one); del = null;
  reach("remove", {project: it.proj, intent: it.kind === "intent" ? it.what : "",
    word: it.typed.trim()}).then(said => {
    one.text = String(said);
    draw();
    setTimeout(() => {
      one.out = true;
      rowOf(it.k)?.classList.add("out");
      setTimeout(() => still().then(() => { leaving.delete(it.k); gone.add(it.k); draw(); load(); }), 450);
    }, 2600);
  }, why => {
    leaving.delete(it.k);
    [del, focus] = [{...it, step: "said", text: String((why && why.message) || why)}, false];
    draw();
  });
}

// What the open member made, opened; why not, kept in its button's title.
function made({ceo, name}) {
  notes.delete(rk(ceo, name));
  reach("staff_made", {ceo, name})
    .catch(why => { notes.set(rk(ceo, name), `Not opened: ${String((why && why.message) || why)}`); draw(); });
}
// His line to a CEO goes at once and opens the conversation with it (side.js); a press on a member there opens that member's chat here.
function tell() {
  if (say.member) return order(say.member);
  const text = say.typed.trim(), {ceo} = drawn ? ceoOf(drawn) : {}; if (!text || !ceo) return;
  say.typed = ""; say_to(ceo, text); draw(); meet(ceo, "#main .give input");
}
const meet = (ceo, from) => converse(ceo, () => crew(ceo), from);
sheet({draw, read, staff: crew}); adding({read});
begin({draw, member(ceo, name) {
  shut(); [say.pick, say.kept, say.member] = [null, ceo, {ceo, name}]; back(ceo, name); draw(sight);
}});
// Each line to the open member runs at once, sent while any is under way (the newest shown); once a run returns,
// its members are read again, or what failed is said (order 968, Table B): its line held apart in the chat, each refused
// line on its own, until the field is free (blank, the member open); then the oldest comes back to the field, one at a
// time. What he typed always stays his: a held line never replaces it nor is joined to it.
function order({ceo, name}) {
  const text = say.typed.trim(), run = runOf(ceo, name);
  if (!text) return;
  Object.assign(run, {lines: [...run.lines, text], pending: text, failed: null});
  run.going += 1; say.typed = ""; back(ceo, name); draw();
  for (const wait of [2, 8, 30]) setTimeout(() => run.going && read(ceo), wait * 1000);  // that it is at work is the record's to say
  reach("staff_run", {ceo, name, line: text}).finally(() => {
    run.going -= 1; draw();  // the member is at work no longer, however long the read after it takes
  }).then(() => read(ceo), why => {
    run.failed = whether(why);
    run.held.push(text); back(ceo, name); read(ceo);
  }).then(() => { run.lines.splice(run.lines.indexOf(text), 1); run.pending = run.lines.at(-1) ?? null; draw(); });
}
const runOf = (ceo, name) => runs.get(rk(ceo, name)) ?? runs.set(rk(ceo, name), {pending: null, failed: null, lines: [], held: [], going: 0}).get(rk(ceo, name));
// The open member let go, in one call however often he presses; else he reads in its chat why not.
async function letgo({ceo, name}, run = runOf(ceo, name)) {
  if (run.leaves) return;
  Object.assign(run, {leaves: true, failed: null}); draw();
  await reach("staff_dismiss", {ceo, name}).then(said => told.set(ceo, {staff: crew(ceo).filter(one => one.name !== name),
    at: Date.parse(JSON.parse(said).at), mine: ++reads}), why => { run.failed = whether(why); });  // a board from before that moment still lists it
  run.leaves = false; draw(); read(ceo);
}
// A free field takes that member's oldest held line, its blanks replaced; true when it did.
function back(ceo, name) {
  const run = runs.get(rk(ceo, name));
  if (!run?.held.length || say.typed.trim() || say.member?.ceo !== ceo || say.member.name !== name) return false;
  say.typed = run.held.shift();
  return true;
}
// The open member closed: its held lines stay, what failed is forgotten unless one is held. Closed by him (by), the line
// is kept on its project's CEO across reads of the board that reorder the column.
function shut(by = false) {
  const run = say.member && runs.get(rk(say.member.ceo, say.member.name));
  if (run && !run.held.length) run.failed = null;
  if (by && say.member) say.kept = say.member.ceo;
  say.member = null;
}
// The chip opens the chooser, an item picks, a click elsewhere closes it; a staff item or an agent of the open project (.mate)
// opens that member, a press on the open agent closes it, one on the project's CEO opens the conversation and leaves the line as it is.
document.addEventListener("click", event => {
  const hit = event.target.closest?.(".give button.to, .chooser .ch, .give .kbd, .place .mate, .mchat .bye, .mchat .pill");
  if (hit?.matches(".kbd")) return tell();
  if (hit?.matches(".pill")) return made(say.member);
  if (hit?.matches(".bye")) return letgo(say.member);
  if (!hit && !say.menu) return;
  if (hit?.matches(".mate:not([data-mate])")) { say.menu = false; draw(); return meet(hit.dataset.ceo, ".place .mate:not([data-mate])"); }
  const mate = !!hit?.matches(".mate"), name = mate ? hit.dataset.mate : hit?.dataset.member, ceo = mate ? hit.dataset.ceo : went;
  const again = mate && !!name && say.member?.name === name && say.member.ceo === ceo;
  if (mate) [say.pick, say.kept] = [null, null];  // whomever he picked before, the line goes to the open project (home())
  if (mate || name || hit?.matches(".ch")) shut(again);
  if (name && !again) {
    say.member = {ceo, name};
    back(ceo, name);  // a line refused while it was shut comes back to a blank field
  } else if (!name && hit?.matches(".ch")) [say.pick, say.kept] = [{ceo: hit.dataset.ceo, to: null}, null];
  say.menu = !!hit?.matches(".to") && !say.menu; draw(mate ? sight : null);
});
document.addEventListener("input", event => {
  if (!event.target.matches?.(".give input")) return;
  say.typed = event.target.value;
  if (say.member && back(say.member.ceo, say.member.name)) draw();  // cleared: the open member's oldest held line comes back
});
document.addEventListener("keydown", event => {
  if (event.key === "Enter" && event.repeat && event.target.matches?.("button")) event.preventDefault();  // held down, it presses once
  if (event.key === "Enter" && !event.isComposing && !event.repeat && event.target.matches?.(".give input")) tell();
  if (event.key !== "Escape" || !(say.menu || say.member && !del)) return;
  event.stopImmediatePropagation();  // Escape closes the chooser alone, else the open member
  if (say.menu) say.menu = false;
  else shut(true);
  draw();
});

// A notice above the column when the board itself is missing or cannot be read.
function trouble(m) {
  if (m.error) return `<div class="note bad"><b>The status files cannot be read.</b> ${esc(m.error)}</div>`;
  if (!m.ceos.length && !m.unreadable.length) {
    return `<div class="note"><b>No status file yet.</b> <code>${esc(m.dir)}</code> holds none; the pull
      (<code>tools/fleet.py pull</code>) writes one for each CEO.</div>`;
  }
  return "";
}

// After a press on the open project: the chat he opened, the project, its row and, when he asked for its rest, the first of
// that, each scrolled into sight where the list or the window hid it; the last is surely seen.
function sight(rest) {
  const open = document.querySelector(".place"), more = rest && open?.nextElementSibling;
  for (const el of [document.querySelector(".mchat"), more, open, open?.previousElementSibling, more?.firstElementChild]) el?.scrollIntoView?.({block: "nearest"});
}
const flip = (set, key) => set.delete(key) || set.add(key);
// A lane's word unfolds its further lines, a project's row opens it in its place and closes the one open before, the button
// in it shows the rest of it, the fold shows the old CEOs; an enabled button opens its link, and when that fails it says why
// in its title.
document.addEventListener("click", event => {
  const pressed = event.target.closest?.("button"), shut = del?.step === "menu" && !event.target.closest?.(".mmenu, .more");
  if (shut) del = null;
  if (!pressed || pressed.disabled) return shut && draw();
  if (pressed.matches(".pill[data-url]")) {
    Promise.resolve().then(() => window.__TAURI__.core.invoke("open_link", {url: pressed.dataset.url}))
      .catch(why => { pressed.title = `Not opened: ${String((why && why.message) || why)}`; });
    return;
  }
  if (pressed.matches(".pill[data-copy]")) {  // a local try: its whole command, to paste in Terminal
    Promise.resolve().then(() => navigator.clipboard.writeText(pressed.dataset.copy))
      .then(() => { pressed.textContent = "Copied"; }, why => { pressed.title = `Not copied: ${String((why && why.message) || why)}`; });
    return;
  }
  if (deleting(pressed)) ;  // the "…", its menu, the line to type in: a delete
  else if (pressed.matches(".lanes .lk")) flip(ui.lanes, pressed.closest(".ln").dataset.k);
  else if (pressed.matches(".pr")) {
    const {proj} = pressed.dataset, opens = !ui.open.has(proj);
    ui.open.clear(); ui.more = false;
    if (opens) ui.open.add(proj);
    rowed(); return draw(sight);
  } else if (pressed.matches(".allg")) { ui.more = !ui.more; return draw(() => sight(ui.more)); }
  else if (pressed.matches(".oldt")) ui.olds = !ui.olds;
  else if (!shut) return;
  draw();
});
document.addEventListener("input", event => {  // what he types is kept; the red comes on once he types
  if (del?.step !== "ask" || !event.target.matches?.(".confirm input")) return;
  del.typed = event.target.value;
  mark(event.target);
});
// Escape closes the "…" menu or the line to type in, else the projects' rows. The line is then left to the CEO shown (kept).
document.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  if (del) del = null;
  else if (ui.open.size) { ui.open.clear(); ui.more = false; rowed(); } else return;
  draw();
});
const away = () => { $("main").classList?.remove("grow"); left(); };  // a paused grow never leaves a bar empty
const comes = (front = true) => { if (front) { returned(); aged = 0; } load(); };  // front: the window is his again; the first read since is drawn, whatever it says
document.addEventListener("visibilitychange", () => document.hidden ? away() : (planets($("main")), comes(!!document.hasFocus?.())));
window.addEventListener("blur", away);
window.addEventListener("focus", () => comes());
watch(() => drawn?.ceos ?? [], comes);
setInterval(() => load(true), PULL);
start(draw);
comes(!document.hidden && !!document.hasFocus?.());
