#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
if [ "$EUID" -eq 0 ]; then
  printf 'Run WaveTrack as a non-root user.\n' >&2
  exit 1
fi
if [ ! -x .venv/bin/python ]; then
  printf 'Run bash scripts/setup-pi.sh first.\n' >&2
  exit 1
fi
if [ -f config.local.toml ]; then
  exec .venv/bin/python -m wavetrack --config config.local.toml "$@"
fi
exec .venv/bin/python -m wavetrack "$@"
