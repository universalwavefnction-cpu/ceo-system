// The plan sheet a tile opens, as the owner picked it on 2026-12-06 (design/honest-map): first where the build stands,
// what is left in this stage, when it finishes and what is owed by him; then each open intent folds open to what is
// building now, next in line and planned; on top of the plan, the recurring jobs and what is finished stay folded. It
// draws what model.js returns and decides nothing; plan.css holds its look. Its buttons carry what the next order needs.
import {day} from "./model.js";
import {esc} from "./wall.js";
import {pageJobs} from "./jobs.js";

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const WORD = {landed: "Landed", building: "Building", "in review": "In review", queued: "Queued", held: "Held",
  "not filed": "Not filed", cut: "Cut"};
// Text between tags needs no quote escaped: a card's words read as written (attributes keep esc).
const txt = value => esc(value).replace(/&#39;/g, "'").replace(/&quot;/g, '"');
const slug = word => String(word).replace(/ /g, "-");
const NOW = ["building", "in review"], LATER = ["not filed", "landed"];  // the rest, an unknown state too, is next in line

const order = (one, mark = "data-map-order") => `<li class="${slug(one.state)}" ${mark}="${esc(one.number)}" data-state="${esc(one.state)}"><span
  class="mark ${slug(one.state)}"></span><span class="no">${esc(one.number || "—")}</span><span class="tt" title="${esc(one.title)}">${
  esc(one.title)}</span><span class="w">${WORD[one.state] || "Unknown"}</span></li>`;
const bar = (landed, all, more = "") => `<div class="pl-bar${more}"><i style="width: ${all ? 100 * landed / all : 0}%"></i></div>`;
const ol = rows => `<ul class="pl-ol">${rows.map(row => order(row)).join("")}</ul>`;
const button = (kind, words, more = "", look = "") => `<button type="button" class="p2-btn${look}" data-talk="${kind}"${more}>${words}</button>`;

// A fold: open as the owner last left it, else as drawn by default; data-drawn says which, so the view tells his toggles apart.
// key is the fold's own key or a list, most particular first: a fold inside an intent reads its intent's key, then its data-fold.
const fold = (folds, key, open, attrs, summary, body) => {
  const set = folds ? [key].flat().find(one => folds.has(one)) : undefined, is = set === undefined ? open : folds.get(set);
  return `<details ${attrs} data-drawn="${is ? "open" : "shut"}"${is ? " open" : ""}><summary>${summary}</summary>${body}</details>`;
};
const cell = (key, title, value, sub, look = "", attrs = "") => `<div class="p2-cell${look}" data-cell="${key}"${attrs}><span class="k">${title}</span><b>${
  value}</b><span class="s">${sub}</span></div>`;

// When the current stage finishes: its range from this machine's week, "done" with nothing left, or why there is no date.
function finishes(est) {
  const {stage} = est, pace = est.perDay === null ? "" : `${est.perDay.toFixed(1)} a day on ${esc(est.host)}, last 7 days`;
  if (!stage.left) return ["done", pace];
  if (est.state !== "dated" || stage.from === null) return ["No date yet", [esc(est.why), pace].filter(Boolean).join(" · ")];
  return [day(stage.from) === day(stage.to) ? day(stage.from) : `${day(stage.from)} – ${day(stage.to)}`, pace];
}

// The decisions owed: a card per question with the CEO's pick and why it is the owner's, and a card per stage that waits for his yes.
function ask(one) {
  const on = ` data-order="${esc(one.slug)}"`, also = one.also.map(path => path.replace(/^.*\//, "").replace(/\.md$/, ""));
  return `<div class="p2-ask" data-ask="${esc(one.slug)}"><div class="hd"><b>${esc(one.slug)}</b></div><p class="q">${
    txt(one.question || "no question written")}</p>${one.pick === null
    ? `<p class="p2-why">Asked in the old form: no pick and no reason the signed intent does not settle it.</p>`
    : `<p class="p2-pick"><span class="k">The CEO's pick</span> ${txt(one.pick)}</p><p class="p2-why"><span class="k">Why it is yours</span> ${
      txt(one.why_yours ?? "")}</p>`}${also.length ? `<p class="p2-also"><span class="k">Also asking</span> ${also.map(esc).join(", ")}</p>` : ""}
    <div class="acts">${button("talk", "Talk to the CEO about this", on, " ink")}${one.pick === null ? ""
      : button("take", "Take the CEO's pick", `${on} data-pick="${esc(one.pick)}"`)}${button("mine", "Is this really mine to decide?", on, " ghost")}</div></div>`;
}
const waits = stage => `<div class="p2-ask new" data-waits="${esc(stage.title)}"><div class="hd"><b>Waits for your yes</b><span class="real">${
  plural(stage.orders.length, "order")} planned, none started</span></div><p class="q">${txt(stage.title)}</p><ul class="pl-ol">${stage.orders.map(row => order(row, "data-waits-order")).join("")}</ul>
  <div class="acts">${button("agree", "I agree, build it", ` data-stage="${esc(stage.title)}"`, " ink")}${
  button("first", "Talk to the CEO first", ` data-stage="${esc(stage.title)}"`)}</div></div>`;

// One open intent, folded: its signed words, then its orders by where they stand, each non-cut row exactly once.
function intent(it, folds) {
  const rows = it.stages.flatMap(stage => stage.orders).filter(row => row.state !== "cut"), un = it.stages.filter(stage => stage.sized === false);
  const landed = rows.filter(row => row.state === "landed"), key = `intent:${it.path}`, inner = name => [`${name}@${key}`, name];
  const list = (kind, title, got, none) => `<section data-rows="${kind}"><h4>${title}<span class="n">${got.length}</span></h4>${
    got.length ? ol(got) : `<p class="p2-none">${none}</p>`}</section>`;
  const now = list("now", "Building now", rows.filter(row => NOW.includes(row.state)), "Nothing is building right now.");
  const next = list("next", "Next in line", rows.filter(row => !NOW.includes(row.state) && !LATER.includes(row.state)), "The line is empty.");
  const planned = list("planned", "Planned, not started", rows.filter(row => row.state === "not filed"), "Nothing more is planned.");
  const words = fold(folds, inner("words"), false, 'class="p2-words" data-fold="words"', "The signed intent, in your words",
    `<dl class="pl-intent-dl">${it.words.map(one => `<dt>${esc(one.key)}</dt><dd>${esc(one.text)}</dd>`).join("")}</dl>`);
  const sized = un.length ? `<section data-rows="unsized"><h4>Not sized yet<span class="n">${un.length}</span></h4><ul class="pl-ol p2-plain">${
    un.map(stage => `<li><span class="mark cut"></span><span class="tt">${esc(stage.title)}</span><span class="w">not sized: no plan yet, so no date</span></li>`)
      .join("")}</ul></section>` : "";
  const scope = it.scope ? `<p class="p2-scope" data-scope>since signing: <b>+${it.scope.added}</b> added, <b>−${it.scope.cut}</b> cut</p>` : "";
  return fold(folds, key, it.live, `class="p2-intent" data-fold="${esc(key)}"`, `<span class="tt">${esc(it.title)}</span><span class="w">${
    landed.length} of ${rows.length} landed${un.length ? ` · ${plural(un.length, "stage")} not sized` : ""}</span>${bar(landed.length, rows.length)}`,
  `<div class="in">${words}${now}${next}${planned}${sized}${fold(folds, inner("landed"), false, 'class="p2-landed" data-fold="landed" data-rows="landed"',
    `${plural(landed.length, "order")} landed`, ol(landed))}${scope}<div class="acts">${
    button("intent", "Talk to the CEO about this intent", ` data-intent="${esc(it.title)}"`, " ghost")}</div></div>`);
}

// What the map says first: the live intent, the four cells, the stage's bar and the decisions owed; then the intents.
function mapped(one, map, folds) {
  const live = map.intents.find(it => it.live), stage = map.intents.flatMap(it => it.stages).find(it => it.current);
  const {landed, all} = stage.built, owed = one.desk.asked, held = map.intents.flatMap(it => it.stages).filter(it => it.waits);
  const [when, pace] = finishes(map.estimate), from = owed.length + held.length;
  const short = esc(stage.title.split(/[:(,]/)[0].trim().slice(0, 26));
  return `<p class="p2-live" data-live>Building now<b>${esc(live.title)}</b></p><div class="p2-grid">${
    cell("stand", "Where we stand", map.percent === null ? "–" : `${map.percent}<small>%</small>`, `${map.landed} of ${map.all} orders landed${
      map.unsized ? ` · ${plural(map.unsized, "stage")} not sized` : ""}`, " lead", ` data-landed="${map.landed}" data-needed="${map.all}"`)}${
    cell("left", "Left in this stage", all - landed, `${landed} of ${all} landed · ${short}`)}${
    cell("finishes", "Stage finishes", when, pace, "", ` data-estimate="${esc(map.estimate.state)}"`)}${
    cell("you", "From you", from || "Nothing", from ? `${plural(from, "decision")} owed` : "work goes on without you", from ? " you" : "")}</div>
    <div data-stage-bar>${bar(landed, all, " p2-bar")}</div>${from ? `<section class="p2-sec" data-decisions><h3>Decisions owed to you<span class="n">${
    from}</span></h3>${owed.map(ask).join("")}${held.map(waits).join("")}</section>` : ""}
    <section class="p2-sec"><h3>Open intents and their orders<span class="n">${map.intents.length}</span></h3>${
    map.intents.map(it => intent(it, folds)).join("")}</section>`;
}

// One CEO's sheet over the desk: blocks are the view's own (its notes and thumbs), drawn under the head. folds holds the
// folds the owner opened or closed, by their key; fresh slides the sheet in, once, when it opens; a redraw draws it in place.
export function plan(one, blocks, fresh, folds = null) {
  const {map, standing: s} = one, jobs = pageJobs(one);
  const top = one.top.length ? fold(folds, "on-top", false, 'class="p2-fold" data-fold="on-top"', `On top of the plan · ${
    plural(one.top.length, "order")}`, `<p class="p2-none">${plural(one.top.length, "order")} still to land that the plan does not name. None of them count in the percentage.</p>
    <ul class="pl-ol">${one.top.map(row => order(row, "data-top-order")).join("")}</ul>`) : "";
  const done = map ? fold(folds, "finished", false, 'class="p2-fold" data-fold="finished"', `Finished and put away · ${
    plural(map.finished.length, "intent")} closed by themselves`, `<ul class="pl-ol p2-plain">${map.finished.map(it => `<li><span
    class="mark landed"></span><span class="tt">${esc(it.title)}</span><span class="w">closed</span></li>`).join("")}</ul>`) : "";
  const body = map === null ? `<p class="pl-none" data-no-map><b>No signed plan.</b> So no number. Sign one in your next session and it
    appears here whole.</p>` : mapped(one, map, folds);
  return `<div class="pl-scrim${fresh ? " in" : ""}" data-close></div><aside class="pl p2${fresh ? " in" : ""}" data-view="${esc(one.name)}"
    aria-label="Entire plan"><div class="pl-top"><h2>${esc(one.name)}</h2>${button("ceo", "Talk to the CEO", "", " ink")}<button class="pl-x"
    data-close aria-label="Close">✕</button></div><p class="pl-sub" data-standing="${esc(s.colour)}"><i class="sd"></i><b>${esc(s.word)}</b> · ${
    esc(s.why)} · on <b>${esc(one.host)}</b></p>${blocks}${body}${top}${jobs ? fold(folds, "jobs", false, 'class="p2-fold" data-fold="jobs"',
    "Recurring jobs", jobs) : ""}${done}</aside>`;
}
