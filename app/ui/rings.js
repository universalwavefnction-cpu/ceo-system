// The desk as the owner picked it on 2026-11-15: one ring a CEO with a signed plan, its outer arc the orders landed and
// its inner arc the stages proven; a chip a CEO with none or a file unreadable; one quiet line for those resting. It draws
// what model.js returns and decides nothing; rings.css holds its look.
import {clock, day} from "./model.js";

export const esc = value => String(value).replace(/[&<>"']/g, ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;",
  "'": "&#39;"}[ch]));
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const share = percent => (percent === null ? "–" : `${percent}<small>%</small>`);
const badge = one => (one.desk.owed ? `<span class="badge" data-asks="${one.desk.owed}" title="needs you">${one.desk.owed}</span>` : "");
// A CEO the desk cannot vouch for says its standing in place of its stage: not reached, stopped, failed, or its login spent.
const troubled = one => one.standing.colour === "grey" || one.standing.colour === "red" || one.standing.word === "Login spent";
const said = one => `${esc(one.standing.word)} · ${esc(one.standing.why)}`;
const dot = one => (!one.reached ? "stale" : one.standing.colour === "red" ? "stop" : one.working ? "moving" : "rest");

function ring(one) {
  const {map} = one, stages = map.intents.flatMap(intent => intent.stages), at = stages.find(stage => stage.current);
  return `<article class="card${one.reached ? "" : " stale"}" style="--p: ${map.percent ?? 0}" data-ceo="${esc(one.name)}" tabindex="0">${badge(one)}
    <div class="rg" data-ring data-built="${map.landed}" data-needed="${map.all}" data-passed="${map.proven.passed}"
      data-stages="${map.proven.stages}" title="outer: orders landed · inner: stage proofs passed, ${map.proven.passed} of ${map.proven.stages}">
      <div class="cone" data-arc="built"></div><i class="cap"></i><div class="cone2" data-arc="proven" style="--q: ${map.proven.percent}"></div>
      <div class="share" data-share>${share(map.percent)}</div><div class="of">${map.landed} of ${map.all}</div></div>
    <div class="name"><span class="dot ${dot(one)}"></span>${esc(one.name)}</div>
    <p class="stage" data-stage-line>${troubled(one) ? said(one) : `Stage ${at.no} of ${stages.length} · <b>${esc(at.title)}</b>`}</p>
    <p class="eta" data-estimate>${esc(map.estimate.says)}</p></article>`;
}

function chip(one) {
  const tail = troubled(one) ? esc(one.standing.word) : one.doing.length ? `${one.doing.length} at work` : "nothing building";
  return `<article class="mini" data-ceo="${esc(one.name)}" data-no-plan tabindex="0"><span class="ghost"></span>
    <span class="t"><b>${esc(one.name)}</b><small>No signed plan · ${tail}</small></span>${badge(one)}</article>`;
}

function head(m) {
  const f = m.fleet, late = f.reached < f.of || m.feed.stale;
  return `<header class="top" data-tauri-drag-region><h1>CEOs</h1><span class="read" data-read data-state="${late ? "late" : "live"}">
      <span class="dot ${late ? "late" : "live"}"></span>${m.feed.at === null ? "Never updated" : `Last updated <b>${clock(m.feed.at)}</b>`}
      · ${f.reached} of ${f.of} CEOs reached</span></header>`;
}
// The estimated finish of the plan that ends last, with whose it is, its slip and how many plans have no estimate yet.
function finish(f) {
  const {day, ceo, slips, undated, done} = f.finish, more = undated ? [`${plural(undated, "plan")} not estimated yet`] : [];
  return f.plans ? `<p class="finish" data-finish><small>Estimated finish</small><b>${day ? esc(day) : done ? "All landed" : "No estimate yet"}</b><span>${
    [...(day ? [`last to finish: ${esc(ceo)}`, `could slip to ${esc(slips)}`] : []), ...more].join(" · ")}</span></p>` : "";
}
// The headline: the pooled share set largest, then what is at work and what needs him, then the finish.
function hero(f) {
  const asks = f.asks ? `, and <span class="ask">${plural(f.asks, "question")} ${f.asks === 1 ? "needs" : "need"} you</span>` : "";
  return `<section class="hero" data-headline data-plans="${f.plans}" data-landed="${f.landed}" data-needed="${f.all}">
      <div class="big" data-share>${share(f.percent)}</div><p>of <b>${plural(f.plans, "signed plan")}</b> ${f.plans === 1 ? "has" : "have"}
      landed. <b>${f.work}</b> at work now${asks}.</p>${finish(f)}</section>`;
}

// The whole desk: the head, the rings, the chips, who rests, and the legend; trouble is the board's own notice, if any,
// and over is what lies over the desk, one CEO's plan sheet or nothing.
export function desk(m, trouble, over) {
  const shown = m.ceos.filter(one => !one.resting), resting = m.ceos.filter(one => one.resting);
  const chips = [...shown.filter(one => one.map === null).map(chip), ...m.unreadable.map(one => `<article class="mini"
    data-ceo="${esc(one.name)}" data-unreadable><span class="ghost"></span><span class="t"><b>${esc(one.name)}</b>
    <small>Unreadable · ${esc(one.why)}</small></span></article>`)];
  const rest = resting.map(one => `<span data-rest="${esc(one.name)}"><span class="dot rest"></span>${esc(one.name)}, since ${
    one.tick === null ? "never" : day(one.tick)}</span>`);
  return `<div class="rings">${head(m)}<div class="page" id="scroll" data-view="all">${trouble}${hero(m.fleet)}
    <section class="grid" data-rings>${shown.filter(one => one.map !== null).map(ring).join("")}
      ${chips.length ? `<div class="minis">${chips.join("")}</div>` : ""}</section>
    <div class="foot">${rest.length ? `<p data-resting>Resting: ${rest.join(" · ")}</p>` : ""}<span class="spacer"></span>
      <p class="key" data-legend><span><i class="k-out"></i>outer: orders landed</span> <span><i class="k-in"></i>inner: stage proofs passed</span>
      <span><i class="k-ask"></i>needs you</span></p></div></div>${over}</div>`;
}
