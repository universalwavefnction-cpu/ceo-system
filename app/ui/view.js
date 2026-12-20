// The CEO app's view: it draws the calm column (calm.js) from what model.js returns and decides nothing. It reaches Rust
// only through window.__TAURI__.core.invoke: invoke("feed") reads the board, again every 30 seconds and whenever the
// window comes back to the front; invoke("open_link", {url}) opens a need's one link; invoke("remove", {project, intent,
// word}) removes an intent or an old project on the word he typed (remove.js); invoke("tell", {ceo, thread, line}) sends his line to a
// CEO, invoke("tell_thread", {ceo, id}) reads its thread every 2 s while open (tell.js); invoke("pin", {ceo, part, text}) leaves his pin
// on a part (pinning.js), whose drops are placed after each draw; invoke("staff", {ceo}) reads the line's project's staff at each read
// of the board and when that project changes, invoke("staff_run", {ceo, name, line}) runs the open member on his line (staff.js),
// invoke("staff_made", {ceo, name}) opens what it made and invoke("staff_agent", {ceo, trade, line}) a real agent beside the
// CEO. All he opened, folded, typed, picked, sent or pinned stays.
import {esc, model} from "./model.js";
import {calm} from "./calm.js";
import {ask, going, hide, key, keys, menu, ready} from "./remove.js";
import {home, line, same, settled, thread} from "./tell.js";
import {carry, pinned, start} from "./pinning.js";
import {PLACE, aimed, crew, entry, members, roster} from "./staff.js";

const PULL = 30 * 1000;
let seen = null, asked = 0;
const ui = {open: new Set(), lanes: new Set(), olds: false};
// The one row whose "…" was pressed: {k, kind, proj, what, title, step: menu | ask | said, typed, text}; the rows leaving,
// by key: {text, out}; the keys gone, hidden until a read of the board no longer lists them.
let del = null, focus = false, drawn = null;
// The line: whom he picked in the chooser {ceo, to: null}, the chooser open, what he typed, the open thread, the CEO the line
// was kept on, the real agent he aims at {ceo, trade, name, failed}, the chip's title once one opened {title, ceo, to}, the CEO
// whose members stay listed once he closed one by its row; each CEO's thread.
const say = {pick: null, menu: false, typed: "", thread: null, kept: null, member: null, agent: null, opened: null, roster: null}, threads = new Map(), tk = t => `${t.ceo}\n${t.to ?? ""}`;
// Whom the line goes to (order 968, Table A): the open member, else the CEO he picked, else the CEO it was kept on, else
// home() of the rows he opened; ceoOf is that CEO alone, whose thread shows. fresh: a read of the board not drawn yet;
// went: the CEO the line went to at the last draw.
const ceoOf = m => (say.member ? {ceo: say.member.ceo, to: null} : say.pick ?? {ceo: say.kept ?? home(m, ui.open), to: null});
const whom = m => (say.member ? {ceo: say.member.ceo, to: say.member.name} : ceoOf(m));
let fresh = false, went = null, grown = false;
const leaving = new Map(), gone = new Set();
// The staff: each project's members as last read, the newest read asked of each; the project the line shows; each member's
// line under way and what failed, and why what it made was not opened, by run key; the open member {ceo, name} is say.member.
const staffOf = new Map(), asks = new Map(), runs = new Map(), notes = new Map(), rk = (ceo, name) => `${ceo}\n${name}`;
let crewOf = null;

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
  [seen, fresh] = [feed, true];
  const before = crewOf;
  draw();
  if (crewOf && crewOf === before) read(crewOf);  // a new project's staff draw() has asked for
}
function read(ceo) {  // a failed read keeps the last list read; only the newest read of a project counts
  const mine = (asks.get(ceo) ?? 0) + 1;
  asks.set(ceo, mine);
  return Promise.resolve().then(() => window.__TAURI__.core.invoke("staff", {ceo}))
    .then(text => { if (asks.get(ceo) === mine) { staffOf.set(ceo, members(String(text))); draw(); } }, () => {});
}

