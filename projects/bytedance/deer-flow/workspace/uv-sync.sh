#!/usr/bin/env bash
# Run from the backend directory of a trusted DeerFlow checkout.
set -eu
if [[ ! -f uv.lock || ! -f packages/harness/pyproject.toml || ! -f packages/extension-api/pyproject.toml ]]; then
    echo "Run this from the DeerFlow backend directory." >&2
    exit 2
fi
if [[ -L .venv || -n ${UV_PROJECT_ENVIRONMENT:-} && ${UV_PROJECT_ENVIRONMENT} != .venv && ${UV_PROJECT_ENVIRONMENT} != "$PWD/.venv" ]]; then
    echo "A separate environment is configured. Check its owner before syncing." >&2
    exit 2
fi
export UV_PROJECT_ENVIRONMENT="$PWD/.venv"
cache=/workspace/scratch/oss-dev/cache/uv
target=.venv
[[ -d $target ]] || target=.
# Honor explicit settings. Only use the cloud cache on the same volume.
if [[ -z ${UV_CACHE_DIR:-} && -z ${UV_LINK_MODE:-} && -z ${UV_NO_CACHE:-} &&
      -d /workspace/scratch && -w /workspace/scratch ]] &&
   [[ $(stat -c %d /workspace/scratch) == "$(stat -c %d "$target")" ]] &&
   (umask 077; mkdir -p "$cache") && [[ -O $cache && -w $cache && ! -L $cache ]] &&
   [[ $(stat -c %d "$cache") == "$(stat -c %d "$target")" ]]; then
    export UV_CACHE_DIR="$cache" UV_LINK_MODE=hardlink
    echo "Using shared uv cache: $cache (hardlink)" >&2
else
    echo "Using existing uv settings without shared-cache overrides." >&2
fi
exec uv sync --locked
