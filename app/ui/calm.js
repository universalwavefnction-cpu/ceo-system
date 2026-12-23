// The calm column, the screen the app opens on: what the owner picked on 2026-12-16 (design/2026-12-16-calm-column, the
// lean cut). On top three lanes, try, taste and blocker, each need one line ending in one button named for its effect;
// below one bar a project, its live intent's merged orders of planned, the one he opened in its place (place.js); one quiet
// stamp in the foot. Pure: it draws what model.js hands it and the owner's opened parts (ui, kept by view.js); view.js does
// every press, Rust opens the link.
import {ago, clock, day, esc, freshness, utc} from "./model.js";
import {more as dots} from "./remove.js";
import {listed} from "./pin.js";
import {end, inside} from "./place.js";
import {waiting} from "./staff.js";

const obj = value => value !== null && typeof value === "object" && !Array.isArray(value);
const str = value => typeof value === "string";
const whole = value => Number.isInteger(value) && value >= 0;
export const STATES = ["stuck", "building", "next in line", "built"];

// A book prints only whole; anything outside this shape is unreadable and is never drawn in part.
export function readable(b) {
  return obj(b)
    && Array.isArray(b.intents) && b.intents.every(i => obj(i) && str(i.intent) && str(i.title) && STATES.includes(i.state))
    && Array.isArray(b.needs) && b.needs.every(n => obj(n) && str(n.kind) && str(n.what))
    && (b.says === null || (obj(b.says) && str(b.says.text) && str(b.says.at)))
    && (b.fixes === undefined || b.fixes === null
      || (obj(b.fixes) && whole(b.fixes.built) && whole(b.fixes.building) && whole(b.fixes.stuck)));
}

export const KINDS = [["try", "Try"], ["taste", "Taste"], ["blocker", "Blocker"], ["press", "Press"]];
const WORD = Object.fromEntries(KINDS), RANK = ["blocker", "taste", "try", "press"];
const LABEL = {try: () => "Open and try", taste: () => "Pick", blocker: one => one.act || "Unblock", press: () => "Read it"};
const web = value => (str(value) && value.length <= 2000 && /^https?:\/\/[^\s\p{Cc}]+$/u.test(value) ? value : null);
const oneLine = value => (str(value) && value.trim() && !/[\n\r\v\f\u0085\u2028\u2029]/.test(value) ? value.trim() : null);

