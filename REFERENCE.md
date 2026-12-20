# CEO kernel: the reference
`ceo.py` (stdlib Python): filing, worktree build/order test, fresh PR review, merge to `main`. Models read `$CEO_HOME/OWNER.md`
first (default `~/.ceo`, auto-made). `./gate.sh`: `test_*.py` 8 at once (`CEO_GATE_JOBS`), real git/procs/files, stub model/GitHub;
logged-in `gh`: `ceo-kernel-door-test`; cap 6,500 lines. Order: `# Title`, `## Goal`, `## Done when` (one fenced `bash` block, red
before/green after), `## Not asked`. Filed in `orders/`, it runs; a sibling `.cut` stops it; writers: owner, bug door (owner/night
bugs), or the CEO for rounds/revisions under `OWNER.md`. Families share a number or `REPLACES:`; that chain outranks `ROUND:`;
a round filed after a cut starts too. `ceo.py idea "<words>"` appends verbatim to `IDEAS.md`, commits `Idea <n>` on main, pushes
with an origin, and prints `<n>`. `ceo.py session` opens the owner's session (`ceo.toml`'s `session`, default `claude`) in the repo
root with `SESSION.md` as `--append-system-prompt` for ideas, to-dos, pushback and wider thinking. `ceo.py bug "<words>" [--attach
<file>]...` commits `bugs/<n>.md` and files `orders/<N>-bug-<n>-reproduce.md`, quoting words and attachments as data; matching open
bugs receive them instead (first error line, else words). When `bugs/<n>/repro.sh` merges, failing on main for the reported reason,
the tick files a fix order, done when it passes untouched; otherwise a `waiting` row asks for drop or detail (`routines/bug-*.md`).
`ceo.py answer <slug> <choice> [--comment "<text>"]` answers waiting rows. Ears in `ears/`: `hermes.sh`, `telegram-line.py` (see
headers). Plans (`plans/<name>.md`): `# Title`, optional `at once <n>` (default `at_once` in `ceo.toml`, 4 when absent), and
`- orders/<NNN>-<slug>.md` lines with optional `after <NNN>[, <NNN>]` (earlier, or in another filed plan) and ` — <sentence>`. An
unfiled order or plan is a draft in `drafts/orders/` or `drafts/plans/`, which the kernel never reads; filing, a commit moving it
into `orders/` or `plans/`, alone starts work; a plan is read as it stands each pass, an edited line counts from the next, prose
never. Plans start within their limit once predecessors/replacement rounds merge; rounds keep slots/predecessors. Newest-round
cuts block descendants; `STATUS.md` shows `## Plans` with sentences/states (a line naming no file in `orders/` or an invalid order
in Needs attention); rows keep each file's state. For `herdr ceo <project>`, set `<kernel>` to this kernel's folder in your shell:
`herdr() { if [ "$1" = ceo ]; then shift; python3 "<kernel>/ceo.py" open "$@"; else command herdr "$@"; fi; }`.
## The tick (always on; macOS: holds awake, preventing only idle sleep on battery) starts due staff at `next`, one at a time
    python3 ceo.py tick [--every <s>] [--worker|--reviewer "<cmd>"] [--timeout <s>]    (--checker "<cmd>" is accepted and ignored)
