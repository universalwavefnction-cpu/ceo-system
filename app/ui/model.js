// The CEO app's rules, every one of them, by code alone. Pure: no DOM and no Tauri, so Node imports this module
// as the page does. model(feed, now) reads what feed.rs gives (the board folder's status files, as
// `ceo.py board --name` writes them, and the drawers drawers.rs adds) and returns all the desk, the plan sheet and the menu bar draw (the menu bar's plugin
// runs it by Node). Missing data is never shown green.

export const QUIET = 15 * 60 * 1000;  // a tick, or a pull, older than this is a stop
// The owner's lines: hours with nothing moved before a CEO is slow, decisions owed before it waits, and the minutes past
// which a reading ages. Pulls of one status file are 325 to 435 s apart (median 381, 300 pulls), so 10 is one pull missed.
export const RULES = {quietHours: 24, owedAtLeast: 1, freshMinutes: 10};
const MINUTE = 60 * 1000, HOUR = 60 * MINUTE, DAY = 24 * HOUR;
// A CEO stopped longer than this with no signed plan rests: no field marks one closed, so a long stop with no plan is one.
export const RESTING = 24 * 60 * 60 * 1000;
// A live agent's word, by its role (ceo_agents.logs_of); any other lock marks no order.
const DOING = {worker: "Building", reviewer: "Judging", door: "Merging"};
const AHEAD = ["worker", "reviewer", "door"];  // two live agents on one order: the furthest on shows
const HELD = ["Held", "Failed"];  // the Status words of an order a check holds
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const latest = (stamps, pick = Math.max) => (stamps.some(at => at !== null) ? pick(...stamps.filter(at => at !== null)) : null);

const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);
const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
const list = value => (Array.isArray(value) ? value : []);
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

// How old a reading is, as a card and the head say it: "45 s", "12 min", "5 h", "3 days".
export function howOld(ms) {
  if (ms < 90 * 1000) return `${Math.floor(ms / 1000)} s`;
  if (ms < HOUR) return `${Math.floor(ms / MINUTE)} min`;
  return ms < 48 * HOUR ? `${Math.floor(ms / HOUR)} h` : `${Math.floor(ms / DAY)} days`;
}

export const day = at => new Date(at).toLocaleDateString("en-GB", {day: "numeric", month: "short"});
export const clock = at => new Date(at).toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"});

// An order's Status word: the first that holds.
export function status(order, row, role) {
  const stage = typeof order.stage === "string" ? order.stage : "";
  if (order.merged === true) return "Merged";
  if (order.cut === true) return "Cut";
  if (row.state === "waiting") return "Needs you";
  if (order.picked === true) return "Picked";
  if (row.state === "needs attention" || order.stalled === true) return "Held";
  if (role) return DOING[role];
  const word = {building: "Building", "in review": "Judging", failed: "Failed", done: "Built", queued: "Queued"}[stage];
  return word || (stage ? stage[0].toUpperCase() + stage.slice(1) : "Unknown");
}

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

// What a CEO's live agents do, as the owner says it: "building order 220 · 14 min"; any other role is a job.
const VERB = {worker: "building", reviewer: "judging", door: "merging"};
function doing(agent, now) {
  const slug = text(agent.slug), started = utc(agent.started), verb = own(VERB, text(agent.role)) && VERB[text(agent.role)];
  return [`${verb || `a job${slug ? " on" : ""}`}${slug ? ` order ${(/^\d+/.exec(slug) || [slug])[0]}` : ""}`,
    ...(started === null ? [] : [`${Math.max(0, Math.floor((now - started) / MINUTE))} min`])].join(" · ");
}

// The words the kernel writes for an order on a map (board.maps rows) and for a stage; any other reads "unknown".
const ORDER_STATES = ["landed", "in review", "building", "queued", "held", "cut", "not filed"];
const STAGE_STATES = ["done", "running", "ahead"];
const known = (state, words) => (words.includes(state) ? state : "unknown");
// A stage's proof (board.maps): each line passed, failed or not yet run, and the stage's word, none when it draws no line.
const LINE_STATES = ["passed", "failed", "not yet run"], PROVEN = [...LINE_STATES, "none"];
const proofOf = line => {
  const row = object(line.row) ? line.row : {};
  return {line: text(line.line), state: known(line.state, LINE_STATES), item: text(row.item), proof: text(row.proof),
    at: text(row.at) || null};
};

