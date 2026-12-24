#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
sha=adce4bf83bef86ed0aa902bf9f615c62a2d6f34e
if ! test -d "deer-flow-$sha"; then
  curl -fsSL "https://codeload.github.com/bytedance/deer-flow/tar.gz/$sha" -o source.tar.gz
  tar -xzf source.tar.gz
fi
backend="$PWD/deer-flow-$sha/backend"
uv venv --python 3.12 --allow-existing .venv
source .venv/bin/activate
uv pip install -r requirements.txt
export PYTHONPATH="$backend/packages/harness:$backend/packages/extension-api:$backend:$backend/tests"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp -R "$backend/packages/harness/deerflow" "$tmp/"
sed -i 's/if interrupted else last.response_metadata/if (interrupted or contains_tool_call) else last.response_metadata/' "$tmp/deerflow/agents/middlewares/model_length_finish_reason_middleware.py"
tests=(test_controls.py test_followup.py "$backend/tests/test_model_length_responses.py" "$backend/tests/test_model_length_finish_reason_middleware.py")
rc=0
python -m pytest --noconftest -q "${tests[@]}" > baseline.txt 2>&1 || rc=$?
tail -6 baseline.txt
test "$rc" = 1 && grep -q '4 failed, 82 passed' baseline.txt || exit 1
PYTHONPATH="$tmp:$PYTHONPATH" python -m pytest --noconftest -q "${tests[@]}" > candidate.txt 2>&1
tail -2 candidate.txt
grep -q '86 passed' candidate.txt
