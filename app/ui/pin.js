// A pin the owner leaves on a part of the app (design/2026-12-16-calm-column, the mock's drop): pure, no DOM and no Tauri.
// A part's id names its project second (`need/<project>/<id>`, `row/<project>`); the book's pin rows (`ceo.py pin`) say
// what became of each pin; pinning.js draws them and sends a new one.
import {esc, utc} from "./model.js";

const DAY = 24 * 60 * 60 * 1000, whole = value => Number.isInteger(value) && value >= 0;

// Whose CEO a pin on this part goes to: the project its id names, else (the fold, the stamp, the line) the kernel's.
export const whose = where => String(where).split("/")[1] || "kernel";

// The next number of a CEO's pins, one above the highest it has.
export const next = pins => Math.max(0, ...pins.map(pin => pin.id)) + 1;

// What became of a pin: "sent", "taken · order 812", "fixed · 14 min"; any other state as given.
export function said(pin) {
  if (pin.state === "open") return "sent";
  if (pin.state === "taken") {
    const n = Number.isInteger(pin.order) ? pin.order : /^orders\/([0-9]+)-/.exec(String(pin.order ?? ""))?.[1];
    return n === undefined ? "taken" : `taken · order ${Number(n)}`;
  }
  if (pin.state !== "fixed") return String(pin.state);
  const m = pin.minutes;
  return !whole(m) ? "fixed" : `fixed · ${m < 60 ? `${m} min` : m < 2880 ? `${Math.floor(m / 60)} h` : `${Math.floor(m / 1440)} d`}`;
}

// Whether a pin is still dropped and listed at now: all are, but a fixed one whose fix is over 24 h old.
export function shown(pin, now) {
  const at = utc(pin.at);
  return !(pin.state === "fixed" && at !== null && whole(pin.minutes) && now - (at + pin.minutes * 60 * 1000) > DAY);
}

// The book's pins and those sent but not in it yet, by number; the book's row wins.
export const merged = (book, sent) => [...book, ...sent.filter(one => !book.some(pin => pin.id === one.id))].sort((a, b) => a.id - b.id);

// The drop: its number on the mock's open (ink) or done (sage) drop.
export const drop = (pin, more = "") => `<span class="pin ${pin.state === "fixed" ? "done" : "open"}"${more}>${esc(pin.id)}</span>`;

// The detail's list under its own heading: each pin's drop, its words, what became of it; nothing with none shown.
export function listed(pins, now) {
  const mine = pins.filter(pin => shown(pin, now));
  return mine.length ? `<p class="dh">Pins</p>${mine.map(pin => `<p class="dp">${drop(pin)}<span><q>${esc(pin.words)}</q> · ${esc(said(pin))}</span></p>`).join("")}` : "";
}
