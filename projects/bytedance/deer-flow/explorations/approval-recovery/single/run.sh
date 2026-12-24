#!/usr/bin/env bash
set -eu
umask 077
backend="$(realpath "${1:?Pass the DeerFlow checkout path}")/backend"
test -f "$backend/tests/test_hitl_approval_api.py"
export PYTHONPATH="$backend/packages/harness:$backend/packages/extension-api:$backend:$backend/tests"
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
for scenario in full-before full-after delta-after; do
  root="$work/$scenario"
  expected=72
  if [[ $scenario == full-before ]]; then expected=71; fi
  echo "$scenario"
  status=0
  python check.py "$root" "${scenario#*-}" >"$work/start.log" 2>&1 || status=$?
  if [[ $status != "$expected" ]]; then echo "Unexpected process exit $status (expected $expected)"; exit 1; fi
  python check.py "$root" restart >"$work/restart.log" 2>&1 || { echo "Restart failed"; exit 1; }
  grep -E '^(runs |thread |attempt |TOOL )' "$work/restart.log"
  grep -q '^attempt reject 200' "$work/restart.log"
  grep -q '^attempt new 200' "$work/restart.log"
  grep -q '^TOOL .*The tool was not executed' "$work/restart.log"
  test "$(grep -c '^enter$' "$root/events")" = 1
  file=$(find "$root" -name hitl-test-1.txt -type f)
  if [[ $expected == 72 ]]; then
    printf ok | cmp - "$file"
    echo 'Actual file content = ok (2 bytes)'
  else
    test -z "$file"
    echo 'Actual file absent'
  fi
done
