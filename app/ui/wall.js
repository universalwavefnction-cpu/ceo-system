// The desk as the owner picked it on 2026-11-22, the Number wall: one tile a CEO, its number the signed plan's share alone,
// wearing the look model.js gives it, its two facts under it. A tile is a door to that CEO's plan. It draws what model.js
// returns and decides nothing; wall.css holds its look.
import {clock, day, howOld} from "./model.js";
import {drawers} from "./drawers.js";
import {jobsTab} from "./jobs.js";

export const esc = value => String(value).replace(/[&<>"']/g, ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;",
  "'": "&#39;"}[ch]));
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const number = (percent, look) => `<span class="n" data-share data-look="${look ?? "none"}">${
  percent === null ? "–" : `${percent}<small>%</small>`}</span>`;
const title = text => (text ? `title="${esc(text)}" ` : "");
const line = (mark, dot, said) => `<span class="st"${mark}><i class="${dot ? `dot ${dot}` : "gap"}"></i><span>${said}</span></span>`;

// The tag beside a name: why its number is not one the app vouches for.
const TAG = {lost: "last known", disagree: "counts disagree", unchecked: "not checked", stopped: "stopped", spent: "login spent"};
// A look as the head says it of a plan counted without being vouched for.
const UNVOUCHED = {disagree: "counts disagree", stopped: "stopped", spent: "login spent", unchecked: "not checked"};
const CHECK = {agree: check => `checked ${clock(check.at)}`, disagree: () => "the counts disagree", none: () => "not checked"};
const FRESH = {fresh: "Fresh", ageing: "Ageing", lost: "Not reached"};

// How old a reading is, or since when its CEO is not reached.
export const read = one => `<b>${FRESH[one.fresh]}</b> · ${one.fresh !== "lost" ? `read ${howOld(one.age)} ago`
  : one.answered === null ? "never answered" : `since ${day(one.answered)}, ${clock(one.answered)}`}`;
const aged = (one, said = read(one)) => line(` data-age="${one.fresh}"`, one.fresh, said);
// The two facts under a number, apart: its reading's age, and the second count of one reached; then, of a CEO stopped, with
// its login spent or in a pass running, its standing's word and why.
function facts(one) {
  const {check, standing: s} = one, still = ["Stopped", "Login spent", "Pass running"].includes(s.word);
  return aged(one) + (one.reached ? line("", "", `<span ${title(check.why)}data-check="${check.state}">${CHECK[check.state](check)}</span>`) : "")
    + (still ? line(` data-standing="${esc(s.word)}"`, s.colour, `<b>${esc(s.word)}</b> · ${esc(s.why)}`) : "");
}

function tile(one) {
  const {map, look} = one, top = one.top.length, owed = one.desk.owed;
  return `<button class="tile" data-ceo="${esc(one.name)}" data-look="${look}"><span class="nm"><b>${esc(one.name)}</b>${
    TAG[look] ? `<em>${TAG[look]}</em>` : ""}${owed ? `<span class="badge" data-asks="${owed}" title="needs you">${owed}</span>` : ""}</span>
    <span class="mid">${map ? number(map.percent, look) : `<span class="none" data-no-plan>No signed plan, so no number</span>`}<span>${facts(one)}</span></span>
    <span class="foot"><span>In the plan<b>${map ? `${map.landed} <small>of ${map.all} landed</small>` : "<small>no plan</small>"}</b></span>
      <span class="top" data-on-top="${top}">${map ? `On top<b>+${top} <small>more` : `Orders<b>${top} <small>${top === 1 ? "order" : "orders"}`}</small></b></span></span></button>`;
}

const unreadable = one => `<article class="tile bad" data-ceo="${esc(one.name)}" data-unreadable><span class="nm"><b>${esc(one.name)}</b></span>
  <span class="mid"><span class="none">Unreadable · ${esc(one.why)}</span><span>${
    one.one ? aged(one) : aged(one, `<b>${FRESH.lost}</b> · last answer unknown`)}</span></span></article>`;

