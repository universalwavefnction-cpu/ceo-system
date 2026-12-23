// What stays under his hand while the page is drawn anew (view.js's draw): the button the keyboard is on, the scroll of the
// list and of the window; and, when what stands open changes, each part's one slide from where it stood to its new place. And the page itself, while
// his mouse button is down on it: the browser clicks only what is still there when he lets go.
const FULL = 260, EASE = "cubic-bezier(.22, .8, .24, 1)";
const PARTS = ".lanes, .lanes > *, .plist, .plist > *, .say", KEYS = "#main button, #main .confirm input";
let shown = null, slide = null, moves = [];  // what stood open at the last draw; the slide under way {at, from}; its animations

const all = query => [...document.querySelectorAll?.(query) ?? []], seen = query => all(query).filter(el => el.getClientRects().length);
// A button or a part by its kind and what it names, the same however often it is drawn; a lane and the list may both show one.
const name = el => [el.classList?.[0], JSON.stringify(el.dataset), (el.matches?.(".pill") && el.closest("[data-pin]")?.dataset.pin)
  || el.closest(".ln")?.dataset.k, !!el.closest(".plist")].join();
const top = el => el.getBoundingClientRect().top;
// A part's place in the part it moves with: a row's in the list, a lane's among the lanes, else in the window.
const place = el => { const frame = el.parentElement.closest(".plist, .lanes"); return top(el) - (frame ? top(frame) : 0); };

// Before a draw; shape: what stands open. After it, back() returns the scroll and the keyboard, then move() slides the parts
// and calls settled once they rest. A read of the board has the same shape: nothing moves, and a slide it falls into goes on.
export function hold(shape) {
  const turned = shown !== null && shown !== shape, parts = turned ? seen(PARTS) : [];
  if (parts.length) slide = {at: performance.now(), from: new Map(parts.map(el => [name(el), place(el)]))};
  shown = shape;
  for (const one of moves.splice(0)) one.cancel();  // what follows is measured at rest
  const list = document.querySelector(".plist"), kept = list?.scrollTop ?? 0, main = document.getElementById("main"), page = main?.scrollTop;
  // a list he scrolled keeps the first part it shows where it is, though a row or a line came in above it
  const first = kept > 0 && !turned ? seen(".plist > *").find(el => el.getBoundingClientRect().bottom > top(list)) : null;
  const same = first && name(first), stood = first && top(first) - top(list);
  const at = document.activeElement?.closest?.(KEYS), ring = !!at?.matches(":focus-visible"), caret = at?.matches("input") ? [at.selectionStart, at.selectionEnd] : null;
  // the button itself, else, when it is gone, the nearest before it (a folded project's row, a deleted line's "…"), else after; never Send
  const near = at ? all(KEYS).filter(el => el === at || !el.matches(".kbd")) : [], n = near.indexOf(at);
  const trail = at ? [at, ...near.slice(0, n).reverse(), ...near.slice(n + 1)].map(name) : [];
  return {
    back() {
      const now = document.querySelector(".plist"), held = same && seen(".plist > *").find(el => name(el) === same);
      if (now) now.scrollTop = kept;
      if (held) now.scrollTop += top(held) - top(now) - stood;
      if (page !== undefined && main.scrollTop !== page) main.scrollTop = page;
      if (!at || at.isConnected) return;
      const here = new Map(seen(KEYS).filter(el => !el.disabled).reverse().map(el => [name(el), el])), one = trail.find(key => here.has(key));
      here.get(one)?.focus({preventScroll: one === trail[0], focusVisible: ring});  // another button than his is scrolled into sight
      if (caret && one === trail[0]) here.get(one).setSelectionRange(...caret);
    },
    move(settled) {
      const gone = slide ? performance.now() - slide.at : FULL;
      if (gone >= FULL || matchMedia("(prefers-reduced-motion: reduce)").matches) return void (slide = null);
      const go = (el, way) => moves.push(Object.assign(el.animate(way, {duration: FULL, easing: EASE}), {currentTime: gone}));
      const rest = seen(PARTS).map(el => [el, slide.from.get(name(el)), place(el)]);
      // a part on its way past the end of what holds it shows no scrollbar there
      for (const el of all("#main, .plist")) if (el.scrollHeight <= el.clientHeight) go(el, [{overflow: "hidden"}, {overflow: "hidden"}]);
      for (const [el, from, y] of rest) {
        if (from === undefined) go(el, [{opacity: 0}, {opacity: 1}]);
        else if (Math.abs(from - y) > 1) go(el, [{transform: `translateY(${from - y}px)`}, {transform: "none"}]);
      }
      moves.at(-1)?.addEventListener("finish", settled);
    },
  };
}

// A press, from the button's going down until its click is handled. What Rust answers meanwhile (the board, the staff, a
// reply) waits, and so does all it changes: the press lands on what he saw. The first press on a window behind others needs
// it most, since the window's coming to the front reads the board.
let down = false, timer = null, due = Infinity;
const waits = [];
const clear = () => { clearTimeout(timer); timer = null; due = Infinity; };
const over = wait => {
  if (!down) return;
  const at = performance.now() + wait;
  if (at >= due) return;
  clearTimeout(timer);
  due = at;
  timer = setTimeout(() => { down = false; clear(); for (const go of waits.splice(0)) go(); }, wait);
};
// Resolves at once with no press under way, else once it is over.
export const still = () => (down ? new Promise(go => waits.push(go)) : Promise.resolve());
// Every call to Rust whose answer changes the page; the answer, or why there is none, comes once no press is under way.
export const reach = (name, args) => Promise.resolve().then(() => window.__TAURI__.core.invoke(name, args)).finally(still);
// Why a call failed, in the kernel's own words; failed also says whether anything is known of it: only the kernel's own no is.
const BUSY = /^the machine(?:'s (?:load is high|memory budget is spent)| is swapping): /;  // the kernel starts nothing there now; its numbers are not his
export const reason = why => { const said = String((why && why.message) || why).replace(/^((ceo|reach): )?(refused: )?/, "");
  return BUSY.test(said) ? "The computer it runs on is busy right now. Try again in a few minutes." : said; };
export const failed = why => (/\brefused: /.test((why && why.message) || why) ? "" : "Not known whether it arrived: ") + reason(why);
window.addEventListener("pointerdown", event => { if (event.button === 0) { clear(); down = true; } }, true);
// The click follows the release in the same task, so a timer comes after it. A Mac's Ctrl-click opens a menu, with no release.
for (const end of ["pointerup", "pointercancel", "contextmenu"]) window.addEventListener(end, () => over(0), true);
// A release this page never heard of: the pointer is back with no button down, or the window was left. A release still on
// its way has a moment to arrive; a later move never pushes back a wait already under way.
window.addEventListener("pointermove", event => { if (!event.buttons) over(200); }, true);
window.addEventListener("blur", () => over(200));
