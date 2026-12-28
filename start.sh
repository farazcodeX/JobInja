#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [[ ! -f scripts/local_launcher.py ]]; then
  echo 'Incomplete JobInja checkout. Application startup was not attempted.' >&2
  exit 1
fi
for candidate in "${PYTHON_BIN:-python3.13}" python3 python .venv/bin/python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -I -c 'import sys; assert sys.version_info[:2] == (3,13)' >/dev/null 2>&1; then
    exec "$candidate" -E -s scripts/local_launcher.py "$@"
  fi
done
echo 'Compatible CPython 3.13 not found. Install Python 3.13 with venv support. Application startup was not attempted.' >&2
exit 1
