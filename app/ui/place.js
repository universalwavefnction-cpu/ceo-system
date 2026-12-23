// What a project's row opens to, in its place (design/2026-12-22-see-talk-assign/open-project): its goal, the goal's pieces
// and what moves on the left, its agents on the right, its CEO first; and what any row ends with (../the-chat/planets.png).
// Pure: calm.js draws it in and under the row, view.js does every press. It says only what the board holds: what it leaves out
// is left out here too.
import {ago, called, esc, upper, utc} from "./model.js";
import {orb} from "./planet.js";
import {asks, waiting} from "./staff.js";

const list = value => (Array.isArray(value) ? value : []), text = value => (typeof value === "string" ? value : "");
// An order's sentence without its round and its review's history; a long one ends at its first colon.
export function brief(words) {
  const one = text(words).replace(/\.$/, "").replace(/[,:]\s*(round \d+|revised)\b.*$/i, ""), at = one.indexOf(": ");
  return upper(one.length > 56 && at > 14 ? one.slice(0, at) : one);
}

// A counted goal as one line of pieces, landed, in review, building, still to come, then how many of each. Past MOST each
// piece drawn stands for several orders. The gaps and the corners are 3 px at the goal's 415 px; past 40 the gaps narrow and
// the corners are square.
const MOST = 200, WIDE = 415;
function pieces(i) {
  const orders = list(i.steps).flatMap(s => list(s?.orders)), of = state => orders.filter(o => o?.state === state).length;
  const left = i.planned - i.merged, review = Math.min(left, of("in review")), build = Math.min(left - review, of("building"));
  const n = Math.min(i.planned, MOST), gap = Math.min(.3, (3 * n) / WIDE), round = n > 40 ? "" : ` rx="${gap}" ry="3"`, ends = [i.merged, i.merged + review, i.merged + review + build];
  const kinds = Array.from({length: n}, (_, at) => "mrbn"[ends.filter(end => (at * i.planned) / n >= end).length]);
  const key = [[i.merged, "landed", "m"], [review, "in review", "r"], [build, "building", "b"], [left - review - build, "to come", "n"]];
  return `<svg class="pcs" viewBox="0 0 ${n - gap} 8" preserveAspectRatio="none" aria-hidden="true"><linearGradient id="sunset" gradientUnits="userSpaceOnUse" x2="${
    kinds.lastIndexOf("m") + 1}"><stop stop-color="#f5ae7a"/><stop offset=".55" stop-color="#d6619b"/><stop offset="1" stop-color="#8d45b6"/></linearGradient>${
    kinds.map((k, at) => `<rect class="${k}"${k === "m" ? ' fill="url(#sunset)"' : ""} x="${at}" width="${1 - gap}" height="8"${round}/>`).join("")}</svg>${
    ""}<p class="key">${key.filter(([count]) => count).map(([count, words, k]) => `<span><i class="${k}"></i>${count} ${words}</span>`).join("")}</p>`;
}
// What comes next: of the orders in line the one with the fewest pieces to land before it, the first of equals (an older kernel's
// board counts none), else the first step nobody has started.
function next(i) {
  const steps = list(i.steps), line = steps.flatMap(s => list(s?.orders)).filter(o => o?.state === "queued");
  const behind = o => (Number.isInteger(o.behind) ? o.behind : Infinity), least = Math.min(...line.map(behind));
  const order = line.find(o => behind(o) === least);
  return brief(order ? order.title : text(steps.find(s => s?.state === "not started")?.text).replace(/ \(\d+ orders?\)$/, ""));
}

const NEED = {try: "to try", taste: "for your taste", blocker: "blocked", press: "to press"}, SHOWN = 3;  // the moving orders named
const drawn = (path, words, kind = "then") => `<li class="${kind}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg><span class="what" title="${esc(words)}">${esc(words)}</span></li>`;
const others = (n, words) => (n > SHOWN ? [`<li class="then"><span></span><span class="what">and ${n - SHOWN} more${words}</span></li>`] : []);
// The goal's half; row.why says why its pieces are not counted, mine is what waits on him here. The button to the rest names
// that first, so that the row's dot is explained, then the goals, else the fixes.
function goal(row, ui, now, mine) {
  const i = row.shown, goals = row.book.intents.length, fixes = row.book.fixes ? row.book.fixes.built + row.book.fixes.stuck : 0, then = i ? next(i) : "";
  const needs = Object.keys(NEED).map(kind => [kind, mine.filter(one => one.kind === kind).length]).filter(([, count]) => count);
  const rest = [...needs.map(([kind, count]) => `<span data-k="${kind}">${count} ${NEED[kind]}</span>`), goals > 1 ? `${goals} goals` : fixes ? `${fixes} fix${fixes === 1 ? "" : "es"}` : ""]
    .filter(Boolean).join(" · ") || "more";
  const news = (row.fresh?.all ?? []).map(({title}) => drawn("m5 12.5 4.5 4.5L19 7.5", `Landed: ${brief(title)}`, "came"));  // what landed while he was away stands first
  const moves = row.live.slice(0, SHOWN).map(({role, what, at}) => `<li>${orb(row.name, role, 22, true, role === "worker" ? "builder" : role)}<span><span class="what" title="${
    esc(brief(what))}">${esc(brief(what))}</span><small>${role === "worker" ? "building" : "in review"}${at === null ? "" : ` · ${ago(at, now).replace(/ ago$/, "")}`}</small></span></li>`);
  moves.unshift(...news.slice(0, SHOWN), ...others(news.length, " landed"));
  moves.push(...others(row.live.length, ""), ...(then ? [drawn("M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18m0 4.5V12l3.5 2", `Next: ${then}`)] : []));
  return `<section class="goal"${row.pin}><div class="gh"><b title="${esc(i ? i.title : "")}">${i ? esc(upper(i.title.replace(/^intent:\s*/i, ""))) : "No open goal"}</b>${
    ""}<button type="button" class="allg" tabindex="0" aria-expanded="${!!ui.more}"><span>${rest}</span> <i>▾</i></button></div>${i && !row.why ? pieces(i) : row.why ? `<p class="key">${esc(row.why)}</p>` : ""}${
    moves.length ? `<ul class="moves">${moves.join("")}</ul>` : i ? "" : '<p class="key">Nothing is being built now</p>'}</section>`;
}

