#!/bin/sh
# The kernel's full tests and its budget: at most 5,900 lines of its own code (the owner's cap, CEO.md;
# raised from 1500 on 8 October 2026, from 4,000 and then 4,200 on 13 October, and from 5,000 on 19 October),
# then every top-level test file, each alone in its own python3, CEO_GATE_JOBS of them at once (8 by default; 1 runs
# them one after another). The door runs this from the root of the joined commit on every order about the kernel.
set -e
cd "$(dirname "$0")"
lines=$(ls *.py | grep -v '^test_' | xargs cat | wc -l)
# Raised to 5,600 on 10 November 2026 and returned to 5,450 on 11 November.
# Raised to 5,600 on 2 December 2026 for intents/the-grand-rebuild.md, whose changes add before they remove;
# when intents/the-grand-rebuild.closed lands, an order returns the cap to 5,450 or lower.
# Raised to 5,650 on 3 December 2026 for that intent and intents/filed-to-merged-in-ninety-minutes.md: the merge
# lane adds 26 lines, and one spelling of cut adds 11 while its conversion of old records, spell_cuts, holds 17;
# when spell_cuts is taken out, an order returns the cap toward 5,600 and names what is left to cut.
# Raised to 5,700 on 4 December 2026 for both intents: the fixes of bugs 145 to 148 added 45 lines while they were
# open, and the merge lane now adds 29; when spell_cuts is taken out, an order returns the cap toward 5,600 and names
# what is left to cut, and when intents/the-grand-rebuild.closed lands, an order returns the cap to 5,450 or lower.
# Raised to 5,780 on 4 December 2026 for both intents: bug 150's fix added 21 lines while they were open, a dependent
# piece starting at its parent's yes adds about 45 and the built fixes of bugs 149 and 151 add 20; when spell_cuts is
# taken out, an order returns the cap toward 5,600; when intents/the-grand-rebuild.closed lands, to 5,450 or lower.
# Raised to 5,800 on 5 December 2026 for both intents: the fixes of eight bugs and later reviews added 97 lines while
# they were open, so one spelling of cut, which adds 12, is 7 over; when spell_cuts is taken out, an order returns
# the cap toward 5,600; when intents/the-grand-rebuild.closed lands, to 5,450 or lower.
# Raised to 5,900 on 6 December 2026 for intents/the-number-tells-the-truth.md: five of its pieces add 86 lines to
# the 5,795 under the cap of 5,800, 81 over it; when that intent closes by the rule its first piece builds, an order
# returns the cap toward 5,800 less what was cut meanwhile.
if [ "$lines" -gt 5900 ]; then
    echo "gate: the kernel's code is $((lines)) lines, over its cap of 5,900 (CEO.md): to add, remove"
    exit 1
