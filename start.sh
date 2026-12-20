#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PYTHON_BIN="${PYTHON_BIN:-python3.13}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python 3.13 was not found. Set PYTHON_BIN to a compatible interpreter." >&2
  exit 1
fi

if ! "$PYTHON_BIN" -c 'import socket, sys; s=socket.socket(); s.settimeout(1); s.bind(("127.0.0.1", 3000)); s.close()' >/dev/null 2>&1; then
  echo "Port 3000 on 127.0.0.1 is already in use; JobInja was not started again." >&2
  echo "If JobInja is already running, open http://127.0.0.1:3000." >&2
  exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
  echo "Creating the local JobInja environment..."
  if "$PYTHON_BIN" -c 'import ensurepip' >/dev/null 2>&1; then
    "$PYTHON_BIN" -m venv .venv
  else
    "$PYTHON_BIN" -m venv --without-pip .venv
  fi
fi

if ! .venv/bin/python -c "import sys; assert sys.version_info[:2] == (3, 13)" >/dev/null 2>&1; then
  echo "The existing .venv is not Python 3.13. It was preserved; remove it manually only if you intend to recreate it." >&2
  exit 1
fi

if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
  installer=()
  if [[ -d wheelhouse ]]; then installer=(--no-index --find-links wheelhouse); fi
  python3 -m pip --python .venv/bin/python install "${installer[@]}" pip || {
    echo "Install Python 3.13 venv support or provide a working python3 with pip and the pip wheel." >&2
    exit 1
  }
fi
if ! .venv/bin/python scripts/check_demo_environment.py --quiet; then
  echo "Installing the exact pinned Demo Mode dependencies..."
  if [[ -d wheelhouse ]]; then
    .venv/bin/python -m pip install --no-index --find-links wheelhouse -r requirements-demo.txt
  else
    .venv/bin/python -m pip install -r requirements-demo.txt
  fi
  .venv/bin/python scripts/check_demo_environment.py || {
    echo "Pinned dependency validation failed. Review the package diagnostics above." >&2
    exit 1
  }
fi

umask 077
echo "Starting JobInja Demo Mode at http://127.0.0.1:3000"
exec .venv/bin/python -m jobinja.demo --serve --output-dir data/demo --port 3000
