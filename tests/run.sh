#!/bin/bash
# Runs the script tests in parallel. Each slow test gets its own process.
cd "$(dirname "$0")" || exit 1
logs="$(mktemp -d)"; pids=(); fail=0
for c in Targets Brief Verify $(grep -A999 '^class Isolation' test_scripts.py | sed '/^REPRO/,$d' | sed -n 's/.*def \(test_[a-z_]*\).*/Isolation.\1/p'); do
  python3 -B -m unittest "test_scripts.$c" >"$logs/$c" 2>&1 & pids+=($!)
done
for p in "${pids[@]}"; do wait "$p" || fail=1; done
grep -hv '^-*$' "$logs"/*; rm -r "$logs"; exit $fail
