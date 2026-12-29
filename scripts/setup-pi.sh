#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."

case "$#:$*" in
  '0:') camera_packages=(python3-picamera2); venv_options=(--system-site-packages) ;;
  '1:--usb') camera_packages=(); venv_options=() ;;
  *) printf 'Usage: bash scripts/setup-pi.sh [--usb]\n' >&2; exit 2 ;;
esac

if [ "$EUID" -eq 0 ]; then
  printf 'Run setup as the user who will run WaveTrack. The script uses sudo only for apt.\n' >&2
  exit 1
fi
if [ "$(uname -m)" != aarch64 ] || [ "$(dpkg --print-architecture)" != arm64 ]; then
  printf 'Use 64-bit Raspberry Pi OS.\n' >&2
  exit 1
fi
python_version=$(/usr/bin/python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
case "$python_version" in
  3.11) requirements=requirements.txt; glib=libglib2.0-0 ;;
  3.13) requirements=requirements-pi-trixie.txt; glib=libglib2.0-0t64 ;;
  *) printf 'Use Raspberry Pi OS Bookworm (Python 3.11) or Trixie (Python 3.13).\n' >&2; exit 1 ;;
esac

sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  python3-venv libgl1 "$glib" libgomp1 "${camera_packages[@]}"

/usr/bin/python3 -m venv "${venv_options[@]}" .venv
.venv/bin/python -m pip install --only-binary=:all: -r "$requirements"
if [ "$#" -eq 0 ]; then
  .venv/bin/python -c 'from picamera2 import Picamera2'
fi
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m wavetrack --model-only
printf 'Setup complete. Start WaveTrack with bash scripts/start-pi.sh.\n'