// A signed intent's own words (board.maps `words`): split at blank lines and at each line opening with one of its keys,
// each part's lines joined by one space; a paragraph opening with no key has the key "".
const KEYED = /^(Problem|Reframing|Outcome|Why|Proof|Limits|Wake me|Ends|Cut): /;
function wordsOf(said) {
  const parts = [];
  let open = null;  // the part a wrapped line continues
  for (const line of text(said).split(/\r?\n/)) {
    const keyed = KEYED.exec(line);
    if (!line.trim()) open = null;
    else if (keyed || !open) parts.push(open = {key: keyed ? keyed[1] : "", text: line.slice(keyed ? keyed[0].length : 0).trim()});
    else open.text += ` ${line.trim()}`;
  }
  return parts;
}

const WAITS = /\b(await\w*|confirm\w*|your yes)\b/i;
// What changed since signing (board.maps `scope`): whole counts, else null.
const scopeOf = said => (object(said) && ["signed", "added", "cut"].every(key => Number.isInteger(said[key]) && said[key] >= 0)
  ? {signed: said.signed, added: said.added, cut: said.cut} : null);
// A CEO's map: the share of the orders its live intent needs that have landed, and every open intent's orders by stage.
// Null with no maps, open intent or stage; with no order left to land (a cut order is no need) its share is null. Landed
// is state "landed" alone. A finished intent is listed apart and counts in no number.
function mapOf(maps, now, pace) {
  const kept = list(maps).filter(object);
  const intents = kept.filter(intent => intent.open === true).map(intent => ({
    title: text(intent.title) || text(intent.intent), path: text(intent.intent), words: wordsOf(intent.words), scope: scopeOf(intent.scope),
    stages: list(intent.stages).filter(object).map(stage => ({title: text(stage.title),
      state: known(stage.state, STAGE_STATES), sized: stage.sized !== false, orders: list(stage.orders).filter(object).map(row => ({
        number: text(row.number), title: text(row.title) || text(row.number), state: known(row.state, ORDER_STATES),
        plan: text(row.plan), merged_at: utc(row.merged_at)})), proven: known(stage.proven, PROVEN),
      proof: list(stage.proof).filter(object).map(proofOf)}))}));
  const finished = kept.filter(one => one.open === false && one.closed === "finished")
    .map(one => ({path: text(one.intent), title: text(one.title) || text(one.intent)}));
  // Every stage of every open intent is numbered from 1, and one is current: the first running, else the first ahead,
  // else the last. The dial's line names that stage, and the room marks it. The open intent holding it is live.
  const stages = intents.flatMap(intent => intent.stages);
  stages.forEach((stage, at) => Object.assign(stage, {no: at + 1, current: false}));
  const current = stages.find(stage => stage.state === "running") || stages.find(stage => stage.state === "ahead")
    || stages[stages.length - 1];
  if (!current) return null;
  current.current = true;
  const live = intents.find(intent => intent.stages.includes(current));
  intents.forEach(intent => intent.live = intent === live);
  // Built apart from proven: each stage's orders landed of those it needs, as the number counts them.
  // A stage waits for the owner's yes: not done, its orders planned and none filed, and its title says it waits for him.
  stages.forEach(stage => {
    const needs = stage.orders.filter(row => row.state !== "cut");
    stage.built = {landed: needs.filter(row => row.state === "landed").length, all: needs.length};
    stage.waits = stage.state !== "done" && stage.orders.length > 0 && stage.orders.every(row => row.state === "not filed")
      && WAITS.test(stage.title);
  });
  const needed = all => all.flatMap(stage => stage.orders).filter(row => row.state !== "cut");
  const need = needed(live.stages), landed = need.filter(row => row.state === "landed").length;
  const passed = stages.filter(stage => stage.proven === "passed").length, estimate = estimateOf(need, current, pace, now);
  // Proven: the stages whose proof passed of all the plan's stages (one drawing no proof line is never passed), rounded down.
  return {percent: need.length ? Math.floor(100 * landed / need.length) : null, landed, all: need.length, live: live.path,
    unsized: live.stages.filter(stage => !stage.sized).length, intents, finished, estimate,
    proven: {passed, stages: stages.length, percent: Math.floor(100 * passed / stages.length)}};
}

