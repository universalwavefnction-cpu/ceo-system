// The conversation with a project's CEO as its page draws it (design/2026-12-22-see-talk-assign/the-chat). Pure: side.js does every press. All of it is
// text: only the Markdown below becomes markup, only an http(s) address a link, without an href: the page cannot follow it, its press opens the browser.
import {called, clock, day, esc, upper} from "./model.js";
import {orb} from "./planet.js";
import {asks} from "./staff.js";
// An address may hold one pair of brackets and never ends in a full stop. The marks: `code`, [words](address), **bold**, an address, *slant*, _slant_.
const ADDRESS = /https?:\/\/(?:[^\s\p{Cc}<>"'`»()[\]]|\([^\s\p{Cc}<>"'`»()[\]]*\))*(?:[^\s\p{Cc}<>"'`»()[\].,;:!?*]|\([^\s\p{Cc}<>"'`»()[\]]*\))/gu;
const MARKS = new RegExp([/`([^`\n]+)`/u, /\[([^\]\n]{1,400})\]\((https?:\/\/(?:[^\s\p{Cc}()]|\([^\s\p{Cc}()]*\))+)\)/u, /\*\*(.{1,1500}?)\*\*/u, `(${ADDRESS.source})`,
  /\*([^\s*](?:[^*\n]{0,600}[^\s*])?)\*(?![\p{L}\p{N}*])/u, /_([^\s_](?:[^_\n]{0,600}[^\s_])?)_(?![\p{L}\p{N}_])/u].map(one => one.source ?? one).join("|"), "gu");
const link = (url, words) => (url.length > 2000 ? words : `<a role="link" tabindex="0" data-url="${esc(url)}" title="${esc(url)}">${words}</a>`);
const short = url => esc(url.replace(/^https?:\/\/(www\.)?|\/$/g, "").replace(/^(.{42}).{3,}$/, "$1…"));
const marked = (text, marks, draw, at = 0) => [...text.matchAll(marks)].map(m => {  // draw: a match's markup, or null for one that is only text
  const html = draw(m), before = text.slice(at, m.index); return html === null ? "" : (at = m.index + m[0].length, esc(before) + html);
}).join("") + esc(text.slice(at));
const plain = text => marked(text, ADDRESS, ([url]) => link(url, short(url)));  // his own lines are no Markdown
const inline = (text, links = true) => marked(text, MARKS, m => {
  const [, code, words, to, bold, url, star, low] = m, slant = star ?? low;
  if (slant) return /[\p{L}\p{N}_*]/u.test(text[m.index - 1] ?? "") ? null : `<i>${inline(slant, links)}</i>`;  // a_name_so is none
  return url ? (links ? link(url, short(url)) : null) : code ? `<code>${esc(code)}</code>` : bold ? `<b>${inline(bold, links)}</b>` : links ? link(to, inline(words, false)) : inline(words, false);
});
// An answer's first sentence, which the newest answer draws large; it never ends inside a mark. The day's reminder before it is none.
const REMINDER = /^(\*\*Now · .*|_.*_|Day \d+ of \d+.*)$/;
function lead(text) {
  const spans = [...text.slice(0, 2000).matchAll(MARKS)].map(m => [m.index, m.index + m[0].length]), ends = [...text.slice(0, 224).matchAll(/[.!?](?:\*\*)?(?=\s|$)/g)].map(m => m.index + m[0].length);
  const end = ends.find(at => at > 12 && !spans.some(([from, to]) => from < at && at < to)) ?? (text.length <= 220 ? text.length : 0), rest = text.slice(end).trim();
  return end ? `<span class="lead${end > 150 ? " long" : end > 90 ? " mid" : ""}">${inline(text.slice(0, end))}</span>${rest && ` <span>${inline(rest)}</span>`}` : inline(text);
}
const ITEM = /^(\s*)(?:[-*•]|(\d+)[.)])\s+([^]*)$/, FENCE = /^\s*(```+|~~~+)/, broken = html => html.replace(/\n/g, "<br>");
export function drawn(text) {
  const lines = text.split(/\r?\n/), out = []; let words = [], led = false, n = 0;
  const run = more => { const from = n; while (n < lines.length && more(lines[n])) n++; return lines.slice(from, n--); };  // from line n on; n is then its last
  const done = () => {  // the paragraph read so far
    const pre = led ? 0 : words.findIndex(one => !REMINDER.test(one)), day = words.splice(0, pre < 0 ? words.length : pre);
    if (day.length) out.push(`<p class="pre">${day.map(one => `<span>${inline(one)}</span>`).join(" ")}</p>`);
    if (words.length) out.push(`<p>${broken((led ? inline : lead)(words.join("\n")))}</p>`); [led, words] = [led || words.length > 0, []];
  };
  for (; n < lines.length; n++) {
    const line = lines[n], under = lines[n + 1] ?? "", fence = FENCE.exec(line)?.[1], opens = !led && !words.length;
    if (!line.trim() || fence || /^(#{1,6}\s|>)/.test(line) || ITEM.test(line)) done();
    if (fence) { n++; out.push(`<div class="scene"><pre tabindex="0">${esc(run(one => !one.trim().startsWith(fence)).join("\n"))}</pre><button type="button" class="wider" tabindex="0">Show whole</button></div>`); n++; }  // a drawing keeps its lines
    else if (/^\s*\|.*\|/.test(line) && under.includes("-") && /^[\s:|-]+$/.test(under)) {
      done(); n += 2; const row = (one, tag) => `<tr>${one.trim().replace(/^\||\|$/g, "").split("|").map(cell => `<${tag}>${inline(cell.trim())}</${tag}>`).join("")}</tr>`;
      out.push(`<div class="grid"><table>${row(line, "th")}${run(one => /^\s*\|/.test(one)).map(one => row(one, "td")).join("")}</table></div>`);
    } else if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { done(); out.push("<hr>"); }
    else if (ITEM.test(line)) {
      const all = [];  // each with its further lines; a mark with nothing after it is one of those
      for (const one of run(one => ITEM.test(one) || /^(?:\s+\S|(?:[-*•]|\d+[.)])$)/.test(one) && !FENCE.test(one))) all.push(ITEM.test(one) ? one : `${all.pop()}\n${one}`);
      out.push(`<ul>${all.map(one => ITEM.exec(one)).map(([, space, number, rest], k) => `<li${space.length > 1 ? ` class="in${Math.min(2, space.length >> 1)}"` : ""}><i>${number ? `${number}.` : "•"}</i><span>${broken((opens && !k ? lead : inline)(rest.replace(/\n\s+/g, "\n")))}</span></li>`).join("")}</ul>`); led = true;
    } else if (/^#{1,6}\s/.test(line)) out.push(`<p><b>${inline(line.replace(/^#+\s+/, ""))}</b></p>`);
    else if (/^>/.test(line)) out.push(`<blockquote>${run(one => /^>/.test(one)).map(one => inline(one.replace(/^>\s?/, ""))).join("<br>")}</blockquote>`);
    else if (line.trim()) words.push(line);
  }
  return done(), out.join("");
}
const DATE = new Intl.DateTimeFormat("en-GB", {weekday: "long", day: "numeric", month: "long"}), date = at => DATE.format(at * 1000).replace(",", "");
const hour = at => clock(at * 1000), when = (at, now) => (date(at) === date(now) ? hour(at) : `${day(at * 1000)}, ${hour(at)}`);
// A text whose markup cannot be made stands plain in the same frame, its lines kept: rich makes the markup, draw the frame around it.
const bare = text => `<p>${broken(esc(text))}</p>`, stand = (rich, draw) => { try { return draw(rich); } catch { return draw(bare); } };
const part = ({say = "", paste, pictures}, words) => (pictures ? `<span class="pic">${pictures > 1 ? `${pictures} pictures` : "Picture"}</span>`
  : paste ? `<details><summary>Pasted text, ${paste.trim().split(/\s+/).length.toLocaleString("en-GB")} words</summary><div>${words(paste)}</div></details>`
  : say.length > 700 ? `<div class="long">${words(say)}</div><button type="button" class="all" tabindex="0">Show all</button>` : `<div>${words(say)}</div>`);
// How a command ended, by talk.py's `ran`. Its words are the CEO's own, written before it ran: the fold's tip says so.
const ENDS = {well: "well", badly: "badly", stopped: "stopped", background: "went on in the background"}, NO_LOG = "no session log on this Mac";
const TIP = "Each command is told in the words the CEO wrote before it ran. How it ended is what the machine saw.", some = (n, word) => (n ? [`${n} ${word}${n > 1 ? "s" : ""}`] : []);
function folded(all) {
  const ran = all.filter(one => one.ran).length, bad = all.filter(one => one.ran === "badly").length;
  return `<details class="notes"><summary${ran ? ` title="${TIP}"` : ""}>${[...some(all.length - ran, "note"), ...some(ran, "command")].join(", ")} while working${bad ? `, <b>${bad} ended badly</b>` : ""}</summary>${all.map(one => one.html).join("")}</details>`;
}
// One item as talk.py gives it. More when sent from here: end (under his line instead of its time), time (who answered and when, as far as it is known).
function item(one, now) {
  if (one.ran) return `<div class="ran${one.ran === "badly" ? " bad" : ""}"><span>${esc(one.text || "a command without words")}</span><i>${ENDS[one.ran] ?? ""}</i></div>`;
  const time = (one.tell ? "read " : "") + esc(one.time ?? (one.who === "he" ? when : hour)(one.at, now));  // a line of the app's: its row was written as the CEO read it
  return one.who === "he" ? `<div class="mine"><div class="me">${one.parts.map(each => stand(plain, words => part(each, words))).join("")}</div>${one.end || `<time>${time}</time>`}</div>`
    : `<div class="says${one.note ? " aside" : ""}">${stand(drawn, words => words(one.text))}${one.note || !time ? "" : `<time>${time}</time>`}</div>`;
}
// Whether text, sent from here, is what the conversation holds as said: spaces aside, a login in it masked there. Between two masks each piece is
// looked for once, from where the one before it ended, so no length and no number of masks makes it slow.
const even = text => text.trim().replace(/\s+/g, " ");
function same(text, said) {
  const all = even(text), [first, ...more] = even(said).split("••••••"), last = more.pop(); let at = first.length;
  if (last === undefined || !all.startsWith(first)) return all === first;
  for (const one of more) { const from = all.indexOf(one, at + 1); if (from < 0) return false; at = from + one.length; }
  return all.endsWith(last) && at < all.length - last.length;
}
// What was sent from here, th (side.js), and stands not in said, as items. A line the conversation holds stands only there, under the key it was sent with, so
// its piece stays in its place on the page; its answer from tell stays until the CEO has answered it there. Under a line given to a living chat: how it stands.
// Under the newest other one nobody answered: why a floor holds it, else "received"; last, what failed and why. A line that failed may have come through all
// the same: the thread's file then holds one that is not in mine, so the file's lines are found in mine by their words, the newest first. An answer that no
// conversation here can hold says so: a stand-in's, a member's, or one to a line that stands in none.
function sent(th, said) {
  const all = [], taken = new Set(), under = (look, words) => words && `<div class="${look}">${esc(words)}</div>`;
  for (const l of th.file?.lines ?? []) l.who === "owner" ? all.push({key: `told ${all.length}`, text: l.text, at: l.at / 1000, id: l.id, stands: l.stands, got: true, answers: []}) : all.at(-1)?.answers.push(l);
  const mine = th.mine.map(one => ({...one, answers: []})), first = mine.splice(0, all.length);
  for (const one of [...all].reverse()) { const k = first.findLastIndex(other => even(other.text) === even(one.text)); if (k >= 0) { const [{key, at}] = first.splice(k, 1); Object.assign(one, {key, at}); } }
  // A line known by its number is no other one of the same words; the terminal may have cut its row short.
  const holds = (one, i) => (!one.id || i.tell === one.id) && i.parts.some(({say}) => say && (i.cut ? even(one.text).startsWith(even(say).split("••••••")[0]) : same(one.text, say)));
  const left = [...all, ...first, ...mine].map(one => {
    const k = said.findIndex((i, k) => i.who === "he" && i.at >= one.at - 5 && !taken.has(k) && holds(one, i));
    if (k >= 0) said[taken.add(k), k] = {...said[k], key: one.key};
    return {...one, held: said[k], done: k >= 0 && said.slice(k).some(i => i.who === "ceo" && !i.note && i.turn === said[k].turn)};
  }).filter(one => (one.held ? !one.done && one.answers.length : true));
  const last = left.findLast(one => !one.answers.length && !one.stands), why = th.file?.waiting ? `waiting: ${th.file.waiting}` : last?.got ? "received" : "";
  const his = ({text, at}, key, end) => ({key, turn: key, who: "he", at, parts: [{say: text}], end});
  const its = (one, a, k, at) => ({key: `${one.key} ${k}`, under: one.key, turn: one.held?.turn ?? one.key, who: "ceo", at, text: a.text, time: [a.who !== "ceo" && a.who, a.at !== null && hour(at), !(a.who === "ceo" && one.held) && NO_LOG].filter(Boolean).join(" · ")});
  return [...left.flatMap(one => [...(one.held ? [] : [his(one, one.key, !one.answers.length && under("rcv", one.stands || (one === last ? why : "")))]), ...one.answers.map((a, k) => its(one, a, k, Math.max(one.at, a.at / 1000)))]),
    ...(th.failed ? [his(th.failed, "unsent", under("terr", `Not sent: ${th.failed.why}`))] : [])];
}
// The talk piece by piece, {key, html, newest}: said, the conversation's items {…, chat, key}, with what was sent from here where its time puts it, an
// answer always under its question, and right under it when nobody knows its time. newest: the key of his newest line, or of the one that stays, on the
// pieces of its block: with it those he wrote within a minute before, and the answer of its turn, large. A line says where the day changes or the CEO
// left a chat for a fresh one; a turn's notes and commands fold into one, in their order; while nobody has answered, its last note stands, between the fold of what came before it and that of what came after.
export function pieces(said, th, now, stays) {
  const all = [...said], out = [];
  for (const one of sent(th, all)) {
    const from = all.findIndex(other => other.key === one.under), next = all.findIndex((other, k) => k > from && other.at > one.at), k = next < 0 ? all.length : next;
    all.splice(k, 0, {...one, chat: (all[k - 1] ?? all[k])?.chat});
  }
  const held = all.findIndex(one => one.key === stays), mine = held < 0 ? all.findLastIndex(one => one.who === "he") : held, later = all.findIndex((one, n) => n > mine && !one.note); let from = mine, fold = null;
  while (from > 0 && all[from - 1].who === "he" && all[from].at - all[from - 1].at < 60) from--;
  const says = one => one.who === "ceo" && !one.note, turns = all.slice(from, mine + 1).map(one => one.turn), answer = mine < 0 ? all.findLastIndex(says) : all.findIndex((one, n) => n > mine && says(one) && turns.includes(one.turn)), to = answer < 0 ? later : answer + 1; if (mine < 0) from = answer;
  const word = answer < 0 ? all.findLastIndex(one => !one.ran) : -1, last = all[word]?.turn === all.at(-1)?.turn ? word : -1;
  all.forEach((one, n) => {
    const above = all[n - 1], newest = n >= from && (to < 0 || n < to) && (all[mine]?.key ?? "all"), fresh = above && above.chat !== one.chat; one.html ??= item(one, now);
    if (fresh || !above || date(above.at) !== date(one.at)) out.push(fold = {key: `over ${one.key}`, newest: n > from && newest, html: fresh ? `<div class="seam">A fresh chat begins, ${when(one.at, now)}</div>` : `<div class="when">${date(one.at)}</div>`});
    if (!one.note) return void out.push(fold = {key: one.key, newest, html: n === answer ? one.html.replace("says", "says big") : one.html});
    if (n === last) return void out.push(fold = {key: one.key, newest, html: one.html});
    if (!fold?.notes || fold.newest !== newest || fold.turn !== one.turn) out.push(fold = {key: `notes ${one.key}`, newest, turn: one.turn, notes: []});
    fold.notes.push(one);
  });
  return out.map(({notes, ...one}) => (notes ? {...one, html: folded(notes)} : one));
}
const span = s => { const m = Math.max(1, Math.round(s / 60)), h = Math.floor(m / 60), r = m % 60; return h ? `${h} h${r ? ` ${r} min` : ""}` : `${m} min`; };
// What the CEO does now, in one true line (state as talk.py gives it, or page-only none / unreadable / stale from side.js).
export function doing(st, now) {
  const {is, since, n, for: what = "", why, moved} = st || {}, at = since == null ? "" : when(since, now), on = what ? `: ${what}` : "";
  const wait = why === "plan" ? `Waiting for your approval on the plan${at && ` since ${at}`}`
    : why === "permission" ? `Waiting for your permission${at && ` since ${at}`}${on}` : `Waiting for you${at && ` since ${at}`}${on}`;
  return {working: `Working${at && ` since ${at}`}${on}`, waiting: wait, stuck: `Stuck — nothing moved for ${span(now - (moved ?? since ?? now))}${on}`,
    agents: `Waiting for ${n === 1 ? (what ? `agent ${what}` : "an agent") : `${n} agents${what && ` (${what})`}`} since ${at} · you can write`,
    tasks: `Waiting on ${n > 1 ? `${n} background jobs` : "a background job"} since ${at}${on} · you can write`,
    error: at ? `Stopped by an error, ${at}` : "Stopped by an error", free: `Free${at && ` since ${at}`}`, closed: `Not open now${at && `. Last word ${at}`}`,
    none: "No chat found on this Mac", unreadable: "The chat cannot be read right now",
    stale: at ? `Out of date — last read ${at}` : "Out of date — the chat is not current"}[is] ?? "";
}
// The page: who it is and what it does, the project's staff (mates), the button that sets it beside the dashboard or over it (side.js names it), the
// talk, and the line. The button to what came later has a row of its own, where the microphone stands too, over the window (side.css); under the line, its languages and what it says (listen.js).
export const whose = ceo => `${ceo.length < 4 ? ceo.toUpperCase() : upper(ceo)}'s CEO`;
export const mates = (ceo, staff) => staff.map(one => [one.name, asks(one)]).map(([name, waits]) => `<button type="button" tabindex="0" data-mate="${esc(name)}" title="${esc(called(name))}">${orb(ceo, name, 30, false, "", waits)}<span>${esc(called(name))}</span></button>`).join("");
export const page = ceo => `<header class="hd"><button type="button" class="shut" tabindex="0" aria-label="Back to the dashboard"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 5-7 7 7 7"/></svg></button>${
  orb(ceo, null, 45)}<span class="whom"><b>${esc(whose(ceo))}<em></em></b><small role="status"></small></span><nav class="others" aria-label="Agents"></nav><button type="button" class="size" tabindex="0"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5h14a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1M14 5v14"/><path d="M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7"/></svg></button></header><div class="thread" tabindex="0" role="region" aria-label="The conversation">${
  ""}<div class="flow"><section class="newest"><button type="button" class="earlier" tabindex="0">Earlier</button></section></div></div><div class="below"><button type="button" class="newer" tabindex="0" hidden></button></div><div class="give"><div class="line"><span class="to">${esc(`to ${ceo}'s CEO`)}</span>${
  ""}<textarea rows="1" aria-label="${esc(`Write to ${ceo}'s CEO`)}" placeholder="One line" autocomplete="off" spellcheck="false"></textarea><button type="button" class="speak" tabindex="0" aria-label="Speak"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></svg></button><button type="button" class="kbd" tabindex="0" aria-label="Send">⏎</button></div><div class="under"><span class="tongue" role="group" aria-label="The language you speak"><button type="button" tabindex="0" title="English">EN</button><button type="button" tabindex="0" title="Russian">RU</button></span><small class="told" role="status"></small></div></div>`;
