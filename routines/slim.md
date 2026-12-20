# Slim top-level Python code to at most <limit> lines

Serves: <serves>

## Goal
Top-level non-test `*.py` code reached <lines> lines (<over> over `code_limit` of <limit>) after merge <merge>.
Bring the top-level non-test `*.py` line count to at most <limit> lines by removing dead code, unused helpers,
obsolete paths, or redundant duplication — never by reformatting, joining lines with semicolons, collapsing blocks,
or moving maintained code into `test_*.py`, `ears/`, or `tools/`. Keep every existing test passing and every file
within its per-file byte cap.

Reviewer: verify that the reduction comes from removing dead or redundant code rather than reformatting, joining lines,
or hiding code in tests or subfolders, and that no test was weakened or skipped.
<worker>
## Done when
```bash
set -euo pipefail
python3 -B -c '
import stat, sys
from pathlib import Path
lines = sum(p.read_bytes().count(b"\n") for p in Path(".").iterdir()
            if p.name.endswith(".py") and not p.name.startswith("test_") and stat.S_ISREG(p.lstat().st_mode))
if lines > <limit>:
    print(f"top-level code is {lines} lines, over <limit>", file=sys.stderr)
    sys.exit(1)
print(f"top-level code is {lines} lines (<= <limit>)")
'
test -z "$(git status --porcelain)"
```

## Not asked
Changing `code_limit` in `ceo.toml`, reformatting or joining lines to beat the count, moving top-level code into
`test_*.py` or subfolders, weakening or skipping tests, any live act.
