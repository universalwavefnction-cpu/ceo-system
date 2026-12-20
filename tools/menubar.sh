#!/usr/bin/env bash
# The menu bar's plugin (app/menubar/build.30s.py), put where SwiftBar runs it: build.30s.py in the swiftbar folder of
# the CEO home, which the kernel's own ceo_base.home() names ($CEO_HOME, else ~/.ceo). From the kernel's folder:
#
#     tools/menubar.sh
#
# The folder is made when missing. The plugin is copied from this tree to a hidden temporary file in that folder, which
# SwiftBar does not run, made executable, and renamed over the old one in one step, so SwiftBar never runs half a
# plugin. Any older rulebook or panel drawing beside it is removed. It prints the plugin's path. tools/app.sh runs this
# after its build, so the app and its menu bar come from one commit.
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
staged=$(mktemp "$folder/.build.30s.py.XXXXXX")
trap 'rm -f "$staged"' EXIT
cp "$root/app/menubar/build.30s.py" "$staged"
chmod 755 "$staged"
mv -f "$staged" "$folder/build.30s.py"
rm -f "$folder/.model.mjs" "$folder/.panel.py"
echo "$folder/build.30s.py"