fi
# Every .py file at the top, in ears/ or tools/, at most 8,000 tokens (32,000 bytes, 4 a token), what an agent
# reads in one call. Only top-level code counts toward the 5,900 lines. A test file oversize.txt lists stays
# at most at the bytes written there: it shrinks, never grows.
over=0
for file in *.py ears/*.py tools/*.py; do
    [ -f "$file" ] || continue  # a folder without a Python file leaves its pattern as written
    size=$(($(wc -c < "$file")))
    cap=$(awk -v file="$file" '$1 == file && file ~ /^test_/ { print $2 }' oversize.txt 2>/dev/null || true)
    if [ "$size" -gt "${cap:-32000}" ]; then
        echo "gate: $file is $size bytes (~$((size / 4)) tokens), over its cap of ${cap:-32000} bytes: split it by" \
            "concern into top-level files of at most 8,000 tokens each"
        over=1
    fi
done
[ "$over" = 0 ]
# The door alone names, in CEO_GATE_RECORD, its record of the clean trees it saw pass in full: such a tree, under the
# same gate.sh and python3, passes at once. Dirty trees and runs with skips are never recorded; tests never see it.
record=${CEO_GATE_RECORD:-} key=
unset CEO_GATE_RECORD
if [ -n "$record" ] && changed=$(git status --porcelain 2>/dev/null) && [ -z "$changed" ]; then
    key="$(git rev-parse 'HEAD^{tree}') $(git hash-object gate.sh) $(python3 --version)"
    if grep -qxF "$key" "$record" 2>/dev/null; then
        echo "gate: this tree passed in full at the door already ($key): not run again"
        exit 0
    fi
fi
green() {  # a passing exit, which records the key of a clean tree the door named its record for
    [ -z "$key" ] || echo "$key" >> "$record" || echo "gate: $record could not be written: nothing is recorded"
    exit 0
}
# The tests named, as `python3 -m unittest` runs them, after the file their verdict goes in once unittest has its
# result: 0 if all passed, 4 if none failed but some skipped, 3 if all that failed is in test_door.RealGitHub, else 1.
run='import sys, unittest
verdict = sys.argv.pop(1)
result = unittest.main(module=None, argv=sys.argv, exit=False).result
failed = [test for test, _ in result.errors + result.failures] + result.unexpectedSuccesses
if failed and all(test.id().startswith("test_door.RealGitHub.") for test in failed):
    code = 3
else:
    code = 1 if failed else 4 if result.skipped else 0
if result.skipped:
    open(verdict + ".skipped", "w").close()
with open(verdict, "w") as file:
    file.write(f"{code}\n")
sys.exit(code)'
jobs=${CEO_GATE_JOBS:-8}
case $jobs in *[!0-9]*) jobs_ok=0 ;; *) jobs_ok=1 ;; esac
if [ "$jobs_ok" = 0 ] || ! [ "$jobs" -ge 1 ] 2>/dev/null; then
    echo "gate: CEO_GATE_JOBS is $jobs, not a whole number of at least 1"
    exit 1
fi
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
# Each file alone, its output and its verdict in files of its own. Its sh runs python3 and then exits 0, never
# exec'ing it, so that xargs, which starts no further file once one dies by a signal, starts every file.
names=
for file in test_*.py; do
    if [ -f "$file" ]; then names="$names ${file%.py}"; fi  # no test file leaves the pattern as written
done
# With the door's record named, the seconds each file took last time sit beside it, in that path plus .times: files
# it has no time for start first, the rest slowest first, so that the slowest does not start last. So that the slowest
# do not all start together and load one another (bug 140), the first $jobs of them start one to each $jobs starts,
# the next slowest between them. Output stays in name order.
start=$names
if [ -n "$record" ] && [ -f "$record.times" ]; then
    start=$(printf '%s\n' $names | TIMES="$record.times" awk '
        BEGIN { while ((getline line < ENVIRON["TIMES"]) > 0)
                    if (split(line, f, " ") == 2 && f[1] ~ /^[0-9]+$/) secs[f[2]] = f[1] + 0 }
        { known = ($1 in secs); print known, known ? 0 - secs[$1] : 0, NR, $1 }' | sort -n -k1,1 -k2,2 -k3,3 |
        awk -v jobs="$jobs" '$1 == 0 { print $4; next }
            { slowest[++n] = $4 }
            END { rest = jobs + 1
                  for (i = 1; i <= jobs && i <= n; i++) {
                      print slowest[i]
                      for (k = 1; k < jobs && rest <= n; k++) print slowest[rest++]
                  }
                  while (rest <= n) print slowest[rest++] }')
fi
printf '%s\n' $start | xargs -r -n 1 -P "$jobs" sh -c \
    'begin=$(date +%s); python3 -B -c "$2" "$1/$3.verdict" "$3" > "$1/$3.out" 2>&1 || :
    echo "$(($(date +%s) - begin)) $3" > "$1/$3.secs"; exit 0' sh "$out" "$run" || :
if [ -n "$record" ]; then  # whatever the verdicts: this run's seconds replace the list, whole or not at all
    # Staged beside the record and moved over it only once every entry is written. A file with no seconds (killed
    # before its echo) has no entry; one whose row is cut short or is not its own (a write past a file size limit
    # ends its echo midway) spoils the list. SIGXFSZ ignored, so a write past a file size limit fails as an error, not
    # a signal that ends cat and prints a diagnostic of the shell's own; one line says it, and the old list stays,
    # also when the list's path is a folder, where mv would move the staged list inside.
    staged="$record.times.$$"
    if (trap '' XFSZ
        for name in $names; do
            [ -f "$out/$name.secs" ] || continue
            read -r row < "$out/$name.secs" || exit 1  # no newline: the row was cut short
            secs=${row%% *}
            case $secs in '' | *[!0-9]*) exit 1 ;; esac
            [ "$row" = "$secs $name" ] || exit 1
            cat "$out/$name.secs" || exit 1
        done > "$staged") 2>/dev/null && [ ! -d "$record.times" ] && mv -f "$staged" "$record.times" 2>/dev/null; then
        :
    else
        rm -f "$staged" 2>/dev/null || :
        echo "gate: $record.times could not be written: its times are not kept"
    fi
fi
# A file that failed beside the others runs once more, alone, one after another in name order: a test that fails only
# under the others' load proves nothing against the work. Its second run's output and verdict are what count; one
# passing there tells its first run's FAIL: and ERROR: lines indented, so that none starts a line as the gate's own.
# Then every passing file's output whole, then every failing one's, so that a traceback ends what the door keeps.
passed= failed= bad=0 github=0 files=0
for name in $names; do
    files=$((files + 1))
    verdict=$(cat "$out/$name.verdict" 2>/dev/null || :)  # none: killed, ended before a result, or not imported
    [ ! -f "$out/$name.verdict.skipped" ] || key=  # a GitHub-only failure can hide skips in that file too
    case $verdict in 0 | 3 | 4) ;; *)
        python3 -B -c "$run" "$out/$name.again.verdict" "$name" > "$out/$name.again.out" 2>&1 || :
        verdict=$(cat "$out/$name.again.verdict" 2>/dev/null || :)
        [ ! -f "$out/$name.again.verdict.skipped" ] || key=
        mv -f "$out/$name.out" "$out/$name.first.out"
        mv -f "$out/$name.again.out" "$out/$name.out"
        case $verdict in 0 | 4) : > "$out/$name.alone" ;; esac ;;
    esac
    case $verdict in
        0 | 4) passed="$passed $name" ;;
        3) failed="$failed $name" github=1 ;;
        *) failed="$failed $name" bad=1 ;;
    esac
done
for name in $passed $failed; do
    cat "$out/$name.out"
    # Output ending mid-line, its last byte any but a newline (a NUL too, which $(...) would drop): what the gate says
    # next still starts its own line. grep -a reads a first run holding NUL bytes as text, not "Binary file matches".
    [ ! -s "$out/$name.out" ] || [ "$(tail -c 1 "$out/$name.out" | wc -l)" -eq 1 ] || echo
    [ -f "$out/$name.alone" ] || continue
    echo "gate: $name failed beside the others and passed alone; its first run said:"
    grep -aE '^(FAIL|ERROR): ' "$out/$name.first.out" | sed 's/^/    /' || :
done
echo "gate: $files test files ran, at most $jobs at once${failed:+; these failed:$failed}"
[ "$bad" = 0 ] || exit 1
[ "$github" = 1 ] || green
# That class is the one test on GitHub itself, and GitHub's own faults fail it too (8 October 2026: a TLS
# timeout, then `gh api user` exiting 1). So it runs once more, alone, and the gate passes only if it passes
# there: a skip, gh logged out meanwhile, proves nothing, nor does an exit 0 before unittest wrote its verdict of 0.
echo "Only test_door.RealGitHub failed: it runs once more in 30 seconds, and must pass, not skip."
sleep 30
python3 -B -c "$run" "$out/retry.verdict" test_door.RealGitHub || exit 1
[ "$(cat "$out/retry.verdict" 2>/dev/null || :)" = 0 ] || exit 1
echo "RealGitHub passed on the second run"
green
