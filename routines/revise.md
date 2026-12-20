# <title>, revised: its last review's findings fixed

ORDER: <number>
ROUND: 1
Revises: <order>

## Goal
The owner wants the outcome of `<first>`. Its last round, `<order>`, ended done at head <head>, and a fresh reviewer
found these problems in it. Each is a claim with a shell command that exits non-zero while the claim is true, and each
command failed when the kernel replayed it on that head:
<findings>

Do this, in order:
1. Run `git merge --no-edit <head>`. It is that run's branch head in this repository.
2. Fix every finding above at the rule it breaks, not only in the case its command tries, so that its command exits 0
   from the root of a clean checkout, and keep the outcome of `<first>` whole: skip, remove or weaken no test, and
   change nothing only to make a command pass.
3. For each finding, write a second test of the same family as its command, another case that its rule covers: add it
   to the project's tests and make it pass.
4. Commit with explicit paths, and end with `git status --porcelain` printing nothing.

The work itself is `<first>`'s, which that run followed: read it for what the work is. Reviewer: the review before
this one read the work at <head> as `<order>` asks; check that each finding above is fixed and that what this revision
changed since <head> breaks nothing.
<worker>
## Done when
```bash
git merge-base --is-ancestor <head> HEAD || { echo "the run's head <head> is not merged into this head"; exit 1; }
<checks>
<block>
```

## Not asked
Anything beyond the findings above and the outcome of `<first>`. Restarting any tick, LaunchAgent or systemd unit. Going live.