function draw() {
  if (seen === null) return;
  const now = Date.now(), m = carry(model(seen, now)), kept = document.querySelector(".plist")?.scrollTop ?? 0, listed = keys(m);
  const typing = focus || !!document.activeElement?.closest?.(".confirm"), writing = !!document.activeElement?.matches?.(".give input");
  for (const k of gone) listed.has(k) || gone.delete(k);
  $("main").innerHTML = trouble(m) + calm(hide(m, gone), now, ui);
  $("main").classList?.toggle("grow", !grown && !document.hidden && !!document.hasFocus?.());  // bars grow once, at rest after
  grown = true;
  drawn = m;
  if (fresh) [fresh] = [false, board(m)];
  const t = ceoOf(m), w = whom(m);
  if (!same(say.thread, t)) resume(say.thread, say.thread = threads.get(tk(t)) ?? null);
  const at = w.ceo, staff = staffOf.get(at) ?? [];  // the line's project, its crew
  if (at !== crewOf && at) read(at);  // the line's project changed: its staff, read at once
  [crewOf, went] = [at, at];
  const open = say.member?.name ?? null, talking = !!say.thread || open !== null || say.roster === at;
  const run = {...runs.get(rk(at, open)) ?? {pending: null, failed: null}, note: notes.get(rk(at, open))}, aim = {...say, pick: w};
  document.querySelector("#main .col")?.insertAdjacentHTML("beforeend", line(m, ui.open, aim,
    {at, names: staff.map(one => one.name), crew: talking ? "" : crew(staff), members: talking ? roster(staff, open, run, now) : ""}));
  document.querySelector("#main .col")?.classList.toggle("talking", talking);
  const field = Object.assign(document.querySelector(".give input") ?? {}, {value: say.typed, placeholder: say.agent ? PLACE : "One line"});
  if (writing) field.focus?.();
  aiming(w);

  for (const [k, one] of leaving) leave(rowOf(k), one);
  const row = del && rowOf(del.k), list = document.querySelector(".plist");
  if (row && del.step === "menu") row.insertAdjacentHTML("beforeend", menu());
  if (row && del.step === "said") row.insertAdjacentHTML("afterend", `<div class="said">${esc(del.text)}</div>`);
  if (row && del.step === "ask") row.insertAdjacentHTML("afterend", ask(del.kind, del.proj, del.title));
  if (list) list.scrollTop = kept;  // after the menu is in: a list that ends in it keeps its scroll on each redraw
  pinned(m, now);  // last, on the list as it shows: a pin sent and not in the book yet is kept across each read
  if (!row) return;
  // A menu just opened under the list's last row would hang below what shows: the list scrolls just enough to show it.
  if (del.step === "menu" && del.fresh) {
    del.fresh = false;
    row.querySelector(".mmenu").scrollIntoView({block: "nearest"});
  }
  if (del.step !== "ask") return;
  const typed = Object.assign(row.nextElementSibling.querySelector("input"), {value: del.typed});
  mark(typed);
  if (typing) typed.focus();
  focus = false;
}
// A read of the board: a member, pick or kept CEO whose status file is gone from it is dropped; with none of them, a line
// typed or a thread open keeps the line on the CEO it went to before.
function board(m) {
  const on = ceo => m.ceos.some(one => one.name === ceo);
  if (say.member && !on(say.member.ceo)) shut();
  if (say.pick && !on(say.pick.ceo)) say.pick = null;
  if (say.kept && !on(say.kept)) say.kept = null;
  else if (!say.member && !say.pick && !say.kept && (say.typed.trim() || say.thread) && on(went)) say.kept = went;
}
// He opened or closed a project's row: the kept CEO is dropped, and the open member closed unless its project stays the crew's.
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
  Promise.resolve().then(() => window.__TAURI__.core.invoke("remove", {project: it.proj, intent: it.kind === "intent" ? it.what : "",
    word: it.typed.trim()})).then(said => {
    one.text = String(said);
    draw();
    setTimeout(() => {
      one.out = true;
      rowOf(it.k)?.classList.add("out");
      setTimeout(() => { leaving.delete(it.k); gone.add(it.k); draw(); load(); }, 450);
    }, 2600);
  }, why => {
    leaving.delete(it.k);
    [del, focus] = [{...it, step: "said", text: String((why && why.message) || why)}, false];
    draw();
  });
}

