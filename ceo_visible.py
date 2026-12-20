"""A visible agent. `ceo.py agent --trade "<trade>" <words>`: an agent the owner can see and talk to, opened on his word
as a herdr pane beside the project's living CEO, or in a tab of its own, working in a scratch folder outside the
repository so it is never a second CEO. The plan is pure; the herdr calls, the folder and the event are at the edges."""
import json, os, shlex, shutil, subprocess
from pathlib import Path
from ceo_base import Refused, event, home, own_entry, slugify
NAME_CAP = 48
FLAGS = ("--permission-mode", "bypassPermissions")
IDS = ("pane_id", "terminal_id", "agent_id", "name")  # what a fleet entry's `pane` may name the CEO's pane by
HERDR_ENV = ("HERDR_SESSION", "HERDR_PANE_ID", "HERDR_SOCKET_PATH", "HERDR_TAB_ID", "HERDR_WORKSPACE_ID")

# The pure part.
def names(trade, entry, repo):
    """(<project>, <name>): the fleet entry's name, else the repository folder's, and the trade's, each a slug."""
    own = entry.get("name") if isinstance(entry, dict) and isinstance(entry.get("name"), str) else ""
    return slugify(own) or slugify(repo.name) or "project", slugify(trade)[:NAME_CAP].strip("-")

def apart(scratch, repo):
    """Whether the scratch folder and the repository are apart: neither one inside the other, once resolved."""
    scratch, repo = Path(scratch).resolve(), Path(repo).resolve()
    return not (scratch.is_relative_to(repo) or repo.is_relative_to(scratch))

def prompt(trade, line, scratch):
    """The agent's first message: its trade, where it works and what it must never be, and the owner's line verbatim."""
    return (f"You are the owner's {trade}, opened at his word as a visible agent he can see and talk to.\n\n"
            f"You work in your own folder, {scratch}. You reach the project's repository only through the kernel's "
            "commands (`ceo.py idea`, `ceo.py bug`, `ceo.py tell`) and a git worktree of your own; you are never the "
            "project's CEO, so you file, number and merge no orders.\n\n"
            f"The owner's line, verbatim:\n\n{line}\n")

def start_argv(agent, tab, scratch, home_dir, config, claude, first):
    """herdr's `agent start` arguments: the environment passed both to herdr and through `env` before the command."""
    pairs = [f"HOME={home_dir}"] + ([f"CLAUDE_CONFIG_DIR={config}"] if config else [])
    given = [part for pair in pairs for part in ("--env", pair)]
    return ["agent", "start", agent, "--tab", tab, "--cwd", str(scratch), *given, "--",
            "env", *pairs, claude, *FLAGS, first]

def found(reply, key):
    """The first string under `key` in herdr's JSON reply, looked for at the top, then a level or two down."""
    stack = [reply]
    while stack:
        one = stack.pop(0)
        if isinstance(one, dict):
            if isinstance(one.get(key), str) and one[key]:
                return one[key]
            stack += [v for v in one.values() if isinstance(v, (dict, list))]
        elif isinstance(one, list):
            stack += one
    return None

def living(row):
    """Whether a pane or agent row of herdr's shows an agent running there. A row that names its agent (`agent` set,
    say "claude") is a living agent whatever its `agent_status`, which herdr leaves "unknown" while it cannot read the
    agent's activity; a row whose `agent` is left empty, or that names none and has an `agent_status` of "unknown", is
    a terminal its CEO has exited back to the shell."""
    if "agent" in row:
        return row["agent"] not in ("", None) and not (isinstance(row["agent"], str) and not row["agent"].strip())
    return row.get("agent_status") not in ("unknown", "", None) if "agent_status" in row else True

def living_tab(reply):
    """The tab of the first row in herdr's reply that names one, when that row shows an agent running, else None."""
    stack = [reply]
    while stack:
        one = stack.pop(0)
        if isinstance(one, dict):
            if isinstance(one.get("tab_id"), str) and one["tab_id"]:
                return one["tab_id"] if living(one) else None
            stack += [v for v in one.values() if isinstance(v, (dict, list))]
        elif isinstance(one, list):
            stack += one
    return None

def focused(reply):
    """The focused workspace's ID in `workspace list`'s reply, else the first one's."""
    listed = found_list(reply, "workspaces")
    rows = [w for w in listed if isinstance(w, dict) and isinstance(w.get("workspace_id"), str)]
    return next((w["workspace_id"] for w in rows if w.get("focused")), rows[0]["workspace_id"] if rows else None)

def headless(line):
    """The headless command offered instead of a pane: the owner's line quoted for the shell, one word whatever it holds."""
    return f"ceo.py tell {'-- ' if line.startswith('-') else ''}{shlex.quote(line)}"

def tab_of(rows, ident):
    """The tab of the row that names `ident` by any of its identifiers, when an agent runs there, else None."""
    for row in rows:
        if isinstance(row, dict) and ident in (row.get(k) for k in IDS) and isinstance(row.get("tab_id"), str):
            return (row["tab_id"] or None) if living(row) else None
    return None

