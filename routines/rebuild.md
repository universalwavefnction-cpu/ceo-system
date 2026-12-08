# <title>: round <round>, built again

ORDER: <number>
ROUND: <round>
REPLACES: <order>

## Goal
The owner wants the outcome of `<order>`. Its run was built on the approved work of `<parent>` at head
<carried>, and ended at head <head>; that work will not land, as `<parent>` was cut or merged without it. So
the run's head holds work that will never reach main.

Do this, in order:
1. Read `<order>` for what the work is, and build its outcome again on the base this round starts from. You may read
   the old head <head> (`git show`, `git diff`) for what was learned, but never merge it, cherry-pick it or reset to it.
2. Commit with explicit paths, and end with `git status --porcelain` printing nothing.

Reviewer: check the work as `<order>` asks, on this round's head, and that the old head <head> is not in its history.
<worker>
## Done when
```bash
if git merge-base --is-ancestor <head> HEAD 2>/dev/null; then echo "the old head <head> is merged into this head"; exit 1; fi
<block>
```

## Not asked
Anything beyond the outcome of `<order>`. Restarting any tick, LaunchAgent or systemd unit. Going live.
