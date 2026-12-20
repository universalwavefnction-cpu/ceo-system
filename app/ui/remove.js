// Delete, the lean cut's (design/2026-12-16-calm-column): a quiet "…" on each intent of a project's click and on each old
// project with nothing open offers one word; the owner types it; a worker removes it (Rust's `remove`, tools/reach.py,
// the kernel's `ceo.py drop`) and the row leaves. Pure: view.js does every press and keeps what is open.
import {esc} from "./model.js";

// One row's key: an intent by its path, a project by its name.
export const key = (kind, project, what) => `${kind}\n${project}\n${what}`;
export const more = (kind, project, what) => `<button type="button" class="more" aria-label="More" data-kind="${
  kind}" data-proj="${esc(project)}" data-what="${esc(what)}">…</button>`;
export const menu = () => '<div class="mmenu"><button type="button" class="mdel">Delete</button></div>';
// The one line he types in, directly after its row; what is the intent's title or the project's name.
export const ask = (kind, project, what) => `<div class="confirm"><span class="cq">${kind === "project"
  ? `Type <b>delete</b>: ${esc(what)} leaves the app; its records stay.` : `Type <b>delete</b> to remove “${esc(what)}”.`}</span>${
  ""}<input type="text" aria-label="Type delete" placeholder="delete" autocomplete="off" spellcheck="false">${
  ""}<button type="button" class="kill" disabled>Delete</button><button type="button" class="cancel">Cancel</button></div>`;
// The kernel's word is exact: "DELETE" never enables the button.
export const ready = typed => typed.trim() === "delete";
export const going = () => "a worker is removing it…";

const intents = one => (one.book && Array.isArray(one.book.intents) ? one.book.intents : []);
// Every key the board lists: each CEO's, readable or not, and each intent of a book.
export const keys = m => new Set([...m.ceos, ...m.unreadable].flatMap(one => [key("project", one.name, one.name),
  ...intents(one).map(i => key("intent", one.name, i && i.intent))]));
// The model without what was removed and is still listed until the board is read again.
export function hide(m, gone) {
  if (!gone.size) return m;
  const kept = one => !gone.has(key("project", one.name, one.name));
  return {...m, unreadable: m.unreadable.filter(kept), ceos: m.ceos.filter(kept).map(one => (intents(one).length
    ? {...one, book: {...one.book, intents: intents(one).filter(i => !gone.has(key("intent", one.name, i && i.intent)))}} : one))};
}
