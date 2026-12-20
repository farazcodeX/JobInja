#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3.13}"
VENV_DIR="${JOBINJA_VENV_DIR:-$ROOT/.venv-jobinja}"
WHEELHOUSE_ROOT="${JOBINJA_WHEELHOUSE_ROOT:-$ROOT/wheelhouse/linux-x86_64}"
WITH_VERIFICATION=0
for arg in "$@"; do
  case "$arg" in
    --verification) WITH_VERIFICATION=1 ;;
    -h|--help)
      echo "Usage: $0 [--verification]"
      echo "Installs exact Demo Mode pins offline; --verification also installs requirements-verification.txt."
      exit 0
      ;;
    *) echo "Unknown argument: $arg" >&2; exit 2 ;;
  esac
done

fail() { echo "ERROR: $*" >&2; exit 1; }

command -v "$PYTHON_BIN" >/dev/null 2>&1 || fail "Python 3.13 executable not found: $PYTHON_BIN"
"$PYTHON_BIN" -c 'import platform,sys; assert sys.version_info[:2] == (3,13), f"Python 3.13 required, found {sys.version}"; assert platform.machine().lower() in ("x86_64","amd64"), f"x86_64 required, found {platform.machine()}"; assert sys.platform.startswith("linux"), f"Linux required, found {sys.platform}"' || fail "Interpreter/platform check failed."

if [[ -e "$VENV_DIR" && ! -f "$VENV_DIR/pyvenv.cfg" ]]; then
  fail "Refusing to reuse $VENV_DIR because it exists but is not a Python virtual environment."
fi
if [[ ! -f "$VENV_DIR/pyvenv.cfg" ]]; then
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi
VPY="$VENV_DIR/bin/python"
[[ -x "$VPY" ]] || fail "Virtual environment interpreter missing: $VPY"
"$VPY" -c 'import platform,sys; assert sys.version_info[:2] == (3,13); assert platform.machine().lower() in ("x86_64","amd64")' || fail "Existing virtual environment is not CPython 3.13 x86_64."

DEMO_WHEELS="$WHEELHOUSE_ROOT/demo"
[[ -d "$DEMO_WHEELS" ]] || fail "Demo wheelhouse not found: $DEMO_WHEELS"
"$VPY" "$ROOT/scripts/verify_wheelhouse.py" \
  --wheelhouse "$DEMO_WHEELS" \
  --requirements "$ROOT/requirements-demo.txt" \
  --target-platform native \
  --verify-manifest --resolve || fail "Demo wheelhouse integrity or native offline dependency-closure validation failed."

"$VPY" -m pip install --no-index --only-binary=:all: --find-links "$DEMO_WHEELS" -r "$ROOT/requirements-demo.txt"
"$VPY" "$ROOT/scripts/check_demo_environment.py"
"$VPY" -m pip check

if [[ "$WITH_VERIFICATION" -eq 1 ]]; then
  VERIFY_WHEELS="$WHEELHOUSE_ROOT/verification"
  [[ -d "$VERIFY_WHEELS" ]] || fail "Verification wheelhouse not found: $VERIFY_WHEELS"
  "$VPY" "$ROOT/scripts/verify_wheelhouse.py" \
    --wheelhouse "$VERIFY_WHEELS" \
    --requirements "$ROOT/requirements-verification.txt" \
    --target-platform native \
    --verify-manifest --resolve || fail "Verification wheelhouse integrity or native offline dependency-closure validation failed."
  "$VPY" -m pip install --no-index --only-binary=:all: --find-links "$VERIFY_WHEELS" -r "$ROOT/requirements-verification.txt"
  "$VPY" -m pip check
fi

echo "Offline installation completed successfully."
echo "Virtual environment: $VENV_DIR"
if [[ "$WITH_VERIFICATION" -eq 1 ]]; then
  echo "Installed Demo Mode and verification dependencies."
else
  echo "Installed Demo Mode dependencies. Add --verification to install test/browser dependencies."
fi
