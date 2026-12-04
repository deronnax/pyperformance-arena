#!/usr/bin/env bash
# Run the pipeline locally and write results to ./local-data.
#   scripts/run-local.sh [--docker] [-- extra `runner run` arguments]
# --docker runs inside ubuntu:24.04 for the host's native architecture
# (required on macOS: only Linux runtime distributions are pinned).
set -euo pipefail
cd "$(dirname "$0")/.."

APT_PACKAGES="build-essential pkg-config ca-certificates python3-venv python3-dev
  libssl-dev zlib1g-dev libffi-dev libbz2-dev liblzma-dev libsqlite3-dev
  libreadline-dev libncurses-dev uuid-dev libzstd-dev"

docker_mode=0
if [[ "${1:-}" == "--docker" ]]; then docker_mode=1; shift; fi
if [[ "${1:-}" == "--" ]]; then shift; fi

if (( docker_mode )); then
  mkdir -p local-data
  exec docker run --rm \
    -v "$PWD":/src:ro -v "$PWD/local-data":/src/local-data \
    -w /src -e APT_PACKAGES="$APT_PACKAGES" -e PYTHONDONTWRITEBYTECODE=1 \
    ubuntu:24.04 bash -c '
      set -euo pipefail
      export DEBIAN_FRONTEND=noninteractive
      apt-get update -qq && apt-get install -y -qq $APT_PACKAGES >/dev/null
      python3 -m venv /opt/host
      /opt/host/bin/pip install -q --require-hashes -r requirements/runner.lock
      PATH=/opt/host/bin:$PATH ARENA_RUNNER_LABEL=local-docker scripts/run-local.sh -- "$@"
    ' bash "$@"
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/arena.XXXXXX")
status=0
python3 -m runner run --work "$work" "$@" || status=$?
# Collect even after a failure: partial runs are published as partial.
if [[ -f "$work/state.json" ]]; then
  python3 -m runner collect --work "$work" --data local-data
fi
rm -rf "$work"
exit "$status"
