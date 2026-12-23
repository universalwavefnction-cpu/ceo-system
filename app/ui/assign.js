// The sheet on which he adds an agent to a project, or brings back one he let go: the form #adds, in the page only while it is open, and untouched while the
// page is drawn anew. invoke("staff_assign", {ceo, name, every, trade}) adds one, and brings one back when it has no trade; invoke("staff_dismiss", {ceo,
// name: null}) lists those let go. That an agent is there is said from its project's staff alone: an answer may be lost on its way.
import {failed, reach, reason} from "./hold.js";
import {called, esc} from "./model.js";

// Each project's sheet, which keeps what he half wrote: {ceo, el, going: a call is out, sent: what he asked for until the staff shows it {name, every, trade,
// words: the fields then}}. at: the open one; hooks: view.js's {read}.
const sheets = new Map(), words = ({el}) => JSON.stringify([...el.elements].map(field => field.value));
let at = null, hooks = {};
export const begin = given => { hooks = given; };
const say = ({el}, text, bad) => Object.assign(el.querySelector(".is"), {textContent: text, className: bad ? "is terr" : "is"});
const shut = () => { at?.el.remove(); at = null; };
function open(ceo, button) {
  if (at?.ceo === ceo) return;
  shut();
  at = sheets.get(ceo) ?? {ceo, el: document.getElementById("adding").content.firstElementChild.cloneNode(true)};
  sheets.set(ceo, at);
  const {el} = at, gone = el.querySelector(".gone");
  el.querySelector("b").textContent = `New agent in ${ceo}`;
  el.style.setProperty("--y", `${button.getBoundingClientRect().bottom + 6}px`);  // it stays where it opened, whatever moves under it
  document.body.append(el); el.elements.name.focus({preventScroll: true});
  reach("staff_dismiss", {ceo, name: null}).then(text => {
    gone.innerHTML = JSON.parse(text).map(({name, trade}) => `<div><span title="${esc(trade)}"><b>${esc(called(name))}</b> ${esc(trade)}</span>${
      ""}<button type="button" class="again" tabindex="0" data-name="${esc(name)}">Bring back</button></div>`).join("");
  }, why => { gone.textContent = `Those let go before cannot be listed: ${reason(why)}`; });
}
// One call however often he presses, and never a second by itself. Why it failed stands beside his words, and the staff is read whatever it was.
async function send(mine, name, every, trade) {
  if (mine.going) return;
  const sent = mine.sent = {name, every, trade, words: words(mine)}, {ceo} = mine;
  mine.going = true; say(mine, trade === null ? "Bringing it back…" : "Adding it…");
  const why = await reach("staff_assign", {ceo, name, every, trade}).then(() => "", failed), read = hooks.read(ceo);
  if (!why) await read;
  if (mine.sent !== sent) return;
  mine.going = false; say(mine, why || "It is added, and stands here once its project answers", !!why);
  if (why && !at) document.body.append((at = mine).el);  // he closed it meanwhile: it is back to say so
}
// After each draw: what he asked for stands in the project's staff, however its call ended. The sheet closes, unless he has written on since.
export function arrived(ceo, staff) {
  const mine = sheets.get(ceo), sent = mine?.sent;
  if (!sent || !staff?.some(({name, every = null, trade}) => name === sent.name && (sent.trade === null || trade === sent.trade && every === sent.every))) return;
  const same = words(mine) === sent.words;
  mine.sent = null; mine.going = false; say(mine, same ? "" : `${called(sent.name)} is there`);
  if (same && sent.trade !== null) mine.el.reset();
  if (!same || at !== mine) return;
  shut();
  if (document.activeElement === document.body) document.querySelector(`.place .mate[data-mate="${sent.name}"]`)?.focus();  // his hand is nowhere else
}
// What he wrote, as the kernel takes it: "Client finder" is client-finder, and his sentence is one line.
document.addEventListener("submit", event => {
  if (event.target !== at?.el) return;
  event.preventDefault();
  const {name, every, trade} = at.el.elements, line = trade.value.replace(/[\p{Cc}\p{Zl}\p{Zp}]+/gu, " ").trim();
  const slug = name.value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "");
  if (slug && line) return void send(at, slug, every.value || null, line);
  say(at, slug ? "Say in one sentence what it is for" : "It needs a name", true); (slug ? trade : name).focus();
});
// A press beside the sheet closes it, but not while a call is out; a key on it is its own, and Escape closes it alone.
document.addEventListener("click", event => {
  const on = q => event.target.closest?.(q), button = on(".place .assign"), again = on("#adds .again");
  if (button) open(button.dataset.ceo, button);
  else if (again) send(at, again.dataset.name, null, null);
  else if (on("#adds .shut") || !on("#adds") && !at?.going) shut();
}, true);
document.addEventListener("keydown", event => {
  const {key, target} = event;
  if (!at || !target.closest?.("#adds") && (key !== "Escape" || target.closest?.("#side"))) return;
  event.stopImmediatePropagation();
  if (event.isComposing || key !== "Escape" && !(key === "Enter" && target.matches("textarea"))) return;
  event.preventDefault();
  if (key === "Escape") { shut(); document.querySelector(".place .assign")?.focus({preventScroll: true}); }
  else if (!event.repeat) at.el.requestSubmit();
}, true);
