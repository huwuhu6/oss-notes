#!/usr/bin/env bash
set -eu
umask 077
b="$(realpath "$1")/backend"
test -f "$b/tests/test_hitl_approval_api.py"
export PYTHONPATH="$b/packages/harness:$b/packages/extension-api:$b:$b/tests"
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
run_case() {
  local name=$1 rc=0
  timeout 90 python gateway.py "$work/$name" start >"$work/$name.out" 2>"$work/$name.log" || rc=$?
  if [[ $rc != 77 ]]; then echo "$name failed $rc"; tail -5 "$work/$name.log"; return 1; fi
  timeout 90 python gateway.py "$work/$name" restart >>"$work/$name.out" 2>>"$work/$name.log" || { tail -5 "$work/$name.log"; return 1; }
}
pids=()
for n in {full,delta}-{partial,complete,advance}; do run_case "$n" & pids+=($!); done
rc=0
for p in "${pids[@]}"; do wait "$p" || rc=1; done
for n in {full,delta}-{partial,complete,advance}; do echo "$n"; cat "$work/$n.out"; done
exit "$rc"
