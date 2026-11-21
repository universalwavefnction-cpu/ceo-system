#!/usr/bin/env bash
# The thumbs gate (tools/thumbs_gate.py), put into Claude's user settings as a UserPromptSubmit hook, or taken out with
# --undo. Run by hand on the owner's word, from the kernel's folder:
#
#     tools/thumbs-gate.sh [--undo]
#
# The kernel itself never writes Claude's folder (ceo_base.claude_home()); this installer, which only the owner runs,
# is the one exception. The file is $CLAUDE_CONFIG_DIR/settings.json, else ~/.claude/settings.json, through a link,
# {} when missing. Run twice, under any python3, it leaves one hook; --undo takes out every hook that runs this
# kernel's tools/thumbs_gate.py and a group it empties, nothing else.
# A copy of the file as it was stays beside it, named with the time; the new one is written whole, a hidden temporary
# file in that folder renamed over it with the old file's mode. It prints the file's path.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd -P)
exec python3 -B - "$root" "$@" <<'PY'
import json, os, shlex, shutil, sys, tempfile, time
from pathlib import Path
root, undo = sys.argv[1], sys.argv[2:] == ["--undo"]
if sys.argv[2:] not in ([], ["--undo"]):
    sys.exit("usage: tools/thumbs-gate.sh [--undo]")
python = os.path.abspath(sys.executable)
gate = root + "/tools/thumbs_gate.py"
command = f"{shlex.quote(python)} {shlex.quote(gate)}"
path = (Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser() / "settings.json").resolve()
found = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
groups = (found.get("hooks") or {}).get("UserPromptSubmit") or []
def mine(hook):  # this kernel's gate under any python3: a python, then its script, and no other word
    try:
        words = shlex.split(hook.get("command") or "") if isinstance(hook, dict) else []
    except ValueError:
        return False
    return len(words) == 2 and words[1] == gate and os.path.basename(words[0]).lower().startswith("python")
kept = []
for group in groups:
    hooks = group.get("hooks") if isinstance(group, dict) else None
    if isinstance(hooks, list) and any(mine(hook) for hook in hooks):
        group = dict(group, hooks=[hook for hook in hooks if not mine(hook)])
        if not group["hooks"]:
            continue
    kept.append(group)
if not undo:
    kept.append({"matcher": "*", "hooks": [{"type": "command", "command": command, "timeout": 5}]})
if kept:
    found.setdefault("hooks", {})["UserPromptSubmit"] = kept
elif groups:  # only this hook was there: its key goes, and a hooks object it empties
    del found["hooks"]["UserPromptSubmit"]
    if not found["hooks"]:
        del found["hooks"]
path.parent.mkdir(parents=True, exist_ok=True)
mode = 0o600
if path.exists():
    mode = path.stat().st_mode & 0o7777
    copy, n = path.with_name(f"{path.name}.{time.strftime('%Y%m%d-%H%M%S')}.bak"), 1
    while copy.exists():  # a second run in the same second keeps the first copy
        copy, n = copy.with_name(f"{path.name}.{time.strftime('%Y%m%d-%H%M%S')}.{n}.bak"), n + 1
    shutil.copy2(path, copy)
handle, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
try:
    with open(handle, "w", encoding="utf-8") as out:
        json.dump(found, out, indent=2)
        out.write("\n")
    os.chmod(tmp, mode)
    os.replace(tmp, path)
except BaseException:
    os.unlink(tmp)
    raise
print(path)
PY
