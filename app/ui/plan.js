// The plan sheet the owner picked on 2026-11-15 (the ring demo's plan.js): a tap on a CEO's tile opens its whole plan,
// nothing folded: the signed intent in its own words, the number, every stage with what is built and what is proven,
// every order by name and where it stands, then what runs outside the plan and its own recurring jobs. It draws what model.js returns and decides
// nothing; plan.css holds its look.
import {esc} from "./wall.js";
import {pageJobs} from "./jobs.js";

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const WORD = {landed: "Landed", building: "Building", "in review": "In review", queued: "Queued", held: "Held",
  "not filed": "Not filed", cut: "Cut"};
const BADGE = {passed: "Proven", failed: "Failed", "not yet run": "Not yet run", none: "No proof drawn"};
const LINE_MARK = {passed: "landed", failed: "held"};
const RULE = "Landed out of every order the signed plan needs, unfiled ones included; cut orders count on neither side. "
  + "The total moves only when the plan changes in a commit.";
const slug = word => String(word).replace(/ /g, "-");

const intentOf = intent => `<section class="pl-intent" data-intent="${esc(intent.path)}"><h3>${esc(intent.title)}</h3><dl>${
  intent.words.map(one => `<dt>${esc(one.key)}</dt><dd>${esc(one.text)}</dd>`).join("")}</dl></section>`;

// The finish and its slip, always as an estimate, and how it is made; or why there is none.
const eta = one => `<p class="pl-eta" data-estimate>${one.state === "dated" ? `Estimated finish <b>${esc(one.finish)}</b>, could slip to ${
  esc(one.slips)}.` : one.state === "none" ? `No estimate yet: ${esc(one.why)}.` : "All landed."}</p>${
  one.how ? `<p class="pl-how">${esc(one.how)}</p>` : ""}`;

const number = map => `<div class="pl-num" data-landed="${map.landed}" data-needed="${map.all}"><div class="big">${
  map.percent === null ? "–" : `${map.percent}<small>%</small>`}</div><span>${map.landed} of ${map.all} orders landed</span></div>
  <p class="pl-rule">${RULE}</p>${eta(map.estimate)}`;

const order = (one, mark = "data-map-order") => `<li class="${slug(one.state)}" ${mark}="${esc(one.number)}" data-state="${esc(one.state)}"><span
  class="mark ${slug(one.state)}"></span><span class="no">${esc(one.number || "—")}</span><span class="tt" title="${esc(one.title)}">${
  esc(one.title)}</span><span class="w">${WORD[one.state] || "Unknown"}</span></li>`;

const proofLine = one => `<li data-proof-line="${esc(one.line)}" data-state="${esc(one.state)}" title="${esc(one.proof || one.line)}"><span
  class="mark ${LINE_MARK[one.state] || "queued"}"></span>${esc(one.line)}${one.item ? ` · ${esc(one.item)}` : ""}</li>`;

function stage(one) {
  const {landed, all} = one.built;
  return `<section class="pl-stage" data-stage="${esc(one.title)}" data-state="${esc(one.state)}"${one.current ? " data-current" : ""}>
    <h3><span class="k">${one.no}</span>${esc(one.title)}${
  one.due ? `<span class="due" data-due>${esc(one.due)}</span>` : ""}<span class="n" data-built="${landed}" data-needed="${all}">${landed} of ${all}</span></h3>
    <div class="proof" data-proven="${esc(one.proven)}"><span class="ps ps-${slug(one.proven)}">${BADGE[one.proven] || "Proof unknown"}</span>${
  one.proof.length ? `<ul>${one.proof.map(proofLine).join("")}</ul>` : ""}</div>
    <div class="pl-bar"><i style="width: ${all ? 100 * landed / all : 0}%"></i></div>
    <ul class="pl-ol">${one.orders.map(row => order(row)).join("")}</ul></section>`;
}

// The orders on top: still to land and on no open intent's map, so they count in no number.
const onTop = one => (one.top.length ? `<section class="pl-stage" data-on-top><h3>On top of the plan</h3><p class="pl-rule">${
  plural(one.top.length, "order")} still to land that the plan does not name. None of them count in the percentage.</p>
  <ul class="pl-ol">${one.top.map(row => order(row, "data-top-order")).join("")}</ul></section>` : "");

// What runs beside the plan and counts in no number: the agents at work and the questions owed.
function outside(one) {
  const asked = one.desk.asked.length, at = one.doing.length;
  const said = [at ? `${at} at work now` : "Nothing at work now", ...(asked ? [plural(asked, "question")] : [])].join(" · ");
  return `<section class="pl-out" data-outside><h3>Outside the plan</h3><p>${said}. None of these count in the percentage.</p>${at
    ? `<ul class="pl-ol">${one.doing.map(work => `<li><span class="mark building"></span><span>${esc(work)}</span></li>`).join("")}</ul>` : ""}</section>`;
}

// One CEO's sheet over the desk: blocks are the view's own (its notes, thumbs and questions), drawn under the head.
// With one open intent it comes before the number; with several the number leads and each intent heads its own stages.
// fresh slides it in, once, when it opens; a redraw draws it in place.
export function plan(one, blocks, fresh) {
  const {map, standing: s} = one, intents = map ? map.intents : [];
  const body = map === null ? `<p class="pl-none" data-no-map><b>No signed plan.</b> So no number. Sign one in your next session and it
    appears here whole.</p>` : intents.length > 1 ? number(map) + intents.map(intent => intentOf(intent) + intent.stages.map(stage).join("")).join("")
    : intentOf(intents[0]) + number(map) + intents[0].stages.map(stage).join("");
  return `<div class="pl-scrim${fresh ? " in" : ""}" data-close></div><aside class="pl${fresh ? " in" : ""}" data-view="${esc(one.name)}"
    aria-label="Entire plan"><div class="pl-top"><h2>${esc(one.name)}</h2><button class="pl-x" data-close aria-label="Close">✕</button></div>
    <p class="pl-sub" data-standing="${esc(s.colour)}"><i class="sd"></i><b>${esc(s.word)}</b> · ${esc(s.why)}</p>${blocks}${body}${onTop(one)}${outside(one)}${pageJobs(one)}</aside>`;
}
