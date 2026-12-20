// The owner's one line to a CEO under the column's list (design/2026-12-16-calm-column, lean cut): the chip naming who
// answers, the field, one Enter button, the chooser, the thread read back. Pure: view.js keeps his say and every call.
import {esc} from "./model.js";
import {projects} from "./calm.js";

// The line's project unless he picked one: the last row opened, else kernel, else the first project row, else first CEO.
export function home(m, open) {
  const names = m.ceos.map(one => one.name);
  return [...open].reverse().find(name => names.includes(name)) ?? (names.includes("kernel") ? "kernel" : projects(m).rows[0]?.name ?? names[0] ?? null);
}
export const target = (m, open, pick) => pick ?? {ceo: home(m, open), to: null}, same = (a, b) => !!a && !!b && a.ceo === b.ceo && a.to === b.to;
const his = th => th.file.lines.flatMap((l, i, all) => (l.who === "owner" ? [(all[i + 1] ?? l).who !== "owner"] : []));  // each: answered
export const settled = th => !!th?.file && !th.busy && !th.failed && his(th).length >= th.mine.length && his(th).every(Boolean);
export const chip = t => `to ${t.to ? `the ${t.to}` : `${t.ceo}'s CEO`}`, upper = word => word.charAt(0).toUpperCase() + word.slice(1);

// The chooser: the line's project's CEO (at), its staff (the names of its members as read), then every other CEO in
// the board's order; a group word, or an item.
export function choices(m, open, t, staff = [], at = home(m, open)) {
  const item = (ceo, to, text) => ({ceo, to, text, on: same({ceo, to}, t)});
  const others = m.ceos.filter(one => one.name !== at).map(one => item(one.name, null, `${one.name}'s CEO`));
  return [item(at, null, `${at}'s CEO`), ...(staff.length ? ["Its staff", ...staff.map(s => item(at, s, upper(s)))] : []),
    ...(others.length ? ["Other CEOs", ...others] : [])];
}

// The thread as printed: {awake, lines: [{who, text}]}, a line's who "owner" or its answerer; null for anything else.
export function thread(text) {
  let one;
  try { one = JSON.parse(text); } catch { return null; }
  const fine = l => l !== null && typeof l === "object" && typeof l.who === "string" && l.who && typeof l.text === "string";
  return one !== null && typeof one === "object" && typeof one.awake === "boolean" && Array.isArray(one.lines) && one.lines.every(fine)
    ? {awake: one.awake, lines: one.lines.map(({who, text}) => ({who, text}))} : null;
}

// The thread under the line, th = {id, file, mine, busy, failed}: the mark once read, his lines (the file's, then those
// not in it yet), the answers, then "received" until an answer follows his newest line, or what failed.
export function talk(th, side = "") {
  if (!th) return `<div class="talk"><div class="thread"></div>${side}</div>`;
  const lines = th.file ? [...th.file.lines] : [], had = lines.filter(l => l.who === "owner").length;
  lines.push(...th.mine.slice(had).map(text => ({who: "owner", text})), ...(th.failed ? [{who: "owner", text: th.failed.text}] : []));
  const mark = th.file ? `<div class="th"><span class="who"${th.file.awake ? "" : " data-asleep"}><i></i>CEO · ${
    th.file.awake ? "awake in its chat" : "asleep, the watch has the eye"}</span></div>` : "";
  const end = th.failed ? `<div class="terr">${esc(th.failed.why)}</div>`
    : th.id && !th.busy && lines.at(-1)?.who === "owner" ? '<div class="rcv">received</div>' : "";
  return `<div class="talk"><div class="thread">${mark}${lines.map(l => (l.who === "owner" ? `<div class="me">${esc(l.text)}</div>`
    : `<div class="it"><b>${esc(l.who === "ceo" ? "CEO" : l.who)}</b><span>${esc(l.text)}</span></div>`)).join("")}${end}</div>${side}</div>`;
}

// The line, the chooser while open, the thread when one is open; nothing with no CEO to tell. The Enter button sits in a
// .give of its own over the line's end, so the line's words are the chip's alone; both are the one part pinned as `line`.
// staff (staff.js): the project they are of (at), its members' names, the crew drawn after the line (the Enter button
// moves left by its width) and the members drawn beside the thread.
export function line(m, open, say, staff = {names: [], crew: "", members: ""}) {
  const t = target(m, open, say.pick);
  if (!t.ceo) return "";
  const menu = say.menu ? `<div class="chooser" role="menu">${choices(m, open, t, staff.names, staff.at).map(c => (typeof c === "string" ? `<div class="cg">${c}</div>`
    : `<button type="button" class="ch" role="menuitemradio" aria-checked="${c.on}" data-ceo="${esc(c.ceo)}"${c.to ? ` data-member="${esc(c.to)}"` : ""}>${
      ""}<span class="cic"></span><span class="cl">${esc(c.text)}</span><i>✓</i></button>`)).join("")}</div>` : "";
  const shift = staff.crew ? ` style="--crew: ${38 * staff.names.length + 18}px"` : "";  // 32-px icons, 6-px gaps and padding, 12-px gap
  return `<div class="say"${shift}><div class="bar" data-pin="line"><div class="give"><div class="line"><button type="button" class="to" aria-expanded="${say.menu}">${esc(chip(t))} <i>▾</i></button>${
    ""}<input type="text" placeholder="One line" autocomplete="off" spellcheck="false"></div>${staff.crew}</div>${
    ""}<div class="give send"><button type="button" class="kbd" aria-label="Send">⏎</button></div></div>${menu}</div>${say.thread || staff.members ? talk(say.thread, staff.members) : ""}`;
}
