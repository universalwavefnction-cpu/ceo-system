# CEO kernel: the reference
`ceo.py` (stdlib Python): filing, worktree build/order test, fresh PR review, merge to `main`. Models read `$CEO_HOME/OWNER.md`
first (default `~/.ceo`, auto-made). `./gate.sh`: `test_*.py` 8 at once (`CEO_GATE_JOBS`), stub model/GitHub; logged-in `gh`:
`ceo-kernel-door-test`. Order: `# Title`, `## Goal`, `## Done when` (one fenced `bash` block, red before/green
after), `## Not asked`. Filed in `orders/`, it runs; a sibling `.cut` stops it; writers: owner, bug door (owner/night bugs), or the
CEO for rounds/revisions under `OWNER.md`. Families share a number or `REPLACES:`; that chain outranks `ROUND:`; a round filed
after a cut starts too. `ceo.py idea "<words>"` appends verbatim to `IDEAS.md`, commits `Idea <n>` on main, pushes with an origin,
and prints `<n>`. `ceo.py session` opens the owner's session (`ceo.toml`'s `session`, default `claude`) in the repo root with
`SESSION.md` as `--append-system-prompt`. `ceo.py bug "<words>" [--attach <file>]...` commits `bugs/<n>.md` and files
`orders/<N>-bug-<n>-reproduce.md`, quoting words and attachments as data; a matching open bug gets them instead (first error line,
else words). When `bugs/<n>/repro.sh` merges, failing on main for the reported reason, the tick files a fix order, done when it
passes untouched; otherwise a `waiting` row asks for drop or detail (`routines/bug-*.md`). `ceo.py answer <slug> <choice>
[--comment "<text>"]` answers waiting rows. Ears: `ears/hermes.sh`, `ears/telegram-line.py`. Plans (`plans/<name>.md`): `# Title`,
optional `at once <n>` (default `ceo.toml`'s `at_once`, else 4), and `- orders/<NNN>-<slug>.md` lines with optional `after <NNN>[,
<NNN>]` (earlier, or in a filed plan) and ` — <sentence>`. An unfiled order or plan is a draft in `drafts/`, never read; filing, a
commit moving it into `orders/` or `plans/`, alone starts work; a plan is read as it stands each pass, an edited line counts from
the next, prose never. Plans start within their limit once predecessors/replacement rounds merge; rounds keep slots/predecessors.
Newest-round cuts block descendants; `STATUS.md` shows `## Plans` with sentences/states (a line with no file in `orders/` or an
invalid order in Needs attention); rows keep each file's state. For `herdr ceo <project>`, in your shell, `<kernel>` this kernel's
folder: `herdr() { if [ "$1" = ceo ]; then shift; python3 "<kernel>/ceo.py" open "$@"; else command herdr "$@"; fi; }`.
## The tick, always on: `ceo.py tick [--every <s>] [--worker|--reviewer "<cmd>"] [--timeout <s>]`; due staff at `next`, in turn
Each pass (once or every `--every` seconds): daily sweep, recovery, answers, reviews, door, pull, bugs, then each eligible order
(filed, valid, latest, not cut/finished/run, `after` merged, under `round_cap` (3, `ceo.toml`), ≤3 joins, no waiting row):
plans' starts, then the rest, oldest filed first; each starts or keeps why in `.ceo/ready/<slug>.json` (`since`, its first eligible
pass, clocks stalls), two unstarted passes make a Needs attention line, a bell. Orders use fetched origin/main despite local edits,
else the folder; `STATUS.md` names the source. Work uses separate sessions and `.ceo/tick.log`; floors gate each start; a second
tick refuses. `STATUS.md` records each pass: `Last tick: <time>`, `Health:` (login, retries today), `Free:` (disk, RAM), and `##
Running now` (agents). `ceo.py keep` writes an unloaded tick agent and a 2-minute `ceo.py heartbeat [--service NAME]` job:
`~/Library/LaunchAgents/ceo.<repo>-<path-hash>.plist` or `systemd --user`'s `ceo-<repo>-<path-hash>.service` (and heartbeat),
keyed by path; prints load commands; `--remove` deletes it. After `stall_minutes` (45) idle, a latest round stalls unless at work,
waiting/finished/at the door: `.ceo/stalls/<slug>.json`, `stalled` event, Needs attention line; `moving` clears on progress (healed
floors/API retries count). Merged, hand-landed or picked families finish; a latest cut finishes unless an earlier uncut review can
merge. One CEO decides at a time; stdout becomes `DECISION.json` and `decisions.md` on main. Models start clean: claude(-auto) uses
`--setting-sources project` (CLIs: `isolation.<program>` in `ceo.toml`), without `ANTHROPIC_BASE_URL`, `_AUTH_TOKEN` or `_API_KEY`
unless `keep_env` names them; agents inherit `PATH`, `CEO_HOME` and `keep`'s environment. API errors mean `retry` next pass, thrice
daily, then `blocked`: the CLI's last result says `terminal_reason` `api_error`, or any exit in the first minute
without an answer: a worker's commit or change (uncommitted work is `failed`, a stated limit), a reviewer's `REVIEW.json`. Login
probes take one turn in one empty temp folder, trusted ten minutes: worker each pass, others before starting. A run's or review's
answer as fresh stands in for its command's, except in a pass starting no agent. Only a probe clears a failure of its program.
Before `run`/`review`, `ceo.toml` floors: `disk_floor_gb` (20 GB, repo volume), `ram_floor_gb` (4 GB), `quota_floor_pct` (5% vendor
quota, printed by `quota_cmd.<vendor>`; `claude` unless `vendor.<program>` differs). Refusal creates nothing (exit 2); next pass
retries. `ceo.py sweep [--dry-run]` removes what two days left unchanged: worktrees, branches (`order/<slug>`, `-cut-<n>`, old
spins) and `.ceo/` `runs`, `review`, `waiting` and locks of an order cut (a bug's drop is its `.cut`) or merged, pulled and shown
in `STATUS.md`, leaving `.ceo/swept/<slug>`, never to run again; `.ceo/interrupted/*` and `.ceo/night/*`; the simple globs of
`sweep.txt` (`~` too; NUL bytes and `**` loops unguarded; no pattern of the repository's or home's path), never the repository, a
folder holding it, home, `.git` or `.ceo`; at once, other `__pycache__`. Nothing alive goes; a dirty worktree stays, in `Sweep:
<time>, freed <n> GB` atop `STATUS.md`. During `ceo.toml`'s `night` (`"02:00-06:00"` local; `""` leaves only the pass of `cleaner`,
same default, over `LESSONS.md`, `""` for none), the tick starts `ceo.py night [--model "<cmd>"] [--timeout|--max-findings <n>]`:
`test_cmd` (default `./gate.sh`) in a fresh clone, then a read-only worker given `routines/night.md` and what was declined
(`routines/night-declined.md`); the three worst findings failing in a clean clone, none declined or open as a bug or night order,
go to the bug door; one it cannot reproduce closes. Ideas go to `IDEAS.md`, all to `routines/night-<date>.md`, linked atop
`STATUS.md`; pushed then or by the next tick. `tools/bootstrap-host.sh <ssh-host>`, from the owner's, readies another host's tick
to merge one scratch order, its proof, or names the login to make. Sundays, 09:00-20:59 local, the kernel's tick starts `ceo.py
week --day <Sunday> [--model "<cmd>"]`: the week's bars, waste and three changes by `routines/week.md`, then
`results/week-<Sunday>.md` on main. macOS: the tick holds awake, on battery only from idle sleep. `--checker` is ignored.
## The owner sees `ceo.py status [--json]`; the book: `ceo.py say <words>`, `need <kind> <words>`, the scribe `[staff.scribe]`
`.ceo/events.jsonl`: work, login, stall, recovery, plus `cut` on `.cut`; `status`: rows/unreadable count; `--json`: rows
(state/sentence), live agents without model names. `run`/`tick` register in `$CEO_HOME/projects.txt`; trailing CR in projects joins
the next repo, and shell ears miss both. `ceo.py proof <intent> '#<key>' '<cmd>'` runs on clean main; closing awaits proof lines.
Book rows: `book.jsonl` on main (`ceo.py pin --where <at> <words>`/`--take`); `ceo.py serves --declare <order>=finishes|part` words
a root once. `ceo.py drop intents/<name>.md --word delete` cuts its open orders, closes it and its needs, tags unmerged;
`--project <name>` drops all: intents, jobs here (not `live_jobs`), fleet entry, board file to `$CEO_HOME/backups/`; `restore`
## `ceo.py tell [--thread <id>] [--timeout <s>] <words>`: living chat or a fresh run, `.ceo/tell/<id>.json`; `init`, `staff`
`init [<path>]` commits `VISION.md` (if none), `orders/README.md`, `ceo.toml`, ignores `.ceo/`, registers, warns on `CLAUDE.md`,
`AGENTS.md`. Staff (`[staff.<name>]`): `staff [--json]`/`run`; `fact`: missed/2x; `architect` drafts. `staff dismiss <name>` lets
go, alone lists; `staff assign <name>` brings back, with `--trade <words> --brief routines/publisher.md` adds a publisher, with
`…/client-finder.md` a client finder; approved: `.ceo/press/<key>/` (`said`). An `act = "<cmd>"` makes work wait: `press: <what>`:
`tools/reach.py piece <ceo> <key>` reads; `press … yes|no|back [-- <line>]` signs by `$CEO_HOME/press.key`, checked by `press.pub`;
a yes acts once, on what he saw; cut off: `not known`, no rerun. Unproven: none swaps `press.pub`, acts, reads the key.
## One run: `ceo.py run orders/<n>-<name>.md [--worker "<command>"] [--timeout <seconds>]`
A malformed order creates nothing (exit 2); a valid one gets `.ceo/wt/<slug>`, branch `order/<slug>`, from last-seen `origin/main`
(else `HEAD`); done-when must fail before the worker reads the order on stdin, logging to `.ceo/runs/<slug>/worker.log`; a phase's
end, 1800 s or SIGTERM stops group/descendants (Linux: detached too). Failed checks (recovery too) rerun once below CPU-count
one-minute load or after `recheck_wait` (300 s); `done_when_runs` keeps exits and last 40 output lines; `result.json` says `done`
(0; branch pushed, PR opened as `pr`), `failed` (1; both checks failed), or `blocked`/`retry` (2); interrupted run/review leave no
result (exit 2, or 143 at once) for recovery: passing work becomes `done` (`recovered: true`), else all changes, untracked too, are
`wip: cut off <time>` on `order/<slug>-cut-<n>` (two if HEAD and branch diverge), before removal; the record goes to
`.ceo/interrupted/<slug>-<time>/`, and the next run tells its worker, `resumed_from` the newest kept branch. Limit: a cut while
recovery removes the worktree can miss a file of an older cut branch. `## Mocks` or `## Spins` is refused; `## Worker` overrides
`--worker`, under its vendor's floors (`orders/README.md`). `ceo.toml`'s `reviewers.<worker name>` overrides `--reviewer`, then
`reviewers.<vendor>`, then Sol. Same-vendor pairs are refused unless `same_vendor_review = true`. `result.json`/`started`:
`worker`; `built_by`: `CEO_BUILT_BY`/init. `ceo.toml` `worker` replaces `claude(-auto) -p`; HARNESSES.md.
## Review and door (retries: usage limits on login recovery, other API blocks next day, replay-sandbox faults once it starts)
    python3 ceo.py review <order.md> [--reviewer "<cmd>"] [--timeout <s>]    python3 ceo.py door [--timeout <s>]