// When the live intent should be done, always an estimate: p the orders this machine merged in the 7 days up to its
// status file's time (board.py's pace), n the orders left; from ⌈7·n ÷ p⌉ to ⌈7·n ÷ (0.65·p)⌉ days from now, its
// current stage's range alike. With no pace or under 2 merged there is none; the rows' merge times never make one.
function estimateOf(need, stage, pace, now) {
  const p = object(pace) && Number.isInteger(pace.merged_7d) && pace.merged_7d >= 0 && typeof pace.host === "string"
    ? pace.merged_7d : null, host = p === null ? "" : pace.host, perDay = p === null ? null : p / 7;
  const range = n => (n && p >= 2 ? {from: now + Math.ceil(7 * n / p) * DAY, to: now + Math.ceil(700 * n / (65 * p)) * DAY}
    : {from: null, to: null});
  const days = one => (day(one.from) === day(one.to) ? day(one.from) : `${day(one.from)} – ${day(one.to)}`);
  const left = need.filter(row => row.state !== "landed").length, todo = stage.built.all - stage.built.landed;
  const got = {left, ...range(left), host, perDay, stage: {title: stage.title, left: todo, ...range(todo)}};
  if (p === null || p < 2) return {...got, state: "none", says: "No estimate yet", why: p === null
    ? "the board does not say what this machine merged" : `fewer than 2 orders merged on ${host} in the last 7 days`};
  if (!left) return {...got, state: "landed", says: "All landed"};
  return {...got, state: "dated", says: `done ${days(got)}`, days: days(got), stage: {...got.stage, days: todo ? days(got.stage) : ""},
    how: `An estimate: ${plural(left, "order")} left in this intent ÷ ${perDay.toFixed(1)} merged a day on ${host} over the last 7 days.`};
}

const COMMIT = /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/;  // a commit's full name
// Whether mapOf counted every row the file's maps hold: a list it read as empty, a row it dropped or an order's state it
// does not know leaves the board no count to vouch for. A closed intent is never counted.
const whole = maps => Array.isArray(maps) && maps.every(intent => object(intent) && (intent.open === false
  || intent.open === true && Array.isArray(intent.stages) && intent.stages.every(stage => object(stage)
    && Array.isArray(stage.orders) && stage.orders.every(row => object(row) && ORDER_STATES.includes(row.state)))));

// Whether the plan's share is vouched for: the second counter (tools/recount.py, put on the file by the pull) agrees or
// disagrees with the board's count of the live intent, or `none` and why. Only a map that reads whole and a recount of the
// commit the file names, of whole counts and a live intent, at a time that reads, are compared; all four equal is `agree`.
const COUNTS = ["stages", "landed", "all"];
function checkOf(one, map) {
  const said = object(one.check) ? one.check : null, main = text(one.main), at = said && utc(said.at);
  const board = map ? {live: map.live, stages: map.intents.find(intent => intent.live).stages.length, landed: map.landed,
    all: map.all} : {live: "", stages: 0, landed: 0, all: 0};
  const counted = said && COUNTS.every(key => Number.isInteger(said[key]) && said[key] >= 0);
  const named = counted && typeof said.live === "string";
  const recount = named ? Object.fromEntries(Object.keys(board).map(key => [key, said[key]])) : null;
  const why = !said ? "the file holds no recount" : own(said, "why") ? text(said.why) || "the recount failed"
    : !counted ? "the recount's counts cannot be read" : !named ? "the recount names no live intent"
    : !COMMIT.test(main) ? "the file names no commit" : !whole(one.maps) ? "the file's own map cannot be read"
    : said.main !== main ? "the recount read another commit" : at === null ? "the recount names no time" : "";
  if (why) return {state: "none", why, at, board, recount};
  const same = Object.keys(board).every(key => board[key] === recount[key]);
  const says = n => `${n.landed} of ${n.all}, ${plural(n.stages, "stage")}${board.live === recount.live ? "" : ` of ${
    n.live || "no live intent"}`}`;
  return {state: same ? "agree" : "disagree", at, board, recount, why: same ? "" : `the board counts ${says(board)}; the recount ${
    says(recount)}`};
}