Each pass (once or every `--every` seconds): daily sweep, recovery, answers, reviews, door, pull, bugs, then each eligible order
(filed, valid, latest, not cut/finished/run, `after` merged, under `round_cap` (3, `ceo.toml`), ≤3 joins, no waiting row):
plans' starts, then the rest, oldest filed first; each starts or keeps why in `.ceo/ready/<slug>.json` (`since`, its first eligible
pass, clocks stalls), two unstarted passes make a Needs attention line, a bell. Orders use fetched origin/main despite local edits,
else the folder; `STATUS.md` names the source. Work uses separate sessions and `.ceo/tick.log`; floors gate each start; a second
tick refuses. `STATUS.md` records each pass: `Last tick: <time>`, `Health:` (login, retries today), `Free:` (disk, RAM), and `##
Running now` (agents). `ceo.py keep` writes an unloaded tick agent and a 2-minute `ceo.py heartbeat [--service NAME]` job:
`~/Library/LaunchAgents/ceo.<repo>-<path-hash>.plist` or `systemd --user`'s `ceo-<repo>-<path-hash>.service` (and heartbeat),
keyed by path; prints load commands; `--remove` deletes it. After `stall_minutes` (45) idle, a latest round stalls unless at work,
waiting/finished: `.ceo/stalls/<slug>.json`, a `stalled` event and Needs attention line; `moving` clears it on progress (healed
floors/API retries count). Merged, hand-landed or picked families finish; a latest cut finishes unless an earlier uncut review can
merge. One CEO decides at a time; stdout becomes `DECISION.json` and `decisions.md` on main. Models start clean: claude(-auto) uses
`--setting-sources project` (CLIs: `isolation.<program>` in `ceo.toml`), without `ANTHROPIC_BASE_URL`, `_AUTH_TOKEN` or `_API_KEY`
unless `keep_env` names them; agents inherit `PATH`, `CEO_HOME` and `keep`'s environment. API errors mean `retry` next pass, thrice
daily, then `blocked`: the CLI's last result says `terminal_reason` `api_error`, or any exit in the first minute
without an answer: a worker's commit or change (uncommitted work is `failed`, a stated limit), a reviewer's `REVIEW.json`. Login
probes take one turn in one empty temp folder, trusted ten minutes: worker each pass, others before starting. A run's or review's
answer as fresh stands in for its command's, except in a pass starting no agent. Only a probe clears a failure of its program.
Before `run`/`review`, `ceo.toml` floors require `disk_floor_gb` (20 GB, repo volume), `ram_floor_gb` (4 GB), and `quota_floor_pct`
(5% vendor quota, printed by `quota_cmd.<vendor>`; `claude` unless `vendor.<program>` says otherwise). Refusal creates nothing,
prints floor and numbers, exits 2; next pass retries. `ceo.py sweep [--dry-run]` (lists on dry run) removes all unchanged for two
days: the worktrees, branches (`order/<slug>`, `-cut-<n>`, old spins) and `.ceo/` `runs`, `review`, `waiting` and locks of an
order cut (a bug's drop is its `.cut`) or merged, pulled and shown in `STATUS.md`, leaving `.ceo/swept/<slug>` so it never runs
again; `.ceo/interrupted/*` and `.ceo/night/*`; the simple globs of `sweep.txt` (`~` too; NUL bytes and `**` loops unguarded; no
pattern of the repository's or home's path), never the repository, a folder holding it, home, `.git` or `.ceo`; at once, every
other `__pycache__`. Nothing alive goes; a dirty worktree stays, named in `Sweep: <time>, freed <n> GB` atop `STATUS.md`. During
`ceo.toml`'s `night` (`"02:00-06:00"` local; `""` leaves only the cleaner's pass of `LESSONS.md`, in `cleaner`'s window, same
default, `""` for none), the tick starts `ceo.py night [--model "<cmd>"] [--timeout|--max-findings <n>]`: `test_cmd` (default
`./gate.sh`) in a fresh clone, then a read-only worker given `routines/night.md`, the project and what was declined
(`routines/night-declined.md`); the three most harmful findings failing in a clean clone, none declined or still open as a bug or
night order, go to the bug door unasked; one it cannot reproduce closes. Ideas go to `IDEAS.md`, all to `routines/night-<date>.md`,
linked atop `STATUS.md`; recorded here first, then pushed, or by the next tick. Elsewhere, `tools/bootstrap-host.sh <ssh-host>`,
from the owner's, readies its tick to merge one scratch order or names the login to make; its merged pull request is the proof.
Sundays, 09:00 to 20:59 local, the kernel's own tick starts `ceo.py week --day <Sunday> [--model "<cmd>"]`: the week's bars, waste
and thumbs-down notes, grouped with three changes by `routines/week.md`; next, `results/week-<Sunday>.md` on main.
## The owner sees `ceo.py status [--json]`; the book: `ceo.py say <words>`, `need <kind> <words>`, the scribe `[staff.scribe]`
`.ceo/events.jsonl`: work, login, stall, recovery, plus `cut` on `.cut`; `status`: rows/unreadable count; `--json`: rows
(state/sentence), live agents without model names. `run`/`tick` register in `$CEO_HOME/projects.txt`; trailing CR in projects joins
the next repo, and shell ears miss both. `ceo.py proof intents/<name>.md '#<key>' passed|failed <how ...>` records proof.
Book rows: `book.jsonl` on main (`ceo.py pin --where <at> <words>`/`--take`); `ceo.py serves --declare <order>=finishes|part` words
a root once. `ceo.py drop intents/<name>.md --word delete` cuts its open orders, closes it and its needs, tags unmerged;
`--project <name>` drops all: intents, jobs here (not `live_jobs`), fleet entry, board file to `$CEO_HOME/backups/`; `restore`
## `ceo.py tell [--thread <id>] [--timeout <s>] <words>`: living chat or a fresh run, `.ceo/tell/<id>.json`; `ceo.py agent --trade`
herdr pane. `init [<path>]` commits `VISION.md` (if none), `orders/README.md`, `ceo.toml`, ignores `.ceo/`, registers, warns
on `CLAUDE.md`/`AGENTS.md`. `[staff.<name>]`: `staff [--json]`/`run <name> <words>`, `fact`: missed/2 failed; `order = true` files
## One run: `ceo.py run orders/<n>-<name>.md [--worker "<command>"] [--timeout <seconds>]`
Malformed orders create nothing (one sentence, exit 2); valid ones get `.ceo/wt/<slug>`, branch `order/<slug>`, from last-seen
`origin/main` (else `HEAD`); done-when must fail before the worker (default or `--worker`) reads the order on stdin, logging to
`.ceo/runs/<slug>/worker.log`; a phase's end, 1800 s or SIGTERM stops group/descendants (Linux: detached too). Failed checks
(recovery too) rerun once below CPU-count one-minute load or after `recheck_wait` (300 s); `done_when_runs` keeps exits and last 40
output lines in the result or interrupted record; `result.json` says `done` (0; branch pushed, PR opened as `pr`), `failed` (1;
both checks failed), or `blocked`/`retry` (2); interrupted run/review leave no result (exit 2, or 143 at once) for recovery:
passing work becomes `done` (`recovered: true`), else all changes, untracked too, become `wip: cut off <time>` on
`order/<slug>-cut-<n>` (two if HEAD and branch diverge), before removal; the record goes to `.ceo/interrupted/<slug>-<time>/`, and
the next run tells its worker, recording `resumed_from` as the newest kept branch. Limit: a cut during recovery's worktree removal
can resume without a file kept on an older cut branch. An order with `## Mocks` or `## Spins` is refused, and its `## Worker`
overrides `--worker`, under its vendor's floors (`orders/README.md`). `ceo.toml`'s `reviewers.<worker name>` overrides
`--reviewer`, then `reviewers.<vendor>`, then Sol. Same-vendor pairs are refused (exit 2) unless `same_vendor_review = true`.
`result.json`/`started`: `worker`; `built_by`: `CEO_BUILT_BY`/init. `ceo.toml` `worker` replaces `claude(-auto) -p`; HARNESSES.md.
## Review and door (retries: usage limits on login recovery, other API blocks next day, replay-sandbox faults once it starts)
    python3 ceo.py review <order.md> [--reviewer "<cmd>"] [--timeout <s>]    python3 ceo.py door [--timeout <s>]
