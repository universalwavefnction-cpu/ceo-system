// The recurring jobs as model.js reads them: the Jobs tab (wall.js's desk()) and a CEO's own page (plan.js). It draws and
// decides nothing; wall.css holds its look.
import {clock, day, ownJobs} from "./model.js";
import {esc, read} from "./wall.js";  // a cycle, safe: both are only called once both modules have loaded

const WORD = {"on time": "On time", late: "Late", missed: "Missed", failed: "Failed", "not reported": "Not reported"};
const started = at => (at === null ? "never" : `${day(at)}, ${clock(at)}`);
const job = one => `<li data-job="${esc(one.job)}" data-job-state="${one.state}"><span class="jb-head"><b>${esc(one.job)}</b><span
  class="jb-state">${WORD[one.state]}</span></span><span class="jb-when">${esc(one.schedule)} · last started ${started(one.start)}</span>${
  one.proof ? `<span class="jb-proof">${esc(one.proof)}</span>` : ""}${
  one.state === "not reported" ? `<span class="jb-why">${esc(one.why)}</span>` : ""}</li>`;
const listed = (rows, error) => `${error ? `<p class="job-error" data-jobs-error>${esc(error)}</p>` : ""}${
  rows.length ? `<ul class="jb-list">${rows.map(job).join("")}</ul>` : ""}`;

const ceoGroup = one => `<article class="job-group" data-jobs-of="${esc(one.name)}"><h2>${esc(one.name)}${
  one.host ? ` <small>${esc(one.host)}</small>` : ""}</h2><p class="jb-read">${read(one)}</p>${listed(one.rows, one.error)}</article>`;
const hostGroup = one => `<article class="job-group" data-jobs-host="${esc(one.host)}"><h2>machine · ${esc(one.host)}</h2>${
  listed(one.rows, null)}</article>`;

// The Jobs tab: every CEO's own jobs, then each machine's, once.
export const jobsTab = groups => `<section class="jobs" data-jobs-tab>${groups.ceos.map(ceoGroup).join("")}${
  groups.machines.map(hostGroup).join("")}</section>`;

// A CEO's own jobs on its page, or nothing when it has none and no error.
export function pageJobs(one) {
  const rows = ownJobs(one), {error} = one.jobs;
  return rows.length || error ? `<section class="pl-jobs" data-jobs-of="${esc(one.name)}"><h3>Recurring jobs</h3>${
    listed(rows, error)}</section>` : "";
}