// The chip says the real agent aimed at, or once one opened, how, in its title (while the line is aimed where it was);
// the chooser has the real-agent entry after its staff, before the other CEOs; a refused agent is said under the line.
function aiming(t) {
  const chip = document.querySelector(".give button.to"), menu = document.querySelector(".chooser");
  if (chip && say.agent) chip.firstChild.textContent = `${aimed(say.agent)} `;
  if (chip && same(say.opened, t)) chip.title = say.opened.title;
  if (say.agent) menu?.querySelectorAll(".ch").forEach(c => c.setAttribute("aria-checked", "false"));
  const others = [...menu?.querySelectorAll(".cg") ?? []].find(g => g.textContent === "Other CEOs");
  others ? others.insertAdjacentHTML("beforebegin", entry(!!say.agent && !say.agent.name)) : menu?.insertAdjacentHTML("beforeend", entry(!!say.agent && !say.agent.name));
  if (say.agent?.failed) document.querySelector(".say")?.insertAdjacentHTML("beforeend", `<div class="terr">${esc(say.agent.failed)}</div>`);
  for (const w of waiting) document.querySelector(".say")?.insertAdjacentHTML("beforeend", `<div class="terr">Unsent ${esc(aimed(w))} of ${esc(w.ceo)}: ${esc(w.text)}</div>`);
}
// What the open member made, opened; why not, kept in its button's title.
function made({ceo, name}) {
  notes.delete(rk(ceo, name));
  Promise.resolve().then(() => window.__TAURI__.core.invoke("staff_made", {ceo, name}))
    .catch(why => { notes.set(rk(ceo, name), `Not opened: ${String((why && why.message) || why)}`); draw(); });
}
// His line opens a real agent beside the CEO: then the line goes back where it was aimed before; a refusal is said and
// the line comes back to the field, the aim kept, or, while he has typed another since or aims elsewhere, waits whole
// and apart from any other refused line (waiting, each said under the line, with whom it was for). It stays that agent's:
// one comes back at a time, into a free field only, and only while the line is aimed at that same agent (once a line of
// his to it is sent, or when he aims at it again); no other aim, CEO or member ever gets it. Taken back, it is his to
// aim elsewhere; until he does, sends it or empties the field (kept), no reply to another line moves the aim off it.
const waiting = [], to = (a, b) => !!a && !!b && a.ceo === b.ceo && a.trade === b.trade && a.name === b.name;
let kept = null;  // the agent whose refused line the field holds, given back
function unsent() {  // the first refused line for the agent aimed at
  const at = waiting.findIndex(w => to(w, say.agent));
  if (at >= 0 && !say.typed.trim()) [say.typed, kept] = [waiting.splice(at, 1)[0].text, say.agent];
}
function real(a) {
  const text = say.typed.trim();
  if (!text) return;
  [a.failed, say.typed, say.opened, kept] = [null, "", null, null]; unsent(); draw();
  Promise.resolve().then(() => window.__TAURI__.core.invoke("staff_agent", {ceo: a.ceo, trade: a.trade, line: text})).then(out => {
    if (say.agent !== a) return;
    const t = whom(drawn);
    const stays = to(kept, a) && !!say.typed.trim();  // his refused line, given back, keeps its agent
    [say.agent, say.opened] = [stays ? a : null, {...t, title: `opened beside the CEO: ${String(out)}`}]; draw();
  }, why => {
    a.failed = String((why && why.message) || why);
    if (to(say.agent, a)) say.agent.failed = a.failed;
    waiting.push({ceo: a.ceo, trade: a.trade, name: a.name, text}); unsent(); draw();
  });
}
// His line goes at once, or once the line before it is received, on its thread; the first answer names the thread.
function tell() {
  if (say.agent) return real(say.agent);
  say.opened = null;
  if (say.member) return order(say.member);
  const text = say.typed.trim(), t = drawn && ceoOf(drawn);
  if (!text || !t?.ceo) return;
  const th = say.thread ??= threads.set(tk(t), {...t, id: null, file: null, mine: [], busy: false, failed: null, queue: []}).get(tk(t));
  Object.assign(th, {failed: null, mine: [...th.mine, text]}).busy ? th.queue.push(text) : go(th, text);
  say.typed = ""; draw();
}
function go(th, text) {
  Promise.resolve(th.busy = true).then(() => window.__TAURI__.core.invoke("tell", {ceo: th.ceo, thread: th.id, line: text})).then(out => {
    th.busy = false;
    if (!th.id) poll(Object.assign(th, {id: String(out).split("\n").map(l => l.trim()).filter(Boolean).pop() ?? null}));
    if (th.queue.length) go(th, th.queue.shift());
    draw();
  }, why => {  // what failed and every line behind it come back, in order, to the field
    const mine = th.mine.slice(0, th.mine.length - 1 - th.queue.length), unsent = [text, ...th.queue.splice(0)].join(" ");
    Object.assign(th, {busy: false, failed: {text: unsent, why: String((why && why.message) || why)}, mine});
    if (say.thread === th && !say.typed) say.typed = unsent;
    draw();
  });
}
function resume(left, th) {  // a complete thread he leaves is closed, his next line to it opens another; what failed away, read again
  if (settled(left)) threads.delete(tk(left)); if (th?.failed && !say.typed) say.typed = th.failed.text; if (th?.id && !th.polling) poll(th); }