A first run adding over 300 lines is refused unread (`adds <n> lines: split it`); tests, a `Cargo.lock`, Markdown, records and the
machine-made data `ceo.toml` names, `[review]` `uncounted = ["data/lists/*.json"]` (`*` in one folder, `**` across), do not count.
Fresh reviewer (default worker): order/finished commit in own clone; `REVIEW.json`: summary, findings (claim, rule, shell command
nonzero while true), counted only on clean-clone failure within Goal/Done when; other faults are summary ideas. `review.json`:
`survives` if none counts, else `fails`; `blocked` if no readable answer or replay times out. `posted`: PR verdict: approve,
request changes or comment. One door/repo merges oldest `survives` first, serially; `fails` and `blocked` never merge. Server PR:
merged clears; closed needs attention. A clean clone joins main and riders, runs done-when (`CEO_ORDER_BASE`) and `./gate.sh`, each
within `door_timeout` s (`ceo.toml`, 1800; ≤`--timeout`). An atomic push of the merge to main and the PR branch leases both; main
moved by `RECORDS` only: 3 re-pushes; else a retest. A PR branch moved past review or a door's join needs attention. `result.json`
records `merged`; worktree, branches go. A surviving review's failed check retries once, no worker/review alive; `door_failures`
records `cause`, `evidence`: `done-when` (line, step, 20 lines), `gate-test` (ids), `gate-rule`. A second makes `review.json`
`fails` (`door`: both, log end) for `routines/door-fix.md`. A check a HUP, INT, KILL or TERM ends is no failure: `door_signals`
keeps `signal` (name, 20 lines) per piece, retaken whole, workers alive or not; 3 in a row on a head need attention, decidable now.
A CEO merge's failure (`door_refusal`) or a conflict (`conflicts`) gets `attention` under `## Needs attention`; PR/worktree stay.
After a merge tick pulls fetched `origin/main` `--ff-only` into a clean owner's `main` (bar `STATUS.md`, `.ceo/`); else `STATUS.md`
says `main is N behind origin`; Ctrl-C/SIGTERM waits for the pull. Worktrees/copies omit `checkout.exclude`; git keeps them.