// Every open need of a readable book and every waiting ask, as one kind of item, with its project.
// Each part he can pin carries its id, which names only the part's own names, never its place: `need/<project>/<id>`.
const pid = id => (id ? ` data-pin="${esc(id)}"` : "");
// A try with no web link opens by a command or a path, kept whole: a need's `opens`, an ask's `shows` that is no web link.
// A plain line (no quote, `$` or operator, not opening on an option) naming a path, with a / or an extension, may be a
// path to open or a command with its arguments; only the disk tells: copied as a test that, when the whole line names a
// folder or a file that does not run, opens it, when it names a file that runs, runs it, each as one path even spaced
// (`build/Nine Hours - Preview.app`, `./build/Launch Nine Hours.command`), else runs the line as it is, so a tested
// `./launch.sh weekly` keeps its executable and argument.
const BARE = /^(?!-)(?=[^]*(\/|\.\w+$))[^\n\r\v\f\u0085\u2028\u2029"'`$;&|<>\\()*?[\]{}!#=]*$/;
const quoted = v => (v.startsWith("~/") ? `~/'${v.slice(2)}'` : `'${v}'`);
const runnable = v => (BARE.test(v = v.trim()) && v !== "~/"
  ? (q => `if [ -d ${q} ] || { [ -e ${q} ] && [ ! -x ${q} ]; }; then open ${q}; elif [ -f ${q} ]; then ${
    quoted(v.includes("/") ? v : `./${v}`)}; else ${v}; fi`)(quoted(v)) : v);
const local = (from, one) => [from === "need" ? one.opens : one.shows].filter(v => str(v) && v.trim() && v.length <= 4000 && !web(v)).map(runnable)[0] ?? null;
// What stands under a try, whole: what its CEO used before handing it over, then each of his words with its answer.
const under = (b, one) => {
  const own = one.kind === "try" && str(one.used) && one.used.trim() ? [{said: "Used by its CEO", answer: one.used}] : [];
  const ws = one.kind === "try" && str(one.intent) ? b.intents.find(i => i.intent === one.intent)?.wishes : null;
  return own.concat(Array.isArray(ws) ? ws.filter(w => obj(w) && str(w.said) && str(w.answer)) : []);
};
const item = (proj, from, kind, what, at, one, key, wishes = []) => ({proj, from, kind, what, at, key, shows: web(one.shows), act: oneLine(one.act),
  opens: kind === "try" && !web(one.shows) ? local(from, one) : null, pin: whole(key) || (str(key) && key) ? `${from}/${proj}/${key}` : null, wishes});
// A piece that he has answered, as its staff says it, waits no more.
const answered = (one, n) => n.kind === "press" && one.staff?.some(who => who.pieces?.some?.(p => p.key === n.id && !waiting(p)));
export const items = m => m.ceos.flatMap(one => [...(readable(one.book) ? one.book.needs : []).filter(n => !answered(one, n)).map(n => item(one.name, "need", n.kind,
  n.what, utc(n.at), n, n.id, under(one.book, n))), ...one.desk.asked.map(a => item(one.name, "ask", a.kind, a.question, a.since, a, a.slug))]);
const known = one => KINDS.some(([kind]) => kind === one.kind);
const oldest = list => list.filter(known).sort((a, b) => (a.at ?? Infinity) - (b.at ?? Infinity) || 0);

// A long label is cut short on screen so the line's words keep their room; its title still says it whole.
function pill(one) {
  const label = esc(LABEL[one.kind](one));
  return one.shows ? `<button type="button" class="pill ${one.kind}" data-url="${esc(one.shows)}" title="${label}">${label}</button>`
    // a try with no web address opens by its command or path: copied whole (its line may cut it short, and its title says
    // it whole too), or, when the book holds none, a plain label, never a dead button
    : one.kind === "try" && one.opens ? `<button type="button" class="pill try local" data-copy="${esc(one.opens)}" title="${
      esc(`Copy what opens it, to run in Terminal:\n${one.opens}`)}">Copy to open</button>`
    : one.kind === "try" ? `<span class="pill try local" title="Not a web page: open it as the line says">Open as it says</span>`
    : one.kind === "press" ? `<button type="button" class="pill press" data-ceo="${esc(one.proj)}" data-piece="${esc(one.key)}">${label}</button>`  // its sheet: press.js
    : `<button type="button" class="pill ${one.kind}" disabled title="${label}: it has no link">${label}</button>`;
}
// One line: its kind word (lk, already drawn; a further line of its lane is shown or hidden), the picture for taste,
// the project, the words (cut short on screen, said whole in their title: a try's command is read there), its one button.
const line = (one, lk, sub = "") => `<div class="ln${sub ? " sub" : ""}"${sub === "hidden" ? " hidden" : ""} data-k="${one.kind}"${pid(one.pin)}>${
  lk}<span class="lw">${one.kind === "taste" ? '<span class="pic"></span>' : ""}<span class="pj">${esc(one.proj)}</span><span class="lt" title="${
  esc(one.what)}">${esc(one.what)}</span></span>${pill(one)}</div>`;
const word = kind => `<span class="lk">${WORD[kind]}</span>`;

// While a project is open, the empty lanes and the asks of an old form share one thin line.
const wishBlock = one => (one.wishes.length ? `<div class="wl">${one.wishes.map(w => `<p class="wi"><b>${esc(w.said)}</b> — ${esc(w.answer)}</p>`).join("")}</div>` : "");
function lanes(all, ui, every, opened) {
  const none = ([kind]) => !all.some(one => one.kind === kind), empty = opened ? KINDS.slice(0, 3).filter(none) : [];  // an empty press lane is never drawn
  return `<section class="lanes">${KINDS.filter(one => !empty.includes(one) && (one[0] !== "press" || !none(one))).map(([kind, name]) => {
    const mine = all.filter(one => one.kind === kind), open = ui.lanes.has(kind);
    if (!mine.length) return `<div class="ln" data-k="${kind}">${word(kind)}</div>`;
    const folds = mine.length > 1 || mine.some(one => one.wishes.length);
    const lk = folds ? `<button type="button" class="lk" aria-expanded="${open}">${name}<i>▾</i></button>` : word(kind);
    return line(mine[0], lk) + (open ? wishBlock(mine[0]) : "") + mine.slice(1).map(one => line(one, word(kind), open ? "shown" : "hidden") + (open ? wishBlock(one) : "")).join("");
  }).join("")}${opened ? thin(empty, every) : oldForm(every)}</section>`;
}
// An ask of an old kind draws no line of its own; one line counts them, a project at a time, so none goes silently.
function oldForm(every) {
  const old = every.filter(one => !known(one)), by = new Map();
  for (const one of old) by.set(one.proj, (by.get(one.proj) || 0) + 1);
  return old.length ? `<p class="glass oldform">${old.length} ask${old.length === 1 ? "" : "s"} in the old form${[...by].map(([proj, n]) =>
    ` · ${esc(proj)} ${n}`).join("")}</p>` : "";
}

function thin(kinds, every) {
  const old = every.filter(one => !known(one)).length;
  return kinds.length || old ? `<p class="thin">${kinds.map(([kind, name]) => `<span class="lk" data-k="${kind}">${name}</span>`).join("")}${
    old ? `<span>${old} ask${old === 1 ? "" : "s"} in the old form</span>` : ""}</p>` : "";
}

// An intent is counted once its merged and planned are whole and planned is more than none.
const counted = i => whole(i.merged) && whole(i.planned) && i.planned > 0;
const more = (i, key) => (whole(i[key]) ? i[key] : 0);
// The proof lines a built intent waits for; each is said under its project's row, open or not.
const unproven = i => (Array.isArray(i.unproven) ? i.unproven : []).filter(p => obj(p) && str(p.line));
const proofs = b => (b ? b.intents : []).flatMap(i => unproven(i).map(p => `<p class="np"><b>${esc(i.title)}</b> built, not proven: ${esc(p.line)} · waits for the ${
  p.mover === "kernel" || p.mover === "owner" ? p.mover : "CEO"}${str(p.said) && p.said ? `<q>${esc(p.said)}</q>` : ""}</p>`)).join("");
// The live intent: counted, not all merged, merged into last, else one built and not proven; the book's own order breaks a tie.
const latest = (found, last) => found.reduce((best, i) => (best === null || last(i) > last(best) ? i : best), null);
const live = (b, last) => latest(b.intents.filter(i => counted(i) && i.merged < i.planned), last) || latest(b.intents.filter(i => counted(i) && unproven(i).length), last);
function note(i) {
  const grew = more(i, "grew"), at = utc(i.grew_at);
  return grew ? `+${grew}${at === null ? "" : ` · ${day(at)}`}` : more(i, "cut") ? `${i.cut} cut` : "";
}
const part = (n, of) => `${Math.min(100, (100 * n) / of)}%`;
// A counted intent draws its track; one with nothing planned, or whose kernel copy predates the count, says so instead.
const NONE = "no open goal", WHY = {none: "nothing planned", old: "not counted: its kernel copy is older than the count"};
const why = text => `<span class="nc" title="${text}">${text}</span>`;
const uncounted = i => (counted(i) ? "" : whole(i.merged) && whole(i.planned) ? WHY.none : WHY.old);
const bar = i => (counted(i) ? `<span class="lb"><i class="m" style="width:${part(i.merged, i.planned)}"></i></span>` : why(uncounted(i)));
const fraction = (i, unit = "orders") => (counted(i) ? `<b>${i.merged}</b>/${i.planned} ${unit}` : "");
// The row's whole percent, rounded down; its count and growth in words, for its hover title.
const percent = i => (counted(i) ? `${Math.floor((100 * Math.min(i.merged, i.planned)) / i.planned)}%` : "");
function counts(i) {
  if (!counted(i)) return i.title;
  const grew = more(i, "grew"), at = utc(i.grew_at), cut = more(i, "cut");
  return `${i.title}\n${i.merged} of ${i.planned} order${i.planned === 1 ? "" : "s"}${grew ? ` · ${grew} added to the plan${at === null ? ""
    : ` since ${day(at)}`}` : cut ? ` · ${cut} cut from the plan` : ""}`;
}
// What landed since the board he last saw (since.js): how many, and that board's hour, or its day once that is over.
const came = ({all, since}, now) => `<span class="new">${all.length} landed since ${(day(since) === day(now) ? clock : day)(since)}</span>`;
const age = (at, now) => { const [words, tone] = freshness(at, now); return `<span class="pu ${tone}"><i></i>${words}</span>`; };

// Each project as a row (a live intent, one not counted yet, or agents and no open goal), else folded with why.
export function projects(m) {
  const rows = [], olds = [];
  for (const one of m.ceos) {
    const b = readable(one.book) ? one.book : null, last = i => one.landed.find(piece => piece.goal === i.intent)?.at ?? -Infinity, shown = b && (live(b, last) || b.intents.find(i => !counted(i)));
    const idle = !b ? "no book" : one.busy ? "open, not in the book" : "nothing open";
    if (shown || (b && one.staff?.length)) rows.push({name: one.name, book: b, shown: shown || null, idle, at: one.answered, staff: one.staff, live: one.live, fresh: one.fresh});
    else olds.push([one.name, idle]);
  }
  return {rows, olds: [...olds, ...m.unreadable.map(one => [one.name, "unreadable"])]};
}
function dot(mine) {
  const kinds = new Set(mine.map(one => one.kind));
  return RANK.find(kind => kinds.has(kind)) || (mine.length ? "other" : "");
}

// ONE stamp for every row that shows a count: the oldest check, and the first verdict that is not honest.
export function stamp(rows, now) {
  const shown = rows.filter(row => row.shown && counted(row.shown)).map(row => ({name: row.name, at: utc(row.book.checked_at), verdict: row.book.verdict}));
  if (!shown.length) return "";
  if (shown.some(row => row.at === null || !str(row.verdict))) return "not checked yet";
  const odd = shown.find(row => row.verdict !== "honest");
  return `checked ${ago(Math.min(...shown.map(row => row.at)), now)} · ${odd ? `${odd.name}: ${odd.verdict}` : "honest"}`;
}

const goalPin = (row, i) => `intent/${row.name}/${i.intent.replace(/^intents\//, "").replace(/\.md$/, "")}`;
// Behind the open project's one button: its asks, every goal with its Delete, its fixes and its pins; with no open goal the
// project itself first, with its Delete once nothing is open there (remove.js).
function detail(row, mine, now) {
  const fixes = obj(row.book.fixes) ? row.book.fixes : {built: 0, stuck: 0}, all = fixes.built + fixes.stuck;
  const di = (i, word, unit, id) => `<div class="di"${pid(id)}><span class="t">${esc(i.title)}</span>${bar(i)}<span class="pf">${fraction(i, unit)}</span><span class="w">${
    esc(word)}</span>${str(i.intent) ? dots("intent", row.name, i.intent) : ""}</div>`;
  return `<div class="pdet">${mine.length ? `<div class="dasks">${KINDS.flatMap(([kind]) => mine.filter(one => one.kind === kind))
    .map(one => line(one, word(one.kind))).join("")}</div>` : ""}${row.shown ? "" : `<div class="di"${pid(`old/${row.name}`)}><span class="t">${esc(row.name)}</span>${
    why(row.idle)}<span class="pf"></span><span class="w"></span>${bye(row.name, row.idle)}</div>`}${row.book.intents.map(i => di(i, note(i)
    || (unproven(i).length ? "built, not proven" : counted(i) && i.merged === i.planned ? "all merged" : i.state), undefined, goalPin(row, i)))
    .join("")}${all ? di({title: "Bug fixes, apart", merged: fixes.built, planned: all}, fixes.stuck ? `${fixes.stuck} stuck` : "none stuck", "fixes",
    `fixes/${row.name}`) : ""}${listed(Array.isArray(row.book.pins) ? row.book.pins : [], now)}</div>`;
}

// A project's own Delete, offered only on one with nothing open.
const bye = (name, idle) => (idle === "nothing open" ? dots("project", name, name) : "");
// An old CEO has no detail: its pins are listed under its folded row.
const pinsOf = (m, name, now) => { const pins = m.ceos.find(one => one.name === name)?.book?.pins, said = listed(Array.isArray(pins) ? pins : [], now);
  return said && `<div class="pdet">${said}</div>`; };

// The column's HTML for model m at now; ui holds what the owner opened: {open: projects, more: the open one's rest, lanes:
// kinds, olds: bool}, and what place.js's inside() names.
export function calm(m, now, ui) {
  const every = items(m), all = oldest(every), {rows, olds} = projects(m), said = stamp(rows, now), opened = rows.some(row => ui.open.has(row.name));
  const list = rows.map(row => {
    const open = ui.open.has(row.name), i = row.shown, mine = every.filter(one => one.proj === row.name), k = dot(mine);
    return `<button type="button" class="pr${row.fresh ? " news" : ""}" data-proj="${esc(row.name)}"${pid(`row/${row.name}`)} aria-expanded="${open}" tabindex="0" title="${esc(i ? counts(i) : NONE)}"><span class="pd"${
      k ? ` data-k="${k}"` : ""}></span><span class="pn">${esc(row.name)}</span>${row.fresh ? came(row.fresh, now) : ""}${i ? bar(i) : why(NONE)}<span class="pc">${i ? percent(i) : ""}</span>${
      end(row, age(row.at, now), open, ui)}</button>${proofs(row.book)}${open ? inside({...row, why: i && uncounted(i), pin: i ? pid(goalPin(row, i)) : ""}, ui, now, mine) : ""}${
      open && ui.more ? detail(row, oldest(mine), now) : ""}`;
  }).join("");
  const foot = olds.length || said ? `<div class="pfoot">${olds.length ? `<button type="button" class="oldt" data-pin="old" aria-expanded="${ui.olds}">old CEOs · ${
    olds.length} <i>▾</i></button>` : "<span></span>"}${said ? `<span class="hs1" data-pin="stamp">${esc(said)}</span>` : ""}</div>${olds.length && ui.olds
    ? `<div class="olds">${olds.map(([name, why]) => `<div class="po"${pid(`old/${name}`)}><span></span><span class="pn">${esc(name)}</span><span class="pq">${why}</span>${bye(name, why)}</div>${
      pinsOf(m, name, now)}`).join("")}</div>` : ""}` : "";
  return `<div class="col${opened ? " opened" : ""}">${lanes(all, ui, every, opened)}${list || foot ? `<section class="glass plist">${list}${foot}</section>` : ""}</div>`;
}
