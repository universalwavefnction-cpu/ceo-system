// What landed while he was away. Of each project this Mac keeps the board he last saw: its own time, and by name every piece that stood landed on it, for
// a piece may reach the board after a later reading of it, and several land in one second. What came since is said by the board's times alone, for as long as
// he stays, and no more at his next return once it stood in his sight while he was there: as he came back to the window, pressed, typed or turned the wheel.
const KEY = "seen", kept = new Map();  // by project {at, known}: what he has seen by now
try {
  for (const [name, at, known] of JSON.parse(localStorage.getItem(KEY))) if (Number.isFinite(at) && Array.isArray(known)) kept.set(name, {at, known: new Set(known)});
} catch { /* nothing kept, or nowhere to keep it: each project is new here */ }
const from = new Map(kept);  // what the words he reads count from
let out = true, back = false, later = null;  // out: he is not at the window; back: he has come to it, and no reading of the board is drawn since
// A piece's two names, either enough to know it by: a new round of its order gives it another title.
const names = ({number, title, at}) => [number || title, title || number].map(name => `${name} ${at}`);
// The pieces landed on the board of project one (model.js), the newest first, each once; one dated after the board itself is not there yet.
const pieces = ({answered, landed}) => [...new Map(landed.filter(({at}) => answered !== null && at <= answered).map(piece => [names(piece)[0], piece])).values()];
// Those that was, else what his words count from, does not know, and since when; null when there are none, or the project is new to this Mac.
export function unseen(one, was = from.get(one.name)) {
  const all = was ? pieces(one).filter(piece => !names(piece).some(name => was.known.has(name))) : [];
  return all.length ? {all, since: Math.min(was.at, all.at(-1).at)} : null;
}
export const left = () => { [out, back] = [true, false]; };
export const returned = () => { if (out) for (const [name, was] of kept) from.set(name, was); [out, back] = [false, true]; };
// Whether words stand whole before his eyes: not below the list's end, nor under the chat or a sheet.
const sight = words => { const b = words.getBoundingClientRect(); return [[b.left + 2, b.top + 1], [b.right - 2, b.bottom - 1]].every(at => words.contains(document.elementFromPoint(...at))); };
// ceos: the projects as drawn. A row new to this Mac counts from here; while he is there each other is seen as it stands, unless it has words he cannot
// see. Kept at once: the app may end without a word.
function look(ceos, there) {
  const rows = new Map([...document.querySelectorAll?.("#main .pr") ?? []].map(row => [row.dataset.proj, row])); let more = false;
  for (const one of ceos) {
    const row = rows.get(one.name), was = kept.get(one.name), words = row?.querySelector(".new");
    if (!row || one.answered === null || was && (!there || was.at === one.answered && !unseen(one, was) || words && !sight(words))) continue;
    kept.set(one.name, {at: one.answered, known: new Set([...was?.known ?? [], ...pieces(one).flatMap(names)])}); more = true;
    if (!unseen(one)) from.set(one.name, kept.get(one.name));  // no words stand there: the next ones count from this board
  }
  try { if (more) localStorage.setItem(KEY, JSON.stringify([...kept].map(([name, {at, known}]) => [name, at, [...known]]))); } catch { /* kept until the app closes */ }
}
export const drew = ceos => { look(ceos, back); back = false; };  // after each reading of the board
// His hand on the window says that he is there: he saw what he pressed on, and what stands there once his press or his wheel has moved the page. A
// pointer that only moves says nothing, for the page also moves under a resting one. comes: what his return brings.
export function watch(ceos, comes) {
  for (const hand of ["pointerdown", "keydown", "wheel"]) window.addEventListener(hand, () => {
    if (out) comes();
    look(ceos(), true); clearTimeout(later); later = setTimeout(() => out || look(ceos(), true), 400);
  }, {capture: true, passive: true});
}
