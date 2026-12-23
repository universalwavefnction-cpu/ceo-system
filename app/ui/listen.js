// He speaks, and his words stand in the line of the open page (side.js), which he sends himself: nothing is ever sent from here. src/listen.rs hands over each line of the helper on
// this Mac through a Channel, never through hold.js's reach, which would keep the words back while his mouse moves. A line is {final: settled since the one before, partial: all
// that is half heard now, which the next one replaces}, {state}, {error}, or the last, {over: why}. page: side.js's {el, field, typed(words): these are the line's words now}.
const TONGUES = {EN: ["en-US", "English"], RU: ["ru-RU", "Russian"]};
let tongue = "EN", unfetched = false;  // the chosen language, by its word under the line; it could not be fetched, so a press on that word tries again
try { tongue = [localStorage.getItem("speaks"), ...navigator.languages.map(one => one.slice(0, 2).toUpperCase())].find(one => Object.hasOwn(TONGUES, one)) ?? tongue; } catch { /* nowhere to keep it */ }
// One start: {n, page, on, over, half: the half-heard words as they stand at the line's end}. None under `least` writes any more.
let now = null, count = 0, least = 0, composing = false, asked = Promise.resolve();
let seen = null;  // the open page's line as last written by the app or left by him: {page, line, at: his caret or selection}
const split = text => (text ?? "").split(/\s+/).filter(Boolean), caret = field => `${field.selectionStart} ${field.selectionEnd}`;
const SAYS = {  // of a state, an end or an error
  listening: "Listening. Press again to stop.", fetching: "Fetching NAME for this Mac, only once. Nothing of yours goes out.",
  touched: "Stopped, because you touched the line. Press the microphone to go on.",
  silence: "Stopped after a long silence. Press the microphone to go on.", limit: "Stopped after ten minutes. Press the microphone to go on.", done: "The microphone stopped by itself. Press it to go on.",
  microphone: "No microphone answers. Connect one and press again.", denied: "The microphone is not allowed. Allow CEO in System Settings, Privacy & Security, Microphone.",
  old: "Speaking needs macOS 26 or newer. You can type as before.", helper: "The part that hears you did not start. Press again, or install the app again.",
  language: "This Mac cannot write down spoken NAME. Choose the other language, or type.", fetch: "NAME could not be fetched. Press WORD again, type on, or add it in System Settings, Keyboard, Dictation.",
};
const ask = (name, args, failed = () => {}) => { asked = asked.then(() => window.__TAURI__.core.invoke(name, args)).catch(failed); };  // one after the other: no stop overtakes its start
function show({el}, words) {
  el.querySelector(".speak").ariaPressed = String(!!now?.on); el.querySelector(".told").textContent = words;
  for (const one of el.querySelectorAll(".tongue button")) one.ariaPressed = String(one.textContent === tongue);
}
export function ready(page) {
  const {field} = page; [composing, seen] = [false, {page, line: field.value, at: caret(field)}]; show(page, "");
  field.addEventListener("compositionstart", () => { composing = true; touched(true); }); field.addEventListener("compositionend", () => { composing = false; });
  for (const kind of ["input", "keyup"]) field.addEventListener(kind, () => touched());  // of a Tab into the line, which puts his caret at its front, WebKit tells by no selectionchange
}
document.addEventListener("selectionchange", () => seen && touched());
// What stands in the line now is known: the app wrote it, here or in side.js, which puts back what could not be sent, or he just touched it. Only a change from now on is a touch.
export const placed = () => { const {field} = seen.page; Object.assign(seen, {line: field.value, at: caret(field)}); };
// Once he touches the line (a letter, a deletion, a selection, a moved caret) it is his alone: the listening ends, and nothing heard so far is written any more. So no word of his is
// ever rewritten, moved or doubled, and none is lost unseen: what stands there is what there is, and a press goes on after it. `sure`: he did, though nothing in the line shows it yet.
function touched(sure) {
  const {page, line, at} = seen, {field} = page; if (!sure && field.value === line && caret(field) === at) return false;
  placed(); least = count + 1; if (now?.on) { end(); show(page, SAYS.touched); } return true;
}
function start(page) {
  const heard = new window.__TAURI__.core.Channel(), ear = now = {n: ++count, page, on: true, over: false, half: ""}; placed();
  heard.onmessage = text => hears(ear, text); unfetched = false; show(page, "Getting ready");
  ask("listen", {language: TONGUES[tongue][0], heard}, why => hears(ear, JSON.stringify({error: String(why?.message ?? why)})));
}
// Ends the listening, and says whether there was any. late: its last words still come into the line; without it nothing that comes now is written anywhere.
export function end(late) {
  const on = !!now?.on; if (!late) least = count + 1; if (now) { now.on = false; show(now.page, ""); } if (on) ask("hush"); return on;
}
export function press(hit, page) {
  if (composing) page.field.blur();  // the word he is composing is done first
  if (document.activeElement !== hit) page.field.focus({preventScroll: true});  // by the mouse: the keyboard stays in the line
  if (hit.matches(".speak")) return void (end(true) || start(page)); if (hit.textContent === tongue) return void (unfetched && start(page));
  const on = end(true); tongue = hit.textContent; unfetched = false; on ? start(page) : show(page, "");
  try { localStorage.setItem("speaks", tongue); } catch { /* kept until the app closes */ }
}
function hears(ear, text) {
  let line; try { line = JSON.parse(text) ?? {}; } catch { return; }  // none of the helper's
  const {partial, state, error, over} = line, what = state ?? error ?? over; if (ear.over || ear.n < least) return; ear.over = !!over;
  if (typeof partial === "string") put(ear, line); if (!ear.on || !what) return;  // he ended it himself: there is nothing to tell him
  const words = Object.hasOwn(SAYS, what) ? SAYS[what].replace("NAME", TONGUES[tongue][1]).replace("WORD", tongue) : `It could not listen: ${what}`;
  ear.on = !!state; unfetched = error === "fetch"; show(ear.page, words);
}
// The words go after everything that stands in the line, the half-heard ones in place of those before them; his caret and his eye go along with the end.
function put(ear, {final, partial}) {
  if (touched()) return; const {field, typed} = ear.page, line = field.value, after = (head, words) => words.length ? head + (/\S$/.test(head) ? " " : "") + words.join(" ") : head;
  const head = after(line.slice(0, line.length - ear.half.length), split(final)), next = after(head, split(partial)); if (split(final).length || split(partial).length) least = Math.max(least, ear.n);  // the starts before it write no more
  ear.half = next.slice(head.length); if (next === line) return; typed(next);
  if (document.activeElement === field) field.setSelectionRange(field.value.length, field.value.length);  // in WebKit this would take the keyboard from where it is
  field.scrollTop = field.scrollHeight; placed();
}
