// The drawers other programs leave for the app, drawn as model.js reads them, under the tiles (wall.js's desk()). With none
// left it draws nothing at all, so the desk is what it was without them. It decides nothing; wall.css holds its look.
import {clock, day, heading, howOld} from "./model.js";
import {esc} from "./wall.js";  // a cycle, safe: esc is only called once both modules have loaded

const age = (one, now) => (one.state === "grey" ? `true until ${day(one.true_until)}, ${clock(one.true_until)}, now past`
  : `made ${howOld(now - one.made_at)} ago`);
const row = one => `<li data-row-state="${one.state}"><span>${esc(one.label)}</span><b>${esc(one.value)}</b></li>`;

function drawer(one, now) {
  const head = `<article class="drawer" data-drawer="${esc(one.name)}" data-state="${one.state}"><h2>${esc(heading(one))}</h2>`;
  if (one.state === "unreadable") return `${head}<p class="dr-why"><b>Unreadable</b> · ${esc(one.why)}</p></article>`;
  return `${head}<p class="dr-say">${esc(one.summary)}</p><p class="dr-age">${age(one, now)}</p>${
    one.rows.length ? `<ul>${one.rows.map(row).join("")}</ul>` : ""}</article>`;
}

// now, in milliseconds, is the time the drawers' ages are told from.
export const drawers = (shown, now) => (shown.length
  ? `<section class="drawers" data-drawers>${shown.map(one => drawer(one, now)).join("")}</section>` : "");
