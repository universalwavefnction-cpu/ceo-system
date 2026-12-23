// The page while he talks to a project's CEO (#side), over the dashboard or beside it, as he last left it. It reads the whole real conversation every 2 s, only while it is open, through
// invoke("talk", {project, before, after}), and sends his lines from either field on one thread: invoke("tell", {ceo, thread, line}), read back by
// invoke("tell_thread", {ceo, id}). conversation.js draws. What he reads never moves by itself: only a new line of his does that, a button says what is new.
import {doing, mates, page, pieces, whose} from "./conversation.js";
import {reach} from "./hold.js";
import {end as hush, placed, press as speak, ready} from "./listen.js";
import {planets} from "./planet.js";
import {settled, thread} from "./tell.js";
const FADE = 18, STALE = 30;  // px, the talk's faded edge (side.css); seconds before a reading is out of date
let count = 0;  // of the lines sent from here: each has its own key for good, whatever becomes of the others
const talks = new Map(), calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const reason = why => String((why && why.message) || why);
const flat = text => text.replace(/[\s\p{Cc}]+/gu, run => (/[\p{Cc}\u2028\u2029]/u.test(run) ? " " : run));  // on one line: the road to the CEO takes no break and no control character
let at = null, hooks = {};  // the open page {th, from, field, show, press, turn, stop}; view.js's {draw, member}
let aside = false, here = true;  // he set it beside the dashboard, kept on this Mac; the half he last pressed or typed in is the chat
try { aside = localStorage.getItem("chat") === "beside"; } catch { /* nowhere to keep it: it opens over the window */ }
export const begin = given => { hooks = given; }, showing = () => at !== null;
// What passes between him and one CEO: its thread's id and file, his lines in it {key, text, at}, those behind the one under way, what failed
// {text, why, at, back: his field has it again}, and the line half written on its page. unsent: what failed, for the dashboard to name too.
const talk = ceo => talks.get(ceo) ?? talks.set(ceo, {ceo, id: null, text: null, file: null, mine: [], queue: [], busy: false, failed: null, typed: ""}).get(ceo);
export const unsent = () => [...talks.values()].filter(th => th.failed && (th.typed.trim() || !th.failed.back));
const back = th => { if (th.failed && !th.failed.back && !th.typed.trim()) [th.typed, th.failed.back] = [th.failed.text, true]; };
// His line goes at once, or once the line before it is received; the first answer names the thread.
export function send(ceo, text) {
  const th = talk(ceo); if (th.failed?.back) th.failed = null;  // sent again, or left for this one
  th.mine.push({key: `sent ${++count}`, text, at: Date.now() / 1000}); th.queue.push(text); back(th); go(th);
  if (at?.th === th) at.show(false, true);
}
function go(th) {
  if (th.busy || !th.queue.length) return;
  const text = th.queue.shift(); th.busy = true;
  reach("tell", {ceo: th.ceo, thread: th.id, line: text}).then(out => {
    th.busy = false; th.id ??= String(out).split("\n").map(l => l.trim()).filter(Boolean).pop() ?? null; go(th);
  }, why => {  // what failed and every line behind it come back, in order, to the field once it is free
    const lines = [text, ...th.queue.splice(0)], old = th.failed && !th.failed.back ? [th.failed.text] : []; th.mine.splice(-lines.length);
    th.busy = false; th.failed = {text: [...old, ...lines].join(" "), why: reason(why), at: Date.now() / 1000, back: false}; back(th); hooks.draw?.();
  }).then(() => { if (at?.th === th) { at.show(); at.look(); } });
}
// Opens a CEO's page; staff(): its members as last read; from: what gets the keyboard once he leaves it.
export function open(ceo, staff, from) {
  const el = document.getElementById?.("side"), th = talk(ceo); if (!el?.querySelector) return;  // a test's document without a page
  if (at?.th === th) return void (at.from = from, at.field.focus({preventScroll: true}));  // it stands there already
  const comes = !at; quit(); back(th); el.innerHTML = page(ceo); stand(true);
  at = {th, from, ...follow(el, th, staff)}; at.field.focus({preventScroll: true});
  if (comes && !calm()) el.animate([{transform: "translateY(10px)", opacity: 0}, {transform: "none", opacity: 1}], {duration: 260, easing: "cubic-bezier(.22, .8, .24, 1)"});
}
// How it stands: beside the dashboard, which stays in his hands, or over it, which is then unseen and out of reach, as in a window too narrow for both.
function stand(on) {
  const [el, main] = ["side", "main"].map(id => document.getElementById(id)), two = on && aside && innerWidth > 700, look = document.body.classList, turned = two && !look.contains("beside");
  el.hidden = !on; main.inert = on && !two; look.toggle("paged", on && !two); look.toggle("beside", two);
  if (on) { const size = el.querySelector(".size"); size.title = size.ariaLabel = two ? "Open over the window" : "Set beside the dashboard"; }
  if (turned) hooks.draw?.();  // seen again, and narrower: its planets turn, and its pins stand on their parts
}
// Stops the open page. A thread whose every line is answered is closed: his next line opens another.
function quit() {
  if (!at) return; const {th, stop} = at; hush(); stop(); at = null;
  if (settled(th)) Object.assign(th, {id: null, text: null, file: null, mine: []});
}
// Leaves it, for the dashboard or a member's chat there.
function leave(member) {
  const {th, from} = at; quit(); stand(false); document.getElementById("side").innerHTML = "";
  member ? hooks.member(th.ceo, member) : hooks.draw();
  (!member && document.querySelector(from) || document.querySelector("#main .give input"))?.focus({preventScroll: true});
}
// Fills the open page and keeps it true until stop(). said: the items read, oldest first, have their keys; end, older: the reader's marks to ask on from; stands:
// the pieces drawn, {html, el} by key, in shown as they stand; none: why there are none; block: the line whose block stands; unseen: something new waits below; home: he rests there;
// held: the words he read at the last change of shape {line: a range on their first letter, y: their height in the window, now: where that change left them}.
function follow(el, th, staff) {
  const [box, flow, first, state, shared, others, newer, field] = [".thread", ".flow", ".newest", ".hd small", ".hd em", ".others", ".newer", "textarea"].map(q => el.querySelector(q));
  const have = new Set(), busy = new Set(), stands = new Map(), blank = document.createElement("template"), write = (one, words) => { if (one.textContent !== words) one.textContent = words; };
  const top = one => one.getBoundingClientRect().top, y = one => top(one) - top(box), later = () => [...flow.querySelectorAll(".newest ~ .says:not(.aside)")], drawn = stays => pieces(said, th, Date.now() / 1000, stays);
  let said = [], end = null, older = null, shown = [], none = "", crew = "", block = null, unseen = false, home = true, held = null, over = false, readAt = null;
  // Home is the block of his newest line, whatever the CEO says later to its agents: that stands below, and one button counts it and leads there.
  function hint() {
    home = Math.abs(y(first)) < 3; const up = y(first) > 3, n = up ? 0 : later().filter(one => y(one) > box.clientHeight - 48).length;
    const room = parseFloat(flow.style.paddingBottom) || 0, rest = box.scrollHeight - box.scrollTop - box.clientHeight - room; unseen &&= rest > 48; if (room && rest >= 0) flow.style.paddingBottom = "";  // turn's
    el.classList.toggle("up", up); newer.toggleAttribute("hidden", !n && !unseen); if (n || unseen) write(newer, n ? `${n} later answer${n > 1 ? "s" : ""} ↓` : "New below ↓");
  }
  // Draws the talk and keeps his place: home, else the first words well in sight that are still there after it, and the block too, though a newer line of his
  // came. A piece that did not change is not touched: a selection or a scrolled drawing in it stays. news: something came below; act: he asked for home.
  function lay(news, act) {
    home = act || Math.abs(y(first)) < 3; const edge = top(box), of = key => stands.get(key).el;
    const spots = home ? [] : shown.filter(key => of(key).getBoundingClientRect().bottom > edge + 100).slice(0, 9).map(key => [key, y(of(key))]), all = drawn(home ? null : block);
    if (!all.length && none) all.push({key: "none", html: `<p class="none">${none}</p>`, newest: true});
    const next = all.map(one => one.key), keys = new Set(next), from = Math.max(0, all.findIndex(one => one.newest)), to = all.findLastIndex(one => one.newest) + 1;
    const open = shown.filter(key => of(key).open), turns = keys => new Set(keys.map(key => stands.get(key).turn)), [opened, gone] = [turns(open), turns(open.filter(key => !keys.has(key)))];
    for (const key of shown) if (!keys.has(key)) { of(key).remove(); stands.delete(key); }
    for (const {key, html, turn} of all) {
      const old = stands.get(key); if (old?.html === html) continue;
      blank.innerHTML = html; stands.set(key, {html, turn, el: blank.content.firstElementChild});
      if (turn) of(key).open = old ? old.el.open || gone.has(turn) : opened.has(turn);  // a turn's notes he unfolded stay so, also where its folds part or become one
      if (old) old.el.replaceWith(of(key));
    }
    const put = (into, els) => { let here = into.firstElementChild; for (const one of els) one === here ? here = here.nextElementSibling : into.insertBefore(one, here); };
    put(first, [first.firstElementChild, ...next.slice(from, to).map(of)]); put(flow, [...next.slice(0, from).map(of), first, ...next.slice(to).map(of)]); fit();
    const left = spots.filter(([key]) => keys.has(key)), still = ([key]) => [-1, 1].some(by => shown[shown.indexOf(key) + by] === next[next.indexOf(key) + by]);  // beside the same piece
    const [spot, was] = left.find(still) ?? left[0] ?? []; if (home || spot) box.scrollTop += home ? y(first) : y(of(spot)) - was;
    [shown, unseen, block] = [next, !home && (unseen || !!news), all[from]?.newest]; hint();
  }
  // A drawing wider than the talk has the button that shows it whole: all measured, then all set.
  const fit = () => [...flow.querySelectorAll(".scene")].map(one => [one, one.firstChild.scrollWidth > one.firstChild.clientWidth + 1]).forEach(([one, cut]) => one.classList.toggle("wide", cut));
  function whole(drawing) {  // over the window, as large as fits
    const sheet = document.createElement("dialog"), one = drawing.cloneNode(true); sheet.append(one); el.append(sheet); sheet.showModal(); sheet.addEventListener("close", () => sheet.remove());
    one.style.fontSize = `${Math.max(7, Math.min(17, 12.5 * Math.min((innerWidth - 60) / one.scrollWidth, (innerHeight - 60) / one.scrollHeight)))}px`;
  }
  // The first line that stands whole under the talk's faded edge, by the letter it begins with: in another width that line breaks elsewhere, and its message
  // begins far from it. Each text is halved until the letter is found; a line that a fold hides is none.
  function reading() {
    const edge = top(box) + FADE, line = document.createRange(), n = shown.findIndex(key => stands.get(key).el.getBoundingClientRect().bottom > edge);
    for (const key of n < 0 ? [] : shown.slice(n, n + 9)) for (const walk = document.createTreeWalker(stands.get(key).el, NodeFilter.SHOW_TEXT); walk.nextNode();) {
      const text = walk.currentNode, under = end => { line.setStart(text, 0); line.setEnd(text, end); return [...line.getClientRects()].at(-1)?.top >= edge; };
      let [from, to] = [0, text.length]; if (!under(to)) continue;
      while (to - from > 1) { const half = (from + to) >> 1; under(half) ? to = half : from = half; }
      line.setStart(text, to - 1); line.setEnd(text, to); const b = line.getBoundingClientRect();
      if (document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2) === text.parentNode) return {line, y: b.y};
    }
    return null;
  }
  // His line takes its rows from the talk's end alone: the block of his newest line, as high as the talk, stays as high as it was, so nothing he reads after it moves.
  const grown = () => first.style.setProperty("--grown", `${field.offsetHeight - 52}px`), room = new ResizeObserver(() => { grown(); hint(); }); room.observe(field);
  // Another shape, by change. At home he stays at home; else the words he reads stay at their height in the window, or a few px lower, clear of the edge, the same ones until he
  // scrolls, however often he presses. Where the talk ends too soon to hold them there, it gets room under it until he moves on. done: the change is made already,
  // the window's own: then only home is known, from before it.
  function turn(change, done) {
    if (!done) home = Math.abs(y(first)) < 3; if (!home && !(held && Math.abs(top(held.line) - held.now) < 2)) held = reading();
    const inner = held?.line.startContainer.parentElement.closest(".me details div"), deep = inner && top(held.line) - top(inner);  // a pasted text scrolls by itself
    change(); grown(); if (field.selectionStart === field.value.length) field.scrollTop = field.scrollHeight; flow.style.paddingBottom = ""; fit(); if (inner) inner.scrollTop += top(held.line) - top(inner) - deep;
    if (home) box.scrollTop += y(first);
    else if (held) {
      const off = () => top(held.line) - Math.max(held.y, Math.min(held.y + 11, top(box) + FADE)), fold = held.line.startContainer.parentElement.closest(".long");
      if (fold && held.line.getBoundingClientRect().bottom > fold.getBoundingClientRect().bottom) press(fold.nextElementSibling);  // his long line, cut short above them now
      box.scrollTop += off(); if (off() > 1) { flow.style.paddingBottom = `${Math.ceil(off())}px`; box.scrollTop += off(); } held.now = top(held.line);
    }
    hint();
  }
  // Asks the app, one question of a kind at a time and none once the page closed; what comes after that is dropped.
  const ask = (name, args, then, failed, key = name + args.before) => !over && !busy.has(key) && busy.add(key) && reach(name, args).finally(() => busy.delete(key))
    .then(text => over || then(text)).catch(why => over || failed?.(why));
  const unread = all => all.flatMap(({chat, items}) => items.map(one => ({...one, chat, key: `${one.id} ${one.text}`}))).filter(one => !have.has(one.key) && have.add(one.key));
  const read = () => ask("talk", {project: th.ceo, ...(end && {after: end})}, text => {
    const got = JSON.parse(text), all = got.found ? unread(got.parts ?? [{chat: said.at(-1)?.chat, items: got.new}]) : [], fresh = !got.found && !none;
    const now = Date.now() / 1000, old = got.found && !(now - got.now <= STALE);
    readAt = old ? (Number.isFinite(got.now) ? got.now : readAt) : now;
    write(state, doing(old ? {is: "stale", since: readAt} : got.found ? got.state : {is: "none"}, old ? now : got.now ?? now)); write(shared, got.shared ? `one chat with ${whose(got.shared)}` : "");
    if (fresh) none = "No conversation of this CEO is on this Mac. A line you send still reaches it, and its answer stands here.";
    if (!said.length) older = got.older;
    end = got.end; said.push(...all); if (all.length || fresh) lay(true); above();
  }, () => { end = null; readAt = null; write(state, doing({is: "unreadable"}, Date.now() / 1000)); });  // then it is asked for as at first
  const above = () => older && box.scrollTop < 400 && ask("talk", {project: th.ceo, before: older}, text => {  // the page before, once he comes near its place
    const got = JSON.parse(text); older = got.older; said = [...unread(got.parts), ...said]; lay(); above();
  });
  const show = (news, act) => { if (field.value !== th.typed) { field.value = th.typed; field.scrollTop = field.scrollHeight; placed(); } lay(news, act); };
  const voice = {el, field, typed: words => { th.typed = words; if (words) field.value = words; else { back(th); show(); } }};
  const look = () => {
    if (document.hidden) return; const now = mates(th.ceo, staff()); if (now !== crew) others.innerHTML = crew = now;
    planets(el);
    if (readAt !== null && Date.now() / 1000 - readAt > STALE) write(state, doing({is: "stale", since: readAt}, Date.now() / 1000));
    read(); above();
    if (th.id) ask("tell_thread", {ceo: th.ceo, id: th.id}, text => { if (text !== th.text) { th.file = thread(th.text = text) ?? th.file; show(true); } });
  };
  const slide = px => box.scrollBy({top: px, behavior: calm() ? "auto" : "smooth"}), press = hit => {
    if (hit.matches(".shut, [data-mate]")) leave(hit.dataset.mate);
    else if (hit.matches(".size")) {
      aside = !aside; try { localStorage.setItem("chat", aside ? "beside" : "over"); } catch { /* kept until the app closes */ }
      turn(() => stand(true)); if (!aside && !el.contains(document.activeElement)) field.focus({preventScroll: true});  // the keyboard was on the dashboard, now covered
    } else if (hit.matches(".wider")) whole(hit.previousElementSibling);
    else if (hit.matches(".speak, .tongue button")) speak(hit, voice);
    else if (hit.matches(".kbd")) { hush(); const text = th.typed.trim(); if (text) { th.typed = ""; send(th.ceo, text); } }
    else if (hit.matches(".newer") && drawn().find(one => one.newest)?.newest !== block) lay(false, true);
    else if (hit.matches(".newer")) slide(el.matches(".up") ? y(first) : y(later().at(-1) ?? flow.lastElementChild) - 24);
    else if (hit.matches(".earlier")) slide(-.8 * box.clientHeight);
    else if (hit.matches(".all")) { hit.previousElementSibling.classList.remove("long"); hit.remove(); }
    else if (hit.dataset.url) reach("open_link", {url: hit.dataset.url}).catch(why => { hit.title = `Not opened: ${reason(why)}`; });
  };
  const every = setInterval(look, 2000); box.addEventListener("scroll", () => { hint(); above(); }); document.addEventListener("visibilitychange", look); flow.addEventListener("toggle", fit, true); ready(voice); show(); look();
  return {field, show, look, press, turn, stop() { over = true; clearInterval(every); room.disconnect(); document.removeEventListener("visibilitychange", look); }};
}
// Every press and key on the page is its own: the dashboard, which listens after this, hears none. Beside it, a key with the keyboard on neither belongs to
// the half he last pressed or typed in. The buttons that change the shape or listen take no keyboard from his line; any press closes a drawing shown whole, alone.
const own = event => at && event.target.closest?.("#side") && !event.stopImmediatePropagation();
for (const kind of ["pointerdown", "focusin"]) document.addEventListener(kind, event => { here = !!event.target.closest?.("#side"); }, true);
document.addEventListener("mousedown", event => { if (event.target.closest?.("#side :is(.size, .speak, .tongue button)")) event.preventDefault(); });
document.addEventListener("click", event => {
  if (!own(event)) return; const sheet = event.target.closest("dialog"), hit = event.target.closest("button, [data-url]"); if (sheet) sheet.close(); else if (hit) at.press(hit);
});
window.addEventListener("resize", () => at?.turn(() => stand(true), true));
// A break he pastes is a space at once: put in as if he typed it, so that he can undo it, and mended in the line where one came in another way.
document.addEventListener("paste", event => {
  const text = event.clipboardData?.getData("text/plain") ?? ""; if (event.target !== at?.field || flat(text) === text) return;
  event.preventDefault(); document.execCommand("insertText", false, flat(text));
});
document.addEventListener("input", event => {
  if (!own(event)) return; const {th, field} = at, {value, selectionStart: end} = field; th.typed = flat(value);
  if (th.typed !== value) { field.value = th.typed; field.setSelectionRange(...Array(2).fill(flat(value.slice(0, end)).length)); placed(); }
  if (field.selectionEnd === field.value.length) field.scrollTop = field.scrollHeight;  // words put in by a script, as a paste is, or by the line above scroll nothing by themselves
  if (!th.typed) { back(th); at.show(); }
});
document.addEventListener("keydown", event => {
  const half = event.target.closest?.("#side, #main")?.id, sheet = at && document.querySelector("#side dialog");
  if (!at || document.body.matches(".beside") && !(half ? half === "side" : here)) return; event.stopImmediatePropagation();
  const writes = event.target === at.field; if (event.key === "Enter" && !event.isComposing && (writes || event.repeat && event.target.matches?.("button"))) event.preventDefault();  // it writes no break, and held down it presses once
  if (event.isComposing || event.repeat) return;
  if (event.key === "Escape") sheet ? sheet.close() : hush(true) || leave(); else if (event.key === "Enter" && (writes ? !event.shiftKey : event.target.matches?.("[data-url]"))) at.press(writes ? document.querySelector("#side .kbd") : event.target);
});
