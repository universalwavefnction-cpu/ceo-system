// A project's staff: the open one's chat under the line, and what lets it go. The members stand in their project
// (place.js). Pure: the board carries them (model.js: members), view.js reads them anew once a line of his has ended, and keeps
// which one is open and the line under way.
import {ago, esc, members as named, utc} from "./model.js";

const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
const text = value => (typeof value === "string" ? value : "");

// Whether a piece waits for his press; and the words that an agent waits for him, none when nothing it prepared does: its planet wears the ring by them.
export const waiting = piece => /^(waiting|not known)$/.test(piece?.state);
export const asks = (one, words = "Waits for you:") => (Array.isArray(one?.pieces) && one.pieces.some(waiting) ? words : "");

// The members of what `ceo.py staff --json` printed; null when it is no list.
export function members(printed) {
  try { return named(JSON.parse(printed)); } catch { return null; }
}
// A project's staff now: the board's, or what a read after his line said ({staff, at: the time of the board shown then}) until
// a newer board comes. One written while his line was under way comes later and still holds the run before, or lacks whom he added: it is not newer.
export function newest(one, read) {
  if (!read) return one.staff;
  const begun = member => utc(member.last?.start) ?? 0, held = name => one.staff?.find(member => member.name === name);
  const behind = read.staff.some(member => { const its = held(member.name);
    return its ? its.last !== undefined && begun(its) < begun(member) : utc(member.since) >= one.answered; });
  return one.answered > read.at && !behind ? one.staff : read.staff;
}

// The open member's chat: his line and what became of it, at work when the record says so, else what it made, with "Open what it made" (run.note: why it was
// not opened) when made(), or why it could not; nothing when an older kernel's board does not say. Then a line refused that waits for the field (run.held, each
// its own, oldest first), what failed, and what lets go one he assigned (since). His words are text, so only &, < and > are escaped: they read as typed.
const words = value => String(value).replace(/[&<>]/g, ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;"}[ch]));
export function chat(one, run) {
  const last = object(one.last) ? one.last : null, begun = utc(one.working), his = run.pending ?? (begun === null && last ? text(last.line) : null);
  const became = begun !== null ? `working · ${ago(begun, Date.now()).replace(/ ago$/, "")}` : run.pending !== null ? "sent" : !last ? one.last === undefined ? "" : "no run yet"
    : last.exit === 0 ? text(last.result) : `It could not: ${text(last.result) || "it did not say why"}`;
  const open = made(one) ? `<button type="button" class="pill ink"${run.note ? ` title="${esc(run.note)}"` : ""}>Open what it made</button>` : "";
  const bye = text(one.since) ? `<button type="button" class="bye" tabindex="0">${run.leaves ? "Letting it go…" : "Let go"}</button>` : "";
  return `<div class="mchat">${his === null ? "" : `<div class="me">${words(his)}</div>`}<div class="rr"><span>${esc(became)}</span>${open}</div>${
    (run.held ?? []).map(line => `<div class="me">${words(line)}</div>`).join("")}${run.failed === null ? "" : `<div class="terr">${esc(run.failed)}</div>`}${bye}</div>`;
}

// Whether a member's last run ended at exit 0 naming a file it made.
export const made = one => object(one.last) && typeof one.last.end === "string" && one.last.exit === 0 && !!text(one.last.artifact);