// Whether a last tick stamped then is within QUIET of now, either way.
const ticking = (tick, now) => tick !== null && Math.abs(now - tick) <= QUIET;

// How old a reading stamped then is at now, and whether that is past the owner's line. Reached: the file's own time, stamped
// on the CEO's host when a pull got there (a kept file keeps its old one), is within QUIET of now either way.
function reading(stamped, now, rules) {
  const reached = stamped !== null && Math.abs(now - stamped) <= QUIET;
  const age = stamped === null ? null : Math.max(0, now - stamped);
  return {reached, answered: stamped, age, fresh: !reached ? "lost" : age > rules.freshMinutes * MINUTE ? "ageing" : "fresh"};
}

// A number's look, how far it is to be trusted: the first of these that holds, the weakest fact first, else fresh.
const LOOKS = [["lost", one => !one.reached], ["disagree", one => one.check.state === "disagree"],
  ["stopped", one => one.standing.word === "Stopped"], ["spent", one => one.spent !== null],
  ["unchecked", one => one.check.state === "none"], ["ageing", one => one.fresh === "ageing"], ["fresh", () => true]];
const WEAKEST = LOOKS.map(([look]) => look), VOUCHED = ["fresh", "ageing"];
const lookOf = one => LOOKS.find(([, holds]) => holds(one))[0];

// One CEO from its status file alone, at now.
function ceo(one, file, now, rules) {
  const rows = new Map(list(one.status.rows).filter(object).map(row => [row.slug, row]));
  const tick = utc(one.last_tick), read = reading(utc(one.time), now, rules), {reached} = read;
  // A long pass leaves last_tick old, but a Mac tick that holds the machine awake says so (ceo_tick.awake: true, never
  // merely truthy), and only a reached file is believed.
  const awake = one.status.awake === true && reached;
  const online = reached && (ticking(tick, now) || awake);
  const agents = list(one.status.agents);
  const live = new Map();  // an online CEO's agents on an order's slug, the furthest on of each slug
  for (const agent of online ? agents.filter(object) : []) {
    const was = live.get(agent.slug);
    if (own(DOING, text(agent.role)) && typeof agent.slug === "string"
        && (!was || AHEAD.indexOf(agent.role) > AHEAD.indexOf(was.role))) live.set(agent.slug, agent);
  }
  const orders = list(one.wave.orders).filter(object).map(order => {
    const latest = typeof order.latest === "string" ? order.latest : null;
    const row = (latest !== null && rows.get(latest)) || {};
    const agent = latest !== null ? live.get(latest) : undefined;
    const said = status(order, row, agent && agent.role);
    const since = utc(row.since) ?? (agent ? utc(agent.started) : null);
    return {number: text(order.number), title: text(order.title) || text(order.number) || text(latest), latest,
      status: said, question: said === "Needs you" ? text(row.question) : "", since, merged_at: utc(order.merged_at)};
  });
  const map = mapOf(one.maps, now, one.pace), all = list(one.status.rows).filter(object);
  // The orders on top (board.py `on_top`): still to land and on no open intent's map, so they never move the share.
  const top = list(one.on_top).filter(object).map(row => ({number: text(row.number), title: text(row.title) || text(row.number),
    state: known(row.state, ORDER_STATES)}));
  const owed = all.filter(row => row.state === "waiting");
  const desk = {owed: owed.length, asked: owed.map(row => ({slug: text(row.slug), question: text(row.question),
      since: utc(row.since), pick: typeof row.pick === "string" ? row.pick : null,
      why_yours: typeof row.why_yours === "string" ? row.why_yours : null, held: text(row.held),
      also: list(row.also).filter(path => typeof path === "string")})), oldest: latest(owed.map(row => utc(row.since)), Math.min),
    moved: latest([...all.map(row => utc(row.since)), ...orders.map(order => order.merged_at),
      ...(online ? agents.filter(object).map(agent => utc(agent.started)) : [])]),
    held: orders.filter(order => HELD.includes(order.status)).length};
  const resting = reached && !online && tick !== null && now - tick > RESTING && map === null;
  const made = {name: one.ceo, file, host: text(one.host), tick, ...read, online, resting, working: online && agents.length > 0,
    doing: online ? agents.filter(object).map(agent => doing(agent, now)) : [], orders, top, desk,
    check: checkOf(one, map), bad: list(one.unreadable).length, map, spent: object(one.spent) ? {back: text(one.spent.back)} : null,
    jobs: jobsOf(one, now)};
  const stood = {...made, standing: standing(made, rules, now)};
  return {...stood, look: lookOf(stood)};
}

