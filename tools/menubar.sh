#!/usr/bin/env bash
# The menu bar's plugin (app/menubar/build.30s.py) and the rulebook it runs (app/ui/model.js), put where SwiftBar runs
# them: build.30s.py and .model.mjs in the swiftbar folder of the CEO home, which the kernel's own ceo_base.home() names
# ($CEO_HOME, else ~/.ceo), and the panel it draws (app/menubar/panel.py) beside them as .panel.py. From the kernel's folder:
#
#     tools/menubar.sh
#
# The folder is made when missing. All are copied from this tree before any is placed, the plugin last: each is
# a hidden temporary file in that folder, which SwiftBar does not run, renamed over the old one in one step, so SwiftBar
# never runs half a plugin. The plugin is made executable. It prints the plugin's path. tools/app.sh runs this after its
# build, so the app and its menu bar come from one commit.
#
# SwiftBar runs every other non-hidden file under that folder, at any depth, as a plugin, so stray bytecode or a backup
# copy can fill its run slots: .swiftbarignore there names them, and the folder's __pycache__ is removed.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
folder=$(python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import ceo_base; print(ceo_base.home() / "swiftbar")' "$root")
mkdir -p "$folder"
ignore=$folder/.swiftbarignore
# The owner's lines stay; an unfinished last one is ended first, so that no pattern joins it.
if [[ -s $ignore && $(tail -c 1 "$ignore" | wc -l) -eq 0 ]]; then echo >>"$ignore"; fi
for pattern in __pycache__ '__pycache__/*' '*.pyc' '*.bak' '*.bak-*' '*.orig' '*.tmp' '*~'; do
    LC_ALL=C grep -qxFs -e "$pattern" "$ignore" || echo "$pattern" >>"$ignore"
done
rm -rf "$folder/__pycache__"
rules=$(mktemp "$folder/.model.mjs.XXXXXX") staged=$(mktemp "$folder/.build.30s.py.XXXXXX")
drawing=$(mktemp "$folder/.panel.py.XXXXXX")
trap 'rm -f "$rules" "$drawing" "$staged"' EXIT
cp "$root/app/ui/model.js" "$rules"
cp "$root/app/menubar/panel.py" "$drawing"
cp "$root/app/menubar/build.30s.py" "$staged"
chmod 644 "$rules" "$drawing"
chmod 755 "$staged"
mv -f "$rules" "$folder/.model.mjs"
mv -f "$drawing" "$folder/.panel.py"
mv -f "$staged" "$folder/build.30s.py"
echo "$folder/build.30s.py"