A first run adding over 300 lines is refused unread (`adds <n> lines: split it`); tests, a `Cargo.lock`, Markdown, records and data
`ceo.toml` names, `[review]` `uncounted = ["data/lists/*.json"]` (`*` in one folder, `**` across), do not count. Fresh reviewer
(default worker): order/finished commit in own clone; `REVIEW.json`: summary, findings (claim, rule, command nonzero while true),
counted only on clean-clone failure within Goal/Done when; other faults are summary ideas. `review.json`: `survives` if none
counts, else `fails`; `blocked` if no readable answer or replay times out. `posted`: PR verdict: approve, request changes or
comment. One door/repo merges oldest `survives` first, serially; `fails`/`blocked` never merge. Server PR: merged clears; closed
needs attention. A clean clone joins main and riders, runs done-when (`CEO_ORDER_BASE`) and `./gate.sh` within `door_timeout` s
(`ceo.toml`, 1800; ≤`--timeout`). At `$CEO_HOME/suite.lock`, longest-waiting door next, nights last. Atomic push to main and PR
branch leases both; main moved by `RECORDS`: 3 re-pushes, else retest. A PR branch moved past review or door join needs attention.
`result.json`: `merged`; worktree, branches go. Failed check retries once, no worker/review alive; `door_failures` logs `cause`,
`evidence`: `done-when` (line, step, 20 lines), `gate-test` (ids), `gate-rule`. `code-lines.txt` caps main's code: more is refused
(bug fixes +40; `Raises:`), less lowers it. A 2nd sets `review.json` `fails` (`door`: both, log end) for `routines/door-fix.md`.
HUP/INT/KILL/TERM is no failure: `door_signals` keeps `signal` (name, 20 lines) per piece, retaken whole, workers alive or not; 3
in a row on a head need attention, decidable now. CEO merge failure (`door_refusal`) or conflict (`conflicts`) gets `attention`;
PR/worktree stay. After merge, tick pulls fetched `origin/main` `--ff-only` into clean `main` (bar `STATUS.md`, `.ceo/`); else
`STATUS.md` says `main is N behind origin`; Ctrl-C/SIGTERM waits. Worktrees/copies omit `checkout.exclude`.
