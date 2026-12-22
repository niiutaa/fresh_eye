#!/bin/bash
# Runs all tests on macOS or Linux, in parallel. Set FRESH_EYES_SANDBOX to test one sandbox.
cd "$(dirname "$0")" || exit 1
logs="$(mktemp -d)"; pids=(); fail=0
tests="$(sed -n 's/^class \([A-Za-z]*\)(Case).*/\1/p; s/^    def \(test_[a-z_]*\).*/ \1/p' test_scripts.py | awk '/^[A-Z]/{c=$1;next}{print "test_scripts." c "." $1}') $(sed -n 's/^    def \(test_[a-z_]*\).*/test_portable.Portable.\1/p' test_portable.py)"
echo $tests | tr ' ' '\n' | xargs -P 8 -I{} sh -c 'python3 -B -m unittest "$1" >"$2/$1" 2>&1 || echo "FAILED $1" >>"$2/failed"' _ {} "$logs"
echo "$(grep -l '^OK' "$logs"/test_* | wc -l | tr -d ' ') of $(echo $tests | wc -w | tr -d ' ') tests passed"
if [ -e "$logs/failed" ]; then sort "$logs/failed"; for t in $(sed 's/FAILED //' "$logs/failed"); do cat "$logs/$t"; done; fail=1; fi
rm -r "$logs"; exit $fail
