// What an agent prepared, on one sheet (#sheet) that stands still while the page under it is drawn anew. invoke("piece", {ceo, key}) reads it, with the very
// text its key stands for; invoke("press", {ceo, key, answer, line}) is his one answer, whose outcome is said from the record alone: the call may never return.
import {reach, reason} from "./hold.js";
import {ago, called, esc, upper} from "./model.js";
import {orb, planets} from "./planet.js";
import {asks, waiting} from "./staff.js";

// Each piece he opened, by key: {ceo, key, row: as the board has it, one: as last read, past: its state then, lost: why the last read failed, why: what
// stopped his last act, typed: his line, opened: he saw the file, sent: his answer until the record is read after it {word, at, was: the state it met,
// back: the call returned, why: it failed, refused: by the kernel, so that it never counted}}.
const all = new Map(), list = value => (Array.isArray(value) ? value : []), sheet = () => document.getElementById("sheet");
let at = null, hooks = {};  // the piece whose sheet is open; view.js's {draw, read, staff}
export const begin = given => { hooks = given; };
const found = fits => list(hooks.staff(at.ceo)).flatMap(who => list(who.pieces).map(one => ({...one, name: who.name}))).find(fits);
// A project's staff as the page draws it: a board that has not heard of his answer yet does not take it back. Only a yes is under way.
const TOLD = {yes: "under way", back: "back", no: "no"};
export const answered = staff => staff?.map(who => ({...who, pieces: list(who.pieces).map(one => {
  const {sent, lost, past} = all.get(one.key) ?? {};
  return {...one, state: sent?.was === one.state ? (lost ? "unheard" : TOLD[sent.word]) : one.state === "waiting" && past && past !== "gone" ? past : one.state};
})}));
export const taken = (ceo, key) => { const one = all.get(key); return one?.ceo === ceo && !!(one.sent || one.past && !/^(waiting|not known)$/.test(one.past)); };

