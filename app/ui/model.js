// The CEO app's model. Pure: no DOM and no Tauri, so Node imports this module as the page does. model(feed, now) reads
// what feed.rs gives (the board folder's status files, as `ceo.py board --name` writes them) and hands calm.js each
// CEO's book, its reading's age, what moves in it and its waiting asks, each with its kind, its link and its act when the
// kernel wrote one.

export const QUIET = 15 * 60 * 1000;  // a pull older than this is lost; a tick older runs a long pass
// A tick older than this, with no pass holding the Mac awake, is a stop: a server pass may last 90 minutes (merge check 5,400 s).
export const STOPPED = 2 * 60 * 60 * 1000;
const MINUTE = 60 * 1000, HOUR = 60 * MINUTE, DAY = 24 * HOUR;
// A CEO stopped longer than this with no intent in its book rests: no field marks one closed, so a long stop with none is one.
export const RESTING = 24 * 60 * 60 * 1000;

const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
const list = value => (Array.isArray(value) ? value : []);
const maybe = value => (typeof value === "string" ? value : null);
// A field as text: a string as it is, a number or a boolean by its digits or word, anything else (an object or an array
// from a hand-edited file, whose own toString may throw) empty. A malformed field never aborts the whole model.
const text = value => (typeof value === "string" ? value : typeof value === "number" || typeof value === "boolean"
  ? String(value) : "");

// An ISO stamp as datetime.fromisoformat reads it, after ceo_score.utc turns Z into +00:00; seconds take any count of
// fractional digits, as Python 3.11 reads them and the board may write them.
const millis = digits => Number((digits || "").slice(0, 3).padEnd(3, "0"));  // truncated, never rounded up a second
const STAMP = /^(\d{4})-(\d{2})-(\d{2})(?:[^](\d{2})(?::(\d{2})(?::(\d{2})(?:\.(\d+))?)?)?(?:([+-])(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{6}))?)?)?)?$/;

// The time a stamp names, in milliseconds; one without a zone is UTC (ceo_score.utc); null when it names none.
export function utc(stamp) {
  const found = typeof stamp === "string" && STAMP.exec(stamp.replaceAll("Z", "+00:00"));
  if (!found) return null;
  const [y, mo, d, h, mi, s] = found.slice(1, 7).map(part => Number(part || 0));
  const at = new Date(0);
  at.setUTCFullYear(y, mo - 1, d);
  if (y < 1 || at.getUTCFullYear() !== y || at.getUTCMonth() !== mo - 1 || at.getUTCDate() !== d) return null;
  if (h > 23 || mi > 59 || s > 59) return null;
  let ms = at.getTime() + h * HOUR + mi * MINUTE + s * 1000 + millis(found[7]);
  if (found[8]) {
    const [oh, om, os] = [found[9], found[10], found[11]].map(part => Number(part || 0));
    if (om > 59 || os > 59 || oh * HOUR + om * MINUTE + os * 1000 >= DAY) return null;
    ms -= (found[8] === "-" ? -1 : 1) * (oh * HOUR + om * MINUTE + os * 1000 + millis(found[12]));
  }
  return ms;
}

// How long ago, as the page says it: "under 1 min ago", "3 min ago", "5 h ago", "15 days ago".
export function ago(at, now) {
  const minutes = Math.floor((now - at) / MINUTE);
  if (minutes < 1) return "under 1 min ago";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 48 * 60) return `${Math.floor(minutes / 60)} h ago`;
  return `${Math.floor(minutes / (24 * 60))} days ago`;
}

// How fresh a board's numbers are, for its row: [words, "fresh" | "warm"]; warm once an hour old, an unreadable stamp or a
// clock more than a minute ahead. Under 48 h the words differ from ago(): "1 day ago" from 24 h.
export function freshness(at, now) {
  if (at === null) return ["no time", "warm"];
  if (now - at < -MINUTE) return ["clock ahead", "warm"];
  const minutes = Math.floor((now - at) / MINUTE), days = Math.floor(minutes / (24 * 60));
  if (minutes < 60) return [ago(at, now), "fresh"];  // a stamp up to a minute ahead reads as now
  return [days ? `${days} day${days === 1 ? "" : "s"} ago` : `${Math.floor(minutes / 60)} h ago`, "warm"];
}