const rests = resting => (resting.length ? `<div class="tile rest" data-resting><b>Resting</b>${resting.map(one =>
  `<span data-rest="${esc(one.name)}">${esc(one.name)}, since ${one.tick === null ? "never" : day(one.tick)}</span>`).join("")}</div>` : "");

function bar(m, tabs) {
  const f = m.fleet, late = f.reached < f.of || m.feed.stale;
  return `<header class="bar" data-tauri-drag-region><h1>CEOs</h1><span class="read" data-read data-state="${late ? "late" : "live"}">
    <span class="dot ${late ? "ageing" : "fresh"}"></span><span>${[m.feed.at === null ? "Never read" : `Read <b>${clock(m.feed.at)}</b>`,
    ...(f.oldest === null ? [] : [`<span data-oldest>oldest reading ${howOld(f.oldest)}</span>`]), `${f.reached} of ${f.of} reached`].join(" · ")}</span></span>${tabs}</header>`;
}

// The head: the reached plans pooled into one number in their weakest look, whom it counts without vouching for and whom it
// leaves out, what is at work, what stands on top, and the door to the questions of the first CEO asking.
function hero(f, asking) {
  const unvouched = f.unvouched.map(one => `${esc(one.name)} (${UNVOUCHED[one.look]})`).join(", ");
  const left = f.left.map(name => `${esc(name)} (not reached)`).join(", ");
  const notes = [...(unvouched ? [`Not double-checked: ${unvouched}.`] : []), ...(left ? [`Left out: ${left}.`] : []),
    ...(f.work ? [`${f.work} at work now.`] : [])].join(" ");
  const said = f.plans ? `<b>of the plan:</b> ${f.landed} of ${plural(f.all, "order")} in ${plural(f.plans, "signed plan")} ${f.landed === 1 ? "has" : "have"} landed.`
    : f.left.length ? "No signed plan is reached, so no number." : "No signed plan, so no number.";
  return `<section class="hero" data-headline data-plans="${f.plans}" data-landed="${f.landed}" data-needed="${f.all}">${number(f.percent, f.look)}
    <p class="say">${said}${notes ? `<small>${notes}</small>` : ""}</p>
    <p class="more" data-on-top="${f.top}"><b>+${f.top}</b>more on top</p>${asking ? `<button class="asks" data-asks="${f.asks}" data-door="${esc(asking.name)}"><b>${
    f.asks}</b><span>${f.asks === 1 ? "needs" : "need"} you<small>open ${esc(asking.name)}'s questions</small></span></button>` : ""}</section>`;
}

// The two tabs, Desk and Jobs, the one drawn pressed.
const button = (name, word, pressed) => `<button class="tab" data-tab="${name}" aria-pressed="${pressed}">${word}</button>`;
const tabs = jobs => button("desk", "Desk", !jobs) + button("jobs", "Jobs", jobs);

// The whole desk: the header, the head, the tiles, those with a plan first, and any drawers left for it; trouble is the board's own notice, if any,
// over is what lies over the desk, one CEO's plan sheet or nothing; the clock dates the drawers. With any job to show the
// header offers two tabs, and tab "jobs" draws the jobs in place of the head, the tiles and the drawers; with none the desk
// is what it was before the tabs, whatever tab says.
export function desk(m, trouble, over, tab = "desk") {
  const shown = m.ceos.filter(one => !one.resting), resting = m.ceos.filter(one => one.resting);
  const tiles = [...shown.filter(one => one.map !== null), ...shown.filter(one => one.map === null)].map(tile);
  const any = m.jobs.ceos.length + m.jobs.machines.length > 0, jobs = any && tab === "jobs";
  return `<div class="wall"><div class="home">${bar(m, any ? tabs(jobs) : "")}<div class="page" id="scroll" data-view="all">${trouble}${
    jobs ? jobsTab(m.jobs) : `${hero(m.fleet, shown.find(one => one.desk.owed))}
    <section class="tiles" data-tiles>${tiles.join("")}${m.unreadable.map(unreadable).join("")}${rests(resting)}</section>${drawers(m.drawers, Date.now())}`
  }</div></div>${over}</div>`;
}