def found_list(reply, key):
    for one in (reply, reply.get("result") if isinstance(reply, dict) else None):
        if isinstance(one, dict) and isinstance(one.get(key), list):
            return one[key]
    return []

# The edges.
class Herdr:
    """herdr from PATH, in the CEO's own session when its fleet entry names one, the caller's herdr marks dropped then."""
    def __init__(self, program, session):
        self.program, self.session = program, session
        self.env = {k: v for k, v in os.environ.items() if not (session and k in HERDR_ENV)}

    def call(self, *args):
        """(exit, the parsed reply or {})."""
        argv = [self.program, *(["--session", self.session] if self.session else []), *args]
        try:
            done = subprocess.run(argv, env=self.env, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                  timeout=60)
        except (OSError, subprocess.TimeoutExpired) as err:
            raise Refused(f"herdr {' '.join(args[:2])} could not run: {err}") from None
        try:
            reply = json.loads(done.stdout) if done.stdout.strip() else {}
        except ValueError:
            reply = {}
        return done.returncode, reply, done.stderr.strip()

def ceo_tab(herdr, pane):
    """The tab of the CEO's pane when herdr shows its agent alive there, else None. The fleet entry may name that pane by
    its pane ID, its terminal ID or its agent's name: herdr is asked for it directly, then its panes and agents are
    searched. A pane whose CEO has exited back to the shell is no living CEO, so the agent gets a tab of its own."""
    if not isinstance(pane, str) or not pane:
        return None
    for ask in ("pane", "agent"):
        code, reply, _ = herdr.call(ask, "get", pane)
        if code == 0 and (tab := living_tab(reply)):
            return tab
    for ask in ("pane", "agent"):
        code, reply, _ = herdr.call(ask, "list")
        if code == 0 and (tab := tab_of(found_list(reply, f"{ask}s"), pane)):
            return tab
    return None

def new_tab(herdr, workspace, name, scratch):
    """A new tab labelled with the agent's name, in `workspace` or else the session's focused one; (tab, why not)."""
    if not workspace:
        code, reply, _ = herdr.call("workspace", "list")
        workspace = focused(reply) if code == 0 else None
    code, reply, err = herdr.call("tab", "create", *(["--workspace", workspace] if workspace else []), "--cwd",
                                  str(scratch), "--label", name, "--no-focus")
    if code or not (tab := found(reply, "tab_id")):
        return None, f"herdr made no tab for the agent (exit {code}{': ' + err if err else ''})"
    return tab, ""

def place(program, entry, name, scratch):
    """(herdr, tab): the living CEO's tab in its session; else a tab of its own in the CEO's session, or, when that
    session is stopped or makes no tab, in the caller's own session and its focused workspace."""
    session = entry.get("session") if isinstance(entry.get("session"), str) and entry.get("session") else None
    ceo = Herdr(program, session)
    if tab := ceo_tab(ceo, entry.get("pane")):
        return ceo, tab
    scratch.mkdir(parents=True, exist_ok=True)
    workspace = entry.get("workspace") if isinstance(entry.get("workspace"), str) else None
    why = ""
    for herdr, where in ((ceo, workspace), *([(Herdr(program, None), None)] if session else [])):
        tab, why = new_tab(herdr, where, name, scratch)
        if tab:
            return herdr, tab
    raise Refused(why)

def agent(repo, trade, words):
    """The command: refuse what cannot open cleanly, then open the agent's pane and record it; the exit."""
    line = " ".join(words)
    if not trade.strip() or not line.strip():
        raise Refused("a visible agent needs a trade and a line of the owner's: ceo.py agent --trade \"<trade>\" <words>")
    entry = own_entry(repo) or {}
    project, name = names(trade, entry, repo)
    if not name:
        raise Refused(f"the trade {trade!r} gives no name: use letters or digits")
    program = shutil.which("herdr")
    if not program:
        raise Refused("herdr is not on PATH, so no visible pane can open; a headless run can take the work instead:\n"
                      f"{headless(line)}\n")
    scratch = home() / "staff" / project / name
    if not apart(scratch, repo):
        raise Refused(f"the agent's folder {scratch} and the repository {repo} lie one inside the other: set CEO_HOME "
                      "outside the repository")
    if not (claude := shutil.which("claude")):
        raise Refused("claude is not on PATH, so the agent has nothing to start")
    herdr, tab = place(program, entry, name, scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    who = f"{project}-{name}"
    config = os.environ.get("CLAUDE_CONFIG_DIR") or ""
    code, reply, err = herdr.call(*start_argv(who, tab, scratch, str(Path.home()), config, claude,
                                              prompt(trade, line, scratch)))
    if code or not (pane := found(reply, "pane_id")):
        raise Refused(f"herdr did not start the agent {who} (exit {code}{': ' + err if err else ', no pane named'})")
    said = f"agent {who} opened in herdr pane {pane}, working in {scratch}"
    (repo / ".ceo").mkdir(exist_ok=True)
    event(repo, "agent", who, said)
    print(f"ceo: {said}.")
    return 0
