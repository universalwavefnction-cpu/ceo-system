// The owner's one line to a CEO under the column's list (design/2026-12-16-calm-column, lean cut): the chip naming who
// answers, the field, one Enter button, the chooser; and a thread of his lines as printed. Pure: view.js and side.js do every call.
import {called, esc, utc} from "./model.js";
import {projects} from "./calm.js";

// The line's project unless he picked one: the last row opened, else kernel, else the first project row, else first CEO.
export function home(m, open) {
  const names = m.ceos.map(one => one.name);
  return [...open].reverse().find(name => names.includes(name)) ?? (names.includes("kernel") ? "kernel" : projects(m).rows[0]?.name ?? names[0] ?? null);
}
export const target = (m, open, pick) => pick ?? {ceo: home(m, open), to: null}, same = (a, b) => !!a && !!b && a.ceo === b.ceo && a.to === b.to;
const his = th => th.file.lines.flatMap((l, i, all) => (l.who === "owner" ? [(all[i + 1] ?? l).who !== "owner"] : []));  // each: answered
export const settled = th => !!th?.file && !th.busy && !th.failed && his(th).length >= th.mine.length && his(th).every(Boolean);
export const chip = t => `to ${t.to ? `the ${t.to.replaceAll("-", " ")}` : `${t.ceo}'s CEO`}`;

// The chooser: the line's project's CEO (at), its staff (the names of its members as read), then every other CEO in
// the board's order; a group word, or an item.
export function choices(m, open, t, staff = [], at = home(m, open)) {
  const item = (ceo, to, text) => ({ceo, to, text, on: same({ceo, to}, t)});
  const others = m.ceos.filter(one => one.name !== at).map(one => item(one.name, null, `${one.name}'s CEO`));
  return [item(at, null, `${at}'s CEO`), ...(staff.length ? ["Its staff", ...staff.map(s => item(at, s, called(s)))] : []),
    ...(others.length ? ["Other CEOs", ...others] : [])];
}

// The thread as printed: {lines: [{who, text, at, id?, stands?: how one given to a living chat stands}], waiting?}, a line's who "owner" or its answerer; null for anything else.
export function thread(text) {
  let one;
  try { one = JSON.parse(text); } catch { return null; }
  const fine = l => l !== null && typeof l === "object" && typeof l.who === "string" && l.who && typeof l.text === "string";
  return one !== null && typeof one === "object" && Array.isArray(one.lines) && one.lines.every(fine)
    ? {lines: one.lines.map(({who, text, at, id, stands}) => ({who, text, at: utc(at), id, stands: typeof stands === "string" ? stands : ""})),
      ...(typeof one.waiting === "string" && one.waiting ? {waiting: one.waiting} : {})} : null;
}

// The line, the chooser while open; nothing with no CEO to tell. The Enter button sits in a
// .give of its own over the line's end, so the line's words are the chip's alone; both are the one part pinned as `line`.
// staff: the line's project (at), its members' names for the chooser, the open one's chat (staff.js), drawn under it.
export function line(m, open, say, staff = {names: [], chat: ""}) {
  const t = target(m, open, say.pick);
  if (!t.ceo) return "";
  const menu = say.menu ? `<div class="chooser" role="menu">${choices(m, open, t, staff.names, staff.at).map(c => (typeof c === "string" ? `<div class="cg">${c}</div>`
    : `<button type="button" class="ch" role="menuitemradio" aria-checked="${c.on}" data-ceo="${esc(c.ceo)}"${c.to ? ` data-member="${esc(c.to)}"` : ""}>${
      ""}<span class="cic"></span><span class="cl">${esc(c.text)}</span><i>✓</i></button>`)).join("")}</div>` : "";
  return `<div class="say"><div class="bar" data-pin="line"><div class="give"><div class="line"><button type="button" class="to" aria-expanded="${say.menu}">${esc(chip(t))} <i>▾</i></button>${
    ""}<input type="text" placeholder="One line" autocomplete="off" spellcheck="false"></div></div>${
    ""}<div class="give send"><button type="button" class="kbd" aria-label="Send">⏎</button></div></div>${menu}</div>${staff.chat}`;
}