// What the sheet says of the piece now, whether that is bad news, and which buttons it offers.
const SENT = {yes: "Under way", back: "Sent back, a new version is being made", no: "Your no is under way"}, join = (...parts) => parts.filter(Boolean).join(" · ");
const MARKS = "echo approved:", marks = act => act?.trim() === MARKS;  // the kernel's own act for an agent with none: it sends nothing
function stand({row, one, lost, why, sent, typed}) {
  if (lost) return [`Not known ${sent ? "whether your answer arrived" : "how it stands"}: ${lost}. It is asked again.`, true, !sent && one?.state === "waiting" ? (one.away ? "away" : one.why ? "changed" : "all") : ""];
  if (sent) return [`${SENT[sent.word]} · ${ago(sent.at, Date.now()).replace(/ ago$/, "")}`];
  const {state, said, locked} = one ?? {state: "reading it…"}, newer = state === "gone" && found(p => p.name === row?.name && p.file === row.file && p.state === "waiting");
  if (state === "waiting" && one.away) return [join(one.why ?? why, `${upper(one.name ?? "its member")} was let go, so only putting it away is left.`, locked), true, locked ? "" : "away"];
  if (state === "waiting") return [join(one.why ?? why, locked), true, locked ? "" : one.why ? "changed" : "all"];
  return {"not known": [join(why, "Not known whether it was done. Look there first, then put it away.", locked), true, locked ? "" : "away"],
    gone: [newer ? `A newer version is there: open that one to press on it.${typed.trim() && " Your line goes along."}` : "It waits no longer: it was answered, or a newer version took its place."],
    no: [`Put away${said && `: ${said}`}`], failed: [`Failed: ${said}`, true], done: [marks(one?.act ?? row?.act) ? "Approved. Nothing was sent." : `Done${said && `: ${said}`}`]}[state] ?? [upper(state)];
}
// Draws what changed alone: the text keeps its scroll and his selection, his field its caret and its undo. The field stands apart from the buttons: while
// his line or his keyboard is in it only his own answer takes it away, whatever the board says of the piece meanwhile.
function draw() {
  const el = sheet(), {ceo, one, typed, lost, opened, sent} = at, [says, bad, offers] = stand(at), on = el.contains(document.activeElement) && document.activeElement.className;
  const {name = "", file = "", what = "", act = "", text = null} = {...at.row, ...one};
  const put = (part, html) => { const into = el.querySelector(part); if (into.drawn !== html) into.innerHTML = into.drawn = html; return into; };
  const button = (kind, words, more = "") => `<button type="button" class="${kind}" tabindex="0"${more}>${words}</button>`;  // in the Mac's window Tab passes one without it
  const unread = !sent && text === null && waiting(one) && !one.why;  // it is to be opened, with a key here or without
  put(".by", `${name && orb(ceo, name, 30, false, "", asks(list(hooks.staff(ceo)).find(who => who.name === name)))}<span><b>${esc(called(name))}</b><small>${esc(file)}</small></span>${button("shut", "✕", ' aria-label="Close"')}`);
  put(".does", `<p>${esc(what)}</p>${marks(act) ? "<small>Your yes marks it approved. Nothing is sent.</small>" : `<code>${esc(act)}</code>`}`);
  const body = el.querySelector(".text");
  if (body.drawn !== text) { body.textContent = body.drawn = text; body.hidden = text === null; el.classList.toggle("long", body.scrollHeight > body.clientHeight); }
  put(".is", `${unread ? `No text to read here (${Math.ceil(one.size / 1000)} kB). ${button("see", "Open the file")}${says ? " · " : ""}` : ""}${esc(says ?? "")}`).classList.toggle("terr", !!bad && !!says);
  const acts = el.querySelector(".acts"), answers = offers === "all" || offers === "changed", line = !!typed.trim();
  const rests = {no: lost, back: lost || !line, yes: lost || line || unread && !opened};
  let field = acts.querySelector("input");
  if (!answers && (sent || !line && field !== document.activeElement)) field?.remove();
  else if (!field && answers) acts.insertAdjacentHTML("afterbegin", '<input type="text" aria-label="Send it back with a line" placeholder="What to change" maxlength="300" autocomplete="off" spellcheck="false">');
  const buttons = offers === "away" ? button("no", "Put it away") : !answers ? "" : `${button("back", "Send back")}${button("no", "No")}${
    offers === "all" ? button("yes", esc(what), ` title="${esc(what)}"`) : ""}`;
  if (acts.drawn !== buttons) { for (const one of acts.querySelectorAll("button")) one.remove(); acts.insertAdjacentHTML("beforeend", acts.drawn = buttons); }
  field = acts.querySelector("input");
  if (field && field.value !== typed) field.value = typed;
  for (const one of acts.querySelectorAll("button")) one.disabled = !!rests[one.className];
  // the button his keyboard was on is drawn anew, or gone
  if (document.activeElement === document.body) (on && el.querySelector(`button.${CSS.escape(on)}:not(:disabled)`) || el).focus({preventScroll: true});
  planets(el);
}
// Reads the piece as it is now, the newest read alone counting; again soon while it is at work, or while nobody knows what became of his answer.
function read(mine) {
  const n = mine.n = (mine.n ?? 0) + 1, {lost} = mine;
  reach("piece", {ceo: mine.ceo, key: mine.key}).then(text => {
    if (mine.n !== n) return;
    const one = JSON.parse(text), {sent} = mine, same = one.state === sent?.was;
    Object.assign(mine, {lost: null, past: one.state, one: {...mine.one, ...one, away: !!one.away, text: one.text ?? mine.one?.text ?? null}});  // the text he reads stays
    if (at === mine && !sent && one.state === "waiting" && !one.away) inherit(mine);
    if (!sent || same && !sent.back) return;
    mine.why = !same ? null : sent.why ?? (sent.word === "back" ? "No new version came." : "The record knows nothing of your answer.");
    if (sent.word === "back" && !sent.refused && !(same && sent.why)) mine.typed = "";
    mine.sent = null; hooks.read(mine.ceo);
  }, why => { if (mine.n === n) mine.lost = reason(why); }).then(() => {
    if (mine.n === n && (mine.sent || at === mine && (mine.lost || mine.one.state === "under way"))) soon(mine);
    if (mine.n === n && mine.sent && !lost !== !mine.lost) hooks.draw();  // the line under the agent says it too
    else if (at === mine) draw();
  });
}
// The words he left unsent on an earlier version this one replaced go to its empty field, never backwards from a newer one.
function inherit(mine) {
  const of = ({row, one}) => ({...row, ...one}), {name, file} = of(mine), seen = [...all.values()];
  const old = seen.slice(0, seen.indexOf(mine)).filter(one => one.ceo === mine.ceo && of(one).name === name && of(one).file === file
    && one.typed.trim() && !one.sent && /^(waiting|gone)$/.test(one.past)).pop();
  if (old && !mine.typed.trim()) [mine.typed, old.typed] = [old.typed, ""];
}
const soon = mine => { clearTimeout(mine.timer); mine.timer = setTimeout(read, at === mine ? 3000 : 30000, mine); };
function answer(word) {
  const mine = at, {ceo, key} = mine, sent = mine.sent = {word, at: Date.now(), was: mine.one.state}, line = word === "back" ? mine.typed.trim() : null;
  mine.why = null; soon(mine); hooks.draw();
  reach("press", {ceo, key, answer: word, line}).catch(why => {
    Object.assign(sent, {why: reason(why), refused: /^(ceo|reach): refused: /.test((why && why.message) || why)});
    if (line && sent.refused) mine.typed ||= line;  // the record may have moved on before
  }).then(() => { sent.back = true; read(mine); });
}
const see = (_, mine = at) => reach("staff_made", {ceo: mine.ceo, name: mine.key}).then(() => Object.assign(mine, {opened: true, why: null}),
  why => { mine.why = `Not opened: ${reason(why)}`; }).then(() => at === mine && draw());