// A CEO's standing, the first that holds: its colour, its word and why. Every place that shows a standing reads this.
export function standing(one, rules, now) {
  const {owed, held, moved} = one.desk;
  if (!one.reached) return {colour: "grey", word: "No answer",
    why: one.answered === null ? "it has never answered" : `last answered ${day(one.answered)}, ${clock(one.answered)}`};
  if (!one.online) return {colour: "red", word: "Stopped", why: one.tick === null ? "it has never run" : `no pass since ${day(one.tick)}`};
  // Online with no such tick is online by `awake` alone: a pass holds the tick and may be frozen, so nothing below holds.
  if (!ticking(one.tick, now)) return {colour: "yellow", word: "Pass running",
    why: one.tick === null ? "no pass has finished yet" : `since ${day(one.tick)}, ${clock(one.tick)}`};
  if (one.spent) return {colour: "yellow", word: "Login spent", why: one.spent.back ? `back ${one.spent.back}` : "nothing new starts on it"};
  if (held) return {colour: "red", word: "A check failed", why: `${plural(held, "order")} held`};
  if (owed >= rules.owedAtLeast) return {colour: "yellow", word: "Waiting on you", why: plural(owed, "decision")};
  if (moved === null) return {colour: "yellow", word: "Slow", why: "nothing has moved yet"};
  const quiet = Math.floor((now - moved) / HOUR);
  if (now - moved >= rules.quietHours * HOUR) return {colour: "yellow", word: "Slow", why: `nothing moved for ${quiet}h`};
  return {colour: "green", word: "Moving",
    why: owed ? `${plural(owed, "decision")}, under your line of ${rules.owedAtLeast}` : "nothing needs you"};
}

// A drawer: a folder other programs leave in the CEO home's modules (drawers.rs reads it), its contract version 1. Its
// times carry an offset, to the second; a row's state is one of four words, any other shows grey, never green.
const ROW = ["ok", "late", "bad", "grey"];
const ZONED = /T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$/;
const zoned = stamp => (typeof stamp === "string" && ZONED.test(stamp) ? utc(stamp) : null);
const words = value => typeof value === "string";
// What heads a drawer: its title when that shows a visible character (a letter, number, punctuation mark or symbol that is
// no default-ignorable and neither U+2800 nor U+1D159, both drawn as nothing), else its folder's name, else "Unnamed drawer".
const SHOWN = /[\p{L}\p{N}\p{P}\p{S}]/u, HIDDEN = /[\p{Default_Ignorable_Code_Point}\u2800\u{1D159}]/u;
const seen = value => words(value) && [...value].some(ch => SHOWN.test(ch) && !HIDDEN.test(ch));
export const heading = one => [one.title, one.name].find(seen) ?? "Unnamed drawer";

// One of a drawer's files as its JSON object, or why it is none, named by the file.
function part(file, name) {
  if (!object(file)) return {why: `${name} is missing`};
  if (typeof file.text !== "string") return {why: `${name} ${text(file.error) || "cannot be read"}`};
  let value;
  try { value = JSON.parse(file.text); } catch { return {why: `${name} is no JSON`}; }
  return object(value) ? {value} : {why: `${name} is no JSON object`};
}

// Why a drawer's two objects break the contract, the first fault found, or "" for none.
function fault(manifest, data) {
  if (manifest.version !== 1) return "manifest.json's version is not 1";
  if (!words(manifest.title)) return "manifest.json's title is no text";
  for (const key of ["made_at", "true_until"]) if (zoned(data[key]) === null) return `data.json's ${key} is no time with an offset`;
  if (!words(data.summary)) return "data.json's summary is no text";
  if (!Array.isArray(data.rows)) return "data.json's rows are no list";
  const bad = data.rows.findIndex(row => !object(row) || !words(row.label) || !words(row.value));
  return bad < 0 ? "" : `data.json's row ${bad + 1} has no text label and value`;
}

