#!/usr/bin/env bash
# The menu bar's plugin (app/menubar/build.30s.py) and the rulebook it runs (app/ui/model.js), put where SwiftBar runs
# them: build.30s.py and .model.mjs in the swiftbar folder of the CEO home, which the kernel's own ceo_base.home() names
# ($CEO_HOME, else ~/.ceo). From the kernel's folder:
#
#     tools/menubar.sh
#
# The folder is made when missing. Both are copied from this tree before either is placed, the rulebook first: each is
# a hidden temporary file in that folder, which SwiftBar does not run, renamed over the old one in one step, so SwiftBar
# never runs half a plugin. The plugin is made executable. It prints the plugin's path. tools/app.sh runs this after its
# build, so the app and its menu bar come from one commit.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
folder=$(python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import ceo_base; print(ceo_base.home() / "swiftbar")' "$root")
mkdir -p "$folder"
rules=$(mktemp "$folder/.model.mjs.XXXXXX") staged=$(mktemp "$folder/.build.30s.py.XXXXXX")
trap 'rm -f "$rules" "$staged"' EXIT
cp "$root/app/ui/model.js" "$rules"
cp "$root/app/menubar/build.30s.py" "$staged"
chmod 644 "$rules"
chmod 755 "$staged"
mv -f "$rules" "$folder/.model.mjs"
mv -f "$staged" "$folder/build.30s.py"
echo "$folder/build.30s.py"
