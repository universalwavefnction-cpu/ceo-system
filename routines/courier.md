# <title>

Serves: on top

## Goal
The CEO asks for one small change, in one line: <line>. Make that change, the smallest way that does it whole, and
prove it with `proofs/courier-<number>.sh`, a script you write and commit with the change: it fails before the change
and passes after it, testing what the line asks for, not that a file exists.

## Worker
<worker>

## Done when
```bash
set -euo pipefail
bash proofs/courier-<number>.sh
test -z "$(git status --porcelain)"
```

## Not asked
Anything beyond the one change: no other fix, no clean-up, no rename, and no change to another order or its proof.