function poll(th) {  // a failed read keeps what is shown and tries again
  if (!(th.polling = say.thread === th && !!th.id)) return;
  Promise.resolve().then(() => window.__TAURI__.core.invoke("tell_thread", {ceo: th.ceo, id: th.id}))
    .then(text => { if (String(text) === th.text) return; th.file = thread(th.text = String(text)) ?? th.file; if (say.thread === th) draw(); }, () => {})
    .finally(() => setTimeout(() => poll(th), 2000));
}
// Each line to the open member runs at once, received while any is under way (the newest shown); once a run returns,
// its members are read again, or what failed is said (order 968, Table B): its line held apart in the chat, each refused
// line on its own, until the field is free (blank, the member open); then the oldest comes back to the field, one at a
// time. What he typed always stays his: a held line never replaces it nor is joined to it.
function order({ceo, name}) {
  const text = say.typed.trim(), run = runs.get(rk(ceo, name)) ?? {pending: null, failed: null, lines: [], held: []};
  if (!text) return;
  runs.set(rk(ceo, name), Object.assign(run, {lines: [...run.lines, text], pending: text, failed: null}));
  say.typed = ""; back(ceo, name); draw();
  Promise.resolve().then(() => window.__TAURI__.core.invoke("staff_run", {ceo, name, line: text})).then(() => read(ceo), why => {
    run.failed = String((why && why.message) || why);
    run.held.push(text); back(ceo, name);
  }).then(() => { run.lines.splice(run.lines.indexOf(text), 1); run.pending = run.lines.at(-1) ?? null; draw(); });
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
// The chip opens the chooser, an item picks, a click elsewhere closes it; an icon, a member or a staff item opens that
// member, a press on the open member closes it.
document.addEventListener("click", event => {
  const hit = event.target.closest?.(".give button.to, .chooser .ch, .give .kbd, .crew .ci, .members .mb, .mchat .real, .mchat .pill");
  if (hit?.matches(".kbd")) return tell();
  if (hit?.matches(".pill")) return made(say.member);
  if (!hit && !say.menu) return;
  if (hit && !hit.matches(".to")) [say.agent, say.opened] = [null, null];
  if (hit?.matches(".real, [data-agent]")) {
    const one = hit.matches(".real") && (staffOf.get(crewOf) ?? []).find(m => m.name === say.member?.name);
    [say.agent, say.menu] = [one ? {ceo: crewOf, trade: one.trade, name: one.name} : {ceo: crewOf, trade: "agent", name: null}, false];
    unsent(); return draw();  // aimed at an agent again, a free field gets that agent's refused line back
  }
  const name = hit?.dataset.member, again = !!hit?.matches(".mb") && say.member?.name === name;
  if (name || hit?.matches(".ch")) shut(again);
  say.roster = again ? crewOf : hit?.matches(".ch") ? null : say.roster;  // a row pressed shut folds its chat alone
  if (name && !again) {
    say.member = {ceo: crewOf, name};
    back(crewOf, name);  // a line refused while it was shut comes back to a blank field
  } else if (!name && hit?.matches(".ch")) [say.pick, say.kept] = [{ceo: hit.dataset.ceo, to: null}, null];
  say.menu = !!hit?.matches(".to") && !say.menu; draw();
});
document.addEventListener("input", event => {
  if (!event.target.matches?.(".give input")) return;
  [say.typed, kept] = [event.target.value, event.target.value.trim() ? kept : null];
  if (say.member && back(say.member.ceo, say.member.name)) draw();  // cleared: the open member's oldest held line comes back
});
document.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.isComposing && event.target.matches?.(".give input")) tell();
  if (event.key !== "Escape" || !(say.menu || say.agent || (say.member || say.roster) && !del)) return;
  event.stopImmediatePropagation();  // Escape closes the chooser alone, else the aim at a real agent, else the open member, else the members
  if (say.menu) say.menu = false;
  else if (say.agent) say.agent = null;
  else if (say.member) shut(true);
  else say.roster = null;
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

const flip = (set, key) => set.delete(key) || set.add(key);
// A lane's word unfolds its further lines, a project's row opens its detail, the fold shows the old CEOs; an enabled
// button opens its link, and when that fails it says why in its title.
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
  else if (pressed.matches(".pr")) { flip(ui.open, pressed.dataset.proj); rowed(); }
  else if (pressed.matches(".oldt")) ui.olds = !ui.olds;
  else if (!shut) return;
  draw();
});
document.addEventListener("input", event => {  // what he types is kept; the red comes on once he types
  if (del?.step !== "ask" || !event.target.matches?.(".confirm input")) return;
  del.typed = event.target.value;
  mark(event.target);
});
document.addEventListener("keydown", event => {  // Escape closes the "…" menu or the line to type in, else a project's row
  if (event.key !== "Escape" || !(del || ui.open.size)) return;
  if (del) del = null;
  else { ui.open.clear(); rowed(); }
  draw();
});
document.addEventListener("visibilitychange", () => document.hidden ? $("main").classList?.remove("grow") : load());
window.addEventListener("blur", () => $("main").classList?.remove("grow"));  // a paused grow never leaves a bar empty
window.addEventListener("focus", load);
setInterval(load, PULL);
start(draw);
load();