// The drawers feed.drawers lists, in its order: fresh, grey once true_until has passed, or unreadable and why.
function drawers(feed, now) {
  const shelf = object(feed) && object(feed.drawers) ? feed.drawers : {dir: "", drawers: []};
  const broken = (name, title, why) => ({name, title, state: "unreadable", why, summary: "", made_at: null, true_until: null,
    rows: []});
  if (text(shelf.error)) return [broken(text(shelf.dir), text(shelf.dir), text(shelf.error))];
  return list(shelf.drawers).filter(object).map(entry => {
    const name = text(entry.name), manifest = part(entry.manifest, "manifest.json"), data = part(entry.data, "data.json");
    const title = manifest.value && words(manifest.value.title) ? manifest.value.title : name;
    const why = manifest.why || data.why || fault(manifest.value, data.value);
    if (why) return broken(name, title, why);
    const {summary, rows} = data.value, made = zoned(data.value.made_at), until = zoned(data.value.true_until);
    return {name, title, state: until < now ? "grey" : "fresh", why: "", summary, made_at: made, true_until: until,
      rows: rows.map(row => ({label: row.label, value: row.value, state: ROW.includes(row.state) ? row.state : "grey"}))};
  });
}

// A recurring job's state (jobs.py row_of), the first that holds, worked out again at the later of now and its file's own
// time, so an old reading escalates and never shows fresher than it was: not reported (as written, or a state, due or grace
// the desk cannot read; grace is whole minutes, 0 or more, as jobs.py checks, or Infinity, which JSON.parse makes of
// whole minutes past 1.8e308), missed (past due plus grace minutes), failed (a nonzero exit), late (past due), else on time.
const JOB_STATES = ["on time", "late", "missed", "failed", "not reported"];
function jobOf(row, at) {
  const due = utc(row.due), grace = row.grace, said = row.state;
  const why = !JOB_STATES.includes(said) ? `its state ${JSON.stringify(text(said))} is none the desk knows`
    : said === "not reported" ? text(row.why) || "it has not reported"
    : due === null ? "its due time cannot be read" : !((Number.isInteger(grace) || grace === Infinity) && grace >= 0) ? "its grace is not whole minutes" : "";
  const state = why ? "not reported" : at - due > grace * MINUTE ? "missed"
    : Number.isInteger(row.exit) && row.exit !== 0 ? "failed" : at > due ? "late" : "on time";
  return {job: row.job, owner: text(row.owner), host: text(row.host), schedule: text(row.schedule), state, due,
    start: utc(row.start), end: utc(row.end), exit: Number.isInteger(row.exit) ? row.exit : null, proof: text(row.proof), why};
}
// A status file's jobs (board.py's `jobs`, order 474): its rows and the one line that says why they cannot be read, if any.
// A file from a kernel before 474 has no jobs key, which is no error.
function jobsOf(one, now) {
  if (!own(one, "jobs")) return {rows: [], error: null};
  const said = one.jobs, at = Math.max(now, utc(one.time) ?? now);
  if (!object(said) || !Array.isArray(said.rows)) return {rows: [], error: "the status file's jobs cannot be read"};
  const kept = said.rows.filter(row => object(row) && typeof row.job === "string" && row.job);
  const error = text(said.error) || (kept.length < said.rows.length ? "a job row cannot be read" : null);
  return {rows: kept.map(row => jobOf(row, at)), error};
}
// A CEO's own jobs: a machine's show only under its host.
export const ownJobs = one => one.jobs.rows.filter(row => row.owner !== "machine");
// The Jobs tab: each CEO's own jobs, in the desk's order, then each host's machine jobs, once each, the copy from the
// newest reading.
function jobGroups(ceos) {
  const ceoGroups = ceos.map(one => ({name: one.name, host: one.host, rows: ownJobs(one), error: one.jobs.error,
    fresh: one.fresh, answered: one.answered, age: one.age})).filter(group => group.rows.length || group.error);
  const kept = new Map();  // `host\0job` to the newest reading's row and when it was read
  for (const one of ceos) for (const row of one.jobs.rows.filter(row => row.owner === "machine")) {
    const key = `${row.host}\0${row.job}`, was = kept.get(key), read = one.answered ?? -Infinity;
    if (!was || read > was.read) kept.set(key, {row, read});
  }
  const hosts = [...new Set([...kept.values()].map(({row}) => row.host))].sort();
  return {ceos: ceoGroups, machines: hosts.map(host => ({host,
    rows: [...kept.values()].filter(({row}) => row.host === host).map(({row}) => row)}))};
}

