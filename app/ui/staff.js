// A project's staff beside the line (design/2026-12-16-calm-column, lean cut): a quiet row of icons, and while talking
// the members small, each with its last run in one grey line, the open one's chat under it. Pure: view.js reads them
// (invoke("staff"), as `ceo.py staff --json` prints them) and keeps which one is open and the line under way.
import {ago, esc, utc} from "./model.js";
import {upper} from "./tell.js";

const GLYPH = {courier: '<path d="M2 7h9M8 4l3 3-3 3"/>', researcher: '<circle cx="6" cy="6" r="3.7"/><path d="M8.8 8.8l3.4 3.4"/>',
  checker: '<path d="M1.5 7S3.8 3.2 7 3.2 12.5 7 12.5 7 10.2 10.8 7 10.8 1.5 7 1.5 7z"/><circle cx="7" cy="7" r="1.7"/>',
  poster: '<path d="M2.5 5.6v2.8h2.2L9.5 11V3L4.7 5.6z"/><path d="M11.3 5.4a2.6 2.6 0 0 1 0 3.2"/>'};
const glyph = name => `<svg viewBox="0 0 14 14" aria-hidden="true">${GLYPH[name === "watch" ? "checker" : name] ?? '<circle cx="7" cy="7" r="2.5"/>'}</svg>`;
const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
const text = value => (typeof value === "string" ? value : "");

// The members of what `ceo.py staff --json` printed: each object with a name, the watch first, then the list's order.
export function members(printed) {
  let list;
  try { list = JSON.parse(printed); } catch { return []; }
  const kept = Array.isArray(list) ? list.filter(one => object(one) && typeof one.name === "string" && one.name) : [];
  return [...kept.filter(one => one.name === "watch"), ...kept.filter(one => one.name !== "watch")];
}

// A member's grey line: its refusal, else when its last run ended and what it said ("checked" for the watch), else nothing.
export function status(one, now) {
  if (typeof one.refused === "string") return one.refused;
  const end = object(one.last) ? utc(one.last.end) : null;
  if (end === null) return "";
  return `${one.name === "watch" ? "checked " : ""}${ago(end, now)} · ${text(one.last.result)}`;
}

// The open member's chat: his line still under way, else its last run (received while it runs), else none yet, with
// "Open what it made" (run.note: why it was not opened) when made(); a real agent of its trade when it may run; a line
// refused that waits for the field (run.held, each its own, oldest first), what failed. His words are text, so only &, < and > are escaped: they read as typed.
const words = value => String(value).replace(/[&<>]/g, ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;"}[ch]));
export function chat(one, run) {
  const last = object(one.last) ? one.last : null;
  const [me, rr] = run.pending !== null ? [run.pending, "received"] : last ? [text(last.line), last.end === null ? "received" : text(last.result)]
    : [null, "no run yet"];
  const open = made(one) ? `<button type="button" class="pill ink"${run.note ? ` title="${esc(run.note)}"` : ""}>Open what it made</button>` : "";
  const real = one.refused === null && text(one.trade) ? '<button type="button" class="real">open a real agent…</button>' : "";
  return `<div class="mchat">${me === null ? "" : `<div class="me">${words(me)}</div>`}<div class="rr"><span>${esc(rr)}</span>${open}</div>${real}${
    (run.held ?? []).map(line => `<div class="me">${words(line)}</div>`).join("")}${run.failed === null ? "" : `<div class="terr">${esc(run.failed)}</div>`}</div>`;
}

// Whether a member's last run ended at exit 0 naming a file it made.
export const made = one => object(one.last) && typeof one.last.end === "string" && one.last.exit === 0 && !!text(one.last.artifact);

// A real agent, aimed at by the chat's control (name: the member's) or the chooser's entry (no name): the chip, the
// field's placeholder, and the entry after the chooser's staff (on: picked).
export const aimed = agent => `to a real ${agent.name ?? "agent"}`, PLACE = "The job, e.g. cut Tuesday's video; it opens in a pane beside the CEO";
export const entry = on => `<button type="button" class="ch" role="menuitemradio" aria-checked="${on}" data-agent title="A visible agent in a pane beside ${
  ""}the CEO"><span class="cic"></span><span class="cl">＋ open a real agent…</span><i>✓</i></button>`;

// The crew beside the line: one round icon a member, its name for the ear alone; nothing for a project with none.
export const crew = staff => (staff.length ? `<div class="crew">${staff.map(one => `<button type="button" class="ci" data-member="${
  esc(one.name)}" aria-label="${esc(upper(one.name))}">${glyph(one.name)}</button>`).join("")}</div>` : "");

// The members while talking, open the one named open (run: its {pending, failed}), its chat under it.
export const roster = (staff, open, run, now) => (staff.length ? `<div class="members">${staff.map(one => {
  const on = one.name === open, said = status(one, now);
  return `<button type="button" class="mb" data-member="${esc(one.name)}" aria-expanded="${on}"><span class="ic">${glyph(one.name)}</span><b>${
    esc(upper(one.name))}</b><span class="st" title="${esc(said)}">${esc(said)}</span></button>${on ? chat(one, run) : ""}`;
}).join("")}</div>` : "");