// A member's hours as ceo.toml writes them: "30m", "1d", "09:30", or none.
function hours(every) {
  const [, n, unit] = /^(\d+)([mhd])$/.exec(text(every)) ?? [];
  return unit ? (n === "1" && unit === "d" ? "daily" : `every ${n} ${{m: "min", h: "h", d: "days"}[unit]}`) : text(every) ? `daily at ${every}` : "when you call";
}
// A member's one line: at work, else why it cannot run, else its hours and its last run; nothing when its name and trade are all
// the board says.
function said(one, busy, now) {
  if (busy) return text(one.working) ? "working" : "called";  // at work is the record's to say
  if (typeof one.refused === "string") return `cannot run: ${one.refused}`;
  if (one.last === undefined) return "";
  const end = utc(one.last?.end);
  return `${hours(one.every)}${end !== null ? ` · ${ago(end, now)}` : one.last === null ? " · no run yet" : ""}`;
}
// Whether a member is at work: the board says so, or his line to it is under way (ui.busy).
const works = (row, one, ui) => !!ui.busy?.(row.name, one.name) || !!text(one.working);
// One agent, the CEO when it has no name: a press aims the line at it. on: whether its chat is open; waits: what is said when it waits for him. In the Mac's window Tab
// passes by a button without a tabindex of its own.
const mate = (proj, name, words, on, busy, waits = "") => `<li><button type="button" class="mate${busy ? " busy" : ""}" tabindex="0" data-ceo="${esc(proj)}"${name === null ? "" : ` data-mate="${esc(name)}" aria-expanded="${on}"`}>${
  orb(proj, name, 42, busy, "", waits)}<span><b>${name === null ? "CEO" : esc(called(name))}</b>${words ? `<small title="${esc(words)}">${esc(words)}</small>` : ""}</span></button></li>`;
// What an agent prepared, a line each under it, those that wait first: a press opens its sheet (press.js).
const STATE = {waiting: "To press", "under way": "Under way", "not known": "Not known if done", done: "Done", failed: "Failed", no: "Put away",
  back: "Sent back, a new version is being made", unheard: "Not known if your answer arrived"};  // his answer, until the record says more
const prepared = (proj, one) => list(one.pieces).map(({key, state, what}) => `<li><button type="button" class="prep${waiting({state}) ? " open" : ""}" tabindex="0" data-ceo="${
  esc(proj)}" data-piece="${esc(key)}">${esc(`${STATE[state] ?? state}: ${what}`)}</button></li>`).join("");

// The open project: row as calm.js's projects() lists it, with why and pin. ui may hold more: its other goals shown;
// busy(project, name): his line to it is under way; member: the one whose chat is open {ceo, name}.
export function inside(row, ui, now, mine) {
  return `<div class="place" data-of="${esc(row.name)}">${goal(row, ui, now, mine)}<section class="team"><div class="gh"><b>Agents</b><button type="button" class="assign" tabindex="0" data-ceo="${esc(row.name)}">+ Assign agent</button></div><ul>${
    mate(row.name, null, "plans and decides")}${(row.staff ?? []).map(one => { const busy = works(row, one, ui);
      return mate(row.name, one.name, said(one, busy, now), ui.member?.ceo === row.name && ui.member.name === one.name, busy, asks(one)) + prepared(row.name, one); }).join("")}</ul></section></div>`;
}
// A row's end: how fresh its numbers are, then, while it is open, how much moves now, else its agents, very small: the CEO, then
// the first of its staff, any that wait for him before the others, those at work turning. A planet at work is silent, so who works, past the last one drawn too, is said in
// words that only a screen reader meets.
const MANY = 5;
export function end(row, fresh, open, ui) {
  if (open) return `<span class="pe">${fresh}${row.live.length ? `<span class="mv">${row.live.length} moving</span>` : ""}</span>`;
  const staff = row.staff ?? [], busy = staff.filter(one => works(row, one, ui)).map(one => one.name);
  const first = [...staff].sort((a, b) => !!asks(b) - !!asks(a)).slice(0, MANY - 1);  // still drawn in the staff's order
  return `<span class="pe">${fresh}<span class="tiny">${orb(row.name, null, 15)}${
    staff.filter(one => first.includes(one)).map(one => orb(row.name, one.name, 15, busy.includes(one.name), "", asks(one, `${called(one.name)} waits for you`))).join("")}</span></span>${
    busy.length ? `<span class="who">${esc(busy.map(called).join(", "))} working</span>` : ""}`;
}
