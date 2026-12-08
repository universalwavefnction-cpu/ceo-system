// What a sheet's button types in its CEO's chat, which herdr pane on this Mac holds that chat, and the line the sheet
// says after. Pure: view.js does the invoking. A message is typed and never sent: the owner reads it, adds what he
// likes and presses Enter in the chat himself. The CEO's own chat knows its project, so no message names it.

// A value on one line: a line break or other control character typed in a chat could send it, so each run is a space.
const line = value => String(value ?? "").replace(/[\p{Cc}\u2028\u2029]+/gu, " ");
const WORDS = {
  ceo: () => "From the sheet: ",
  talk: d => `About order ${d.order}: what do you need from me here, in one line, and what is your pick?`,
  take: d => `About order ${d.order}: I take your pick, "${d.pick}". Go ahead.`,
  mine: d => `About order ${d.order}: why does the signed intent not settle this, so that you cannot decide it yourself?`,
  agree: d => `About the stage "${d.stage}": I agree, build it.`,
  first: d => `About the stage "${d.stage}": before I agree, walk me through it.`,
  intent: d => `About the intent "${d.intent}": `,
};

// The message a button of kind types, from what it carries (its dataset: order, pick, stage, intent); "" for no kind
// the sheet draws.
export function message(kind, data) {
  if (!Object.hasOwn(WORDS, kind)) return "";
  const d = Object.fromEntries(["order", "pick", "stage", "intent"].map(key => [key, line(data?.[key])]));
  return WORDS[kind](d);
}

const last = path => String(path ?? "").replace(/[/\\]+$/, "").split(/[/\\]/).pop();
const parsed = text => {
  try {
    return typeof text === "string" ? JSON.parse(text) : null;
  } catch {
    return null;
  }
};

// The chat to type in for the CEO named ceo, from what chat_panes gave: each claude agent, across the sessions in order,
// whose folder's last part is that of the CEO's folder in fleet.json. One: its session and terminal; several: the one in
// the session named ceo-<that part>, when exactly one is there. found is the sessions holding one, each once.
export function route(panes, ceo) {
  const none = {session: null, target: null, found: []}, fleet = parsed(panes?.fleet)?.ceos;
  const entry = Array.isArray(fleet) ? fleet.find(one => one && one.name === ceo) : undefined;
  const part = entry && typeof entry.folder === "string" ? last(entry.folder) : "";
  if (!part || part === "~") return none;
  const chats = (Array.isArray(panes?.sessions) ? panes.sessions : []).flatMap(one => {
    const agents = one && !one.error ? parsed(one.agents)?.result?.agents : null;
    return Array.isArray(agents) ? agents.filter(agent => agent && agent.agent === "claude" && typeof agent.cwd === "string"
      && last(agent.cwd) === part && typeof agent.terminal_id === "string" && agent.terminal_id)
      .map(agent => ({session: String(one.session), target: agent.terminal_id})) : [];
  });
  const found = [...new Set(chats.map(chat => chat.session))], named = chats.filter(chat => chat.session === `ceo-${part}`);
  const chat = chats.length === 1 ? chats[0] : named.length === 1 ? named[0] : null;
  return {session: chat ? chat.session : null, target: chat ? chat.target : null, found};
}

// The line the sheet shows once a press is done: typed (routed has a session and nothing failed), or why not and that
// the message is copied instead. host is where the CEO's tick runs, said when it is not this Mac.
export function said(ceo, host, routed, failure) {
  const found = routed?.found || [];
  if (failure) {
    return `Could not type in the ${ceo} CEO's chat: ${String(failure).replace(/[\s.]+$/, "")}. The message is copied: paste it there and press Enter.`;
  }
  if (routed?.session) return `Typed in the ${ceo} CEO's chat (${routed.session}), not sent: go to it and press Enter.`;
  if (found.length > 1) {
    return `${found.length} chats could be the ${ceo} CEO's (${found.join(", ")}). The message is copied: paste it in the right one and press Enter.`;
  }
  if (found.length === 1) {
    return `Several chats in ${found[0]} could be the ${ceo} CEO's. The message is copied: paste it in the right one and press Enter.`;
  }
  const where = !host || host === "mac" ? "" : `; ${ceo} runs on ${host}`;
  return `The ${ceo} CEO's chat is not open on this Mac${where}. The message is copied: paste it in its chat and press Enter.`;
}