export const day = at => new Date(at).toLocaleDateString("en-GB", {day: "numeric", month: "short"});
export const clock = at => new Date(at).toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"});
export const upper = word => word.charAt(0).toUpperCase() + word.slice(1);
export const called = name => upper(name.replaceAll("-", " "));  // an agent as he reads it: "client-finder" is "Client finder"
export const esc = value => String(value).replace(/[&<>"']/g, ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]));

// A status file's text as the kernel writes it (`ceo.py board --name`): a status file, or why it is none.
function parsed(file) {
  const name = text(file.name);
  const named = {name: name.endsWith(".json") ? name.slice(0, -5) : name, file: name};
  if (typeof file.text !== "string") return {...named, why: text(file.error) || "it cannot be read"};
  let found;
  try {
    found = JSON.parse(file.text);
  } catch {
    return {...named, why: "it is not JSON"};
  }
  if (!(object(found) && typeof found.ceo === "string" && found.ceo && object(found.status) && object(found.wave)))
    return {...named, why: "it is not a status file"};
  return {...named, one: found};
}

// How old a reading stamped then is at now. Reached: the file's own time, stamped
// on the CEO's host when a pull got there (a kept file keeps its old one), is within QUIET of now either way.
function reading(stamped, now) {
  const reached = stamped !== null && Math.abs(now - stamped) <= QUIET;
  return {reached, answered: stamped, age: stamped === null ? null : Math.max(0, now - stamped)};
}

// Open work, read as tools/reach.py reads it before a project's Delete: an open intent's map (one the book has no key
// for too), an order of the wave neither merged, landed nor cut, an order on top of the maps or a bug fix not yet
// landed, an order waiting for the owner's word, or a live agent. Delete is offered only on a project with none.
const busy = one => list(one.maps).some(m => object(m) && m.open === true) || list(one.status.agents).length > 0
  || list(one.status.rows).some(row => object(row) && row.state === "waiting")
  || list(object(one.wave) ? one.wave.orders : []).some(o => object(o) && typeof o.stage === "string" && o.stage !== "")
  || [...list(one.on_top), ...(object(one.bugs) ? [...list(one.bugs.building), ...list(one.bugs.stuck)] : [])].some(object);

// What moves now: each order a live agent builds or reviews, the longest at it first, as its row says it, else by its name.
const live = one => list(one.status.agents).filter(a => object(a) && (a.role === "worker" || a.role === "reviewer")).map(a => ({role: a.role, at: utc(a.started),
  what: text(list(one.status.rows).find(row => object(row) && row.slug === a.slug)?.sentence) || text(a.slug)}));

// The pieces of its goals that ever landed, a closed goal's too, the newest first: when, and for which goal.
const landed = one => list(one.maps).filter(object).flatMap(goal => list(goal.stages).flatMap(stage => list(stage?.orders)).filter(object)
  .map(({number, title, merged_at}) => ({goal: text(goal.intent), number: text(number), title: text(title), at: utc(merged_at)})))
  .filter(({at}) => at !== null).sort((a, b) => b.at - a.at);

// A project's staff as `ceo.py staff --json` lists it and the board carries it: the members, each an object with a name, the
// watch first; [] when it has none, null when what is there is no list: nobody said (a board of an older kernel).
export function members(told) {
  if (!Array.isArray(told)) return null;
  const all = told.filter(one => object(one) && typeof one.name === "string" && one.name);
  return [...all.filter(one => one.name === "watch"), ...all.filter(one => one.name !== "watch")];
}

// One CEO from its status file alone, at now.
function ceo(one, file, now) {
  const tick = utc(one.last_tick), read = reading(utc(one.time), now), {reached} = read;
  // A long pass leaves last_tick old, but a Mac tick that holds the machine awake says so (ceo_tick.awake: true, never
  // merely truthy), and only a reached file is believed.
  const awake = one.status.awake === true && reached;
  const online = reached && ((tick !== null && Math.abs(now - tick) <= STOPPED) || awake);
  const asked = list(one.status.rows).filter(row => object(row) && row.state === "waiting").map(row => ({
    slug: text(row.slug), question: text(row.question), since: utc(row.since),
    pick: typeof row.pick === "string" ? row.pick : null, why_yours: typeof row.why_yours === "string" ? row.why_yours : null,
    held: text(row.held),
    kind: maybe(row.kind), shows: maybe(row.shows), act: maybe(row.act)}));
  const book = object(one.book) ? {...one.book, pins: list(one.book.pins).filter(pin => object(pin) && Number.isInteger(pin.id) && pin.id > 0
    && [pin.where, pin.words, pin.state].every(field => typeof field === "string"))
    .map(({id, where, words, at, state, order, minutes}) => ({id, where, words, at, state, order, minutes}))} : null;  // its pins' rows
  const resting = reached && !online && tick !== null && now - tick > RESTING && !(book && list(book.intents).length);
  return {name: one.ceo, file, host: text(one.host), tick, ...read, online, resting, bad: list(one.unreadable).length,
    book, busy: busy(one), desk: {asked}, live: live(one), landed: landed(one), staff: members(one.staff)};
}

// Everything the page shows, from feed (feed.rs's feed(), parsed) at now, in milliseconds.
export function model(feed, now) {
  const files = object(feed) ? list(feed.files).filter(object) : [];
  const ceos = [], unreadable = [], taken = new Set();
  for (const [at, file] of files.map(parsed).entries()) {
    const found = {...file, ...reading(file.one ? utc(file.one.time) : null, now)};
    const name = found.one && found.one.ceo;
    if (!found.one) unreadable.push(found);
    else if (name.trim().toLowerCase() === "all") unreadable.push({...found, why: "no CEO can be named all"});
    else if (taken.has(name)) unreadable.push({...found, why: `a second file of ${name}, and a CEO has one file`});
    else {
      taken.add(name);
      ceos.push(ceo(found.one, files[at].name, now));
    }
  }
  ceos.sort((a, b) => Number(b.online) - Number(a.online));  // offline sinks to the bottom, else by file name
  const times = files.map(file => file.modified).filter(Number.isFinite);
  const newest = times.length ? Math.max(...times) * 1000 : null;
  const awake = ceos.filter(one => !one.resting);
  return {dir: object(feed) ? text(feed.dir) : "", error: object(feed) ? text(feed.error) : "the feed is no JSON object",
    feed: {at: newest, stale: newest === null || now - newest > QUIET}, ceos, unreadable,
    fleet: {reached: awake.filter(one => one.reached).length, of: awake.length}};
}