// Everything the page shows, from feed (drawers.rs's desk(), parsed) at now, in milliseconds.
export function model(feed, now, rules = RULES) {
  const files = object(feed) ? list(feed.files).filter(object) : [];
  const ceos = [], unreadable = [], taken = new Set();
  for (const [at, file] of files.map(parsed).entries()) {
    const found = {...file, ...reading(file.one ? utc(file.one.time) : null, now, rules)};
    const name = found.one && found.one.ceo;
    if (!found.one) unreadable.push(found);
    else if (name.trim().toLowerCase() === "all") unreadable.push({...found, why: "no CEO can be named all"});
    else if (taken.has(name)) unreadable.push({...found, why: `a second file of ${name}, and a CEO has one file`});
    else {
      taken.add(name);
      ceos.push(ceo(found.one, files[at].name, now, rules));
    }
  }
  ceos.sort((a, b) => Number(b.online) - Number(a.online));  // offline sinks to the bottom, else by file name
  const times = files.map(file => file.modified).filter(Number.isFinite);
  const newest = times.length ? Math.max(...times) * 1000 : null;
  // The desk's head: of the CEOs not resting, the reached ones' plans pooled (landed over needed, never an average of
  // shares), its stages proven pooled alike, the agents at work and the questions owed, and how many of them were reached.
  const awake = ceos.filter(one => !one.resting), plans = awake.filter(one => one.reached && one.map !== null);
  const pool = key => plans.reduce((total, one) => total + key(one.map), 0), all = pool(map => map.all);
  // The pooled number is only as good as the weakest reading in it: its look, the plans it counts without vouching for,
  // weakest first, and those it leaves out.
  const looks = plans.map(one => WEAKEST.indexOf(one.look)), look = looks.length ? WEAKEST[Math.min(...looks)] : null;
  const unvouched = plans.filter(one => !VOUCHED.includes(one.look)).map(one => ({name: one.name, look: one.look}))
    .sort((a, b) => WEAKEST.indexOf(a.look) - WEAKEST.indexOf(b.look));
  const left = awake.filter(one => !one.reached && one.map !== null).map(one => one.name);
  const passed = pool(map => map.proven.passed), stages = pool(map => map.proven.stages);
  return {dir: object(feed) ? text(feed.dir) : "", error: object(feed) ? text(feed.error) : "the feed is no JSON object",
    feed: {at: newest, stale: newest === null || now - newest > QUIET}, ceos, unreadable, drawers: drawers(feed, now),
    jobs: jobGroups(ceos),
    fleet: {plans: plans.length, landed: pool(map => map.landed), all,
      percent: all ? Math.floor(100 * pool(map => map.landed) / all) : null,
      proven: {passed, stages, percent: stages ? Math.floor(100 * passed / stages) : null}, look, left, unvouched,
      work: awake.reduce((total, one) => total + one.doing.length, 0), asks: awake.reduce((total, one) => total + one.desk.owed, 0),
      top: awake.reduce((total, one) => total + one.top.length, 0),
      oldest: latest(awake.filter(one => one.reached).map(one => one.age)),
      reached: awake.filter(one => one.reached).length, of: awake.length}};
}

// One thumb as its line in thumbs.jsonl (thumbs.rs adds it): when, which CEO, up or down, the note (down only) and one,
// that CEO's row as the room drew it. JSON escapes a line break in the note, so the line stays one line.
export function thumbLine(one, thumb, note, now) {
  return JSON.stringify({time: new Date(now).toISOString().slice(0, 19) + "+00:00", ceo: one.name, thumb,
    note: thumb === "down" ? String(note ?? "") : "", card: one});
}