// After each draw of the page: once the board says something else of the open piece than before, the piece is read again.
export function follow() {
  if (!at) return;
  const row = found(one => one.key === at.key), was = at.board;
  at.row = row ?? at.row; at.board = row?.state ?? "gone";
  if (at.board !== was && (was === null || !at.sent)) read(at);  // null: just opened
  draw();
}
function shut() {
  if (!at) return;
  const el = sheet(), line = el.contains(document.activeElement) && document.querySelector(`.team [data-piece="${at.key}"]`);
  if (!at.sent) { clearTimeout(at.timer); at.n = (at.n ?? 0) + 1; }
  at = null; el.hidden = true; el.innerHTML = "";
  if (line) line.focus({preventScroll: true});
}
function open(ceo, key) {
  if (at?.key === key) return;
  shut(); document.querySelector(`.pr[data-proj="${CSS.escape(ceo)}"][aria-expanded="false"]`)?.click();
  const el = sheet(), mine = all.get(key) ?? {ceo, key, typed: ""}, under = document.querySelector(`.team [data-piece="${key}"]`)?.getBoundingClientRect().bottom ?? 0;
  all.set(key, mine); at = Object.assign(mine, {board: null}, mine.sent ? {} : {one: null, lost: null, why: null});  // while his answer is out what was known of it stays
  el.style.setProperty("--y", `${under + 6}px`);  // it stays where it opened, whatever moves under it
  el.innerHTML = '<div class="by"></div><div class="does"></div><div class="text" tabindex="0"></div><p class="is" role="status"></p><div class="acts"></div>';
  el.hidden = false; follow(); el.focus({preventScroll: true});
}
// A press and a key on the sheet are its own: the dashboard, which listens after this, hears none. A press beside the sheet closes it, one in the chat
// beside does not. The second half of a double press answers nothing, and Enter, which sends his line back, never says yes.
document.addEventListener("mousedown", event => { if (event.detail < 2 && !event.target.closest?.("#sheet, #side, [data-piece]")) shut(); }, true);
document.addEventListener("click", event => {
  const on = q => event.target.closest?.(q), to = on("[data-piece]"), hit = on("#sheet button")?.className;
  if (!to && (!at || on("#side") || !event.detail && !on("#sheet"))) return;
  event.stopImmediatePropagation();
  if (event.detail > 1) return;
  if (to) open(to.dataset.ceo, to.dataset.piece);
  else if (hit) ({shut, see}[hit] ?? answer)(hit);
});
document.addEventListener("input", event => { if (at && event.target.matches?.("#sheet input")) { at.typed = event.target.value; draw(); } });
document.addEventListener("keydown", event => {
  const {target, key, repeat} = event;
  if (!at || event.isComposing || !target.closest?.("#sheet") && (key !== "Escape" || target.closest?.("#side"))) return;
  event.stopImmediatePropagation();
  if (key === "Escape") return shut();
  if (key === "Enter" && (repeat || !target.matches("button:not(.yes)"))) event.preventDefault();
  if (key === "Enter" && !repeat && target.matches("input")) sheet().querySelector(".back")?.click();  // it rests while no line stands, and is gone with its version
});
