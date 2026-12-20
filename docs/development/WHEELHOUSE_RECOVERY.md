# Reproducible dependency recovery (Python 3.13)

See [the latest environment investigation](DEPENDENCY_RECOVERY_REPORT.md) for the exact interpreter, cache, package-index, and network findings.

## Current environment evidence — 2026-12-20

Runtime: Python 3.13.5 on Linux x86_64. The active local workspace is `/mnt/data/jobinja-final-work`, with its existing Git metadata and branch `feat/jobinja-full-product-completion`; the source ZIP itself does not include `.git`.

No project wheelhouse or usable pip cache was found. `pip cache dir` resolves to `/home/oai/.cache/pip`, but pip disables the cache because it is not writable by the current execution user. No wheel files were found in the accessible project/system locations. DNS resolution for `pypi.org` and `files.pythonhosted.org` fails; a direct package download attempt also failed. No repeated network retries were made and no dependency version was substituted.

| Distribution | Exact project pin | Installed version | Result |
|---|---:|---:|---|
| Flask | 3.1.3 | Missing | Blocks actual Flask server |
| Werkzeug | 3.1.9 | Missing | Blocks Flask runtime; upgraded from 3.1.3 for Windows security fixes |
| pydantic | 2.14.4 | 2.13.5 | Version mismatch |
| PyMuPDF | 1.26.7 | 1.26.7 | Match |
| python-docx | 1.2.0 | 1.2.0 | Match |
| openpyxl | 3.1.5 | 3.1.5 | Match |
| OpenAI | 3.65.0 | Missing | Optional provider; not needed by Demo Mode |
| Gunicorn | 27.0.1 | Missing | Production WSGI server; not needed by local Demo Mode |
| pytest | 9.2.0 | 9.0.2 | Verification version mismatch |
| coverage | 7.18.0 | 7.13.3 | Verification version mismatch |
| Playwright | 1.65.3 | 1.57.0 | Browser test version mismatch |

`requirements-demo.txt` explicitly pins `Werkzeug==3.1.9` alongside Flask. `scripts/check_demo_environment.py` reports missing or mismatched exact Demo Mode distributions. Both startup scripts use this checker and do not silently substitute versions. Flask's transitive dependencies are resolved by pip from the pinned Flask release; a complete offline install requires the full dependency wheelhouse.

`pip check` reports one unrelated shared-environment conflict: `moviepy 2.2.1` requires `pillow<12.0`, while Pillow 12.3.0 is installed. No unrelated global package was changed.

## What was verified

- Python 3.13.5 is available.
- PyMuPDF 1.26.7, python-docx 1.2.0, and openpyxl 3.1.5 import correctly.
- Synthetic Demo Mode data generation and workbook export run without Flask.
- `start.sh` passes `bash -n`.
- `start.bat` was statically inspected; native Windows execution was not available.
- The actual Flask entry point fails at import with `ModuleNotFoundError: No module named 'flask'`.
- `scripts/check_demo_environment.py` confirms Flask 3.1.3 and Werkzeug 3.1.9 are missing and Pydantic 2.13.5 does not match the required 2.14.4.
- The synthetic product-shell Playwright fixture runs with the installed Playwright 1.57.0 and system Chromium, but this is not live Flask acceptance.

## Recover exact dependencies on a connected machine

For a reproducible two-platform recovery, use the checked-in PowerShell bootstrap from a connected Windows x64 machine with CPython 3.13 and the Python Launcher:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\bootstrap_wheelhouses.ps1
```

It downloads binary wheels for `linux-x86_64` and `windows-x86_64`, keeps Demo and Verification dependency sets separate, writes wheel metadata/SHA-256 manifests, and creates per-platform ZIP archives under `dist-dependency-recovery/`. It does **not** claim native Linux acceptance from a Windows cross-target download. A metadata-only manifest has `complete: false` until native offline dependency resolution passes.

On each target machine, use the matching installer:

```powershell
# Windows x64 / CPython 3.13
.\scripts\install_demo_offline.ps1
.\scripts\install_demo_offline.ps1 -Verification
```

```bash
# Linux x86_64 / CPython 3.13
./scripts/install_demo_offline.sh
./scripts/install_demo_offline.sh --verification
```

Both installers now run the native offline resolver (`pip install --dry-run --ignore-installed --no-index`) before installation, verify the wheel manifest, install without an index fallback, run the Demo Mode dependency checker, and finish with `pip check`. A wheelhouse is not accepted merely because its files have valid wheel tags or hashes.

The manual commands below remain available when an operator needs to inspect or customize the download process.

Use the same Python minor version, OS, and architecture as the target workstation. From the project root:

```bash
python --version
python -m venv .venv
# Activate .venv
python -m pip install --upgrade pip
mkdir -p wheelhouse
python -m pip download --only-binary=:all: --dest wheelhouse -r requirements-demo.txt
```

For the full development and browser regression environment, download the verification manifest as a separate wheelhouse:

```bash
python -m pip download --only-binary=:all: --dest wheelhouse-verification -r requirements-verification.txt
```

Transfer the project requirements files and wheelhouse through the approved software-supply-chain process. Review and scan third-party distributions before installation.

## Install offline on the target machine

```bash
python --version  # Python 3.13.x
python -m venv .venv
# Activate .venv
python -m pip install --no-index --find-links wheelhouse -r requirements-demo.txt
python scripts/check_demo_environment.py
```

Then start the real Flask-backed synthetic application:

```bash
# Windows
start.bat

# Linux/macOS
./start.sh
```

Expected local URL: `http://127.0.0.1:3000`.

Do not start a real Jobinja scan or enable external AI processing as part of Demo Mode verification.

## Full development/test dependencies

```bash
python -m pip install --no-index --find-links wheelhouse-verification -r requirements-verification.txt
python -m pytest -q
```

The complete suite currently cannot collect because `tests/test_api.py` imports Flask. Do not remove that dependency or convert the API suite into skips to make collection appear successful.


## Security pin update — December 19, 2026

The recovered manifest originally pinned Werkzeug 3.1.3. This was updated to 3.1.9 in
`requirements-demo.txt` and `requirements.txt` because PyPI's 3.1.3 release page lists
Windows `safe_join` vulnerabilities fixed in later releases, while the 3.1.9 release is
the latest stable release shown by PyPI on the audit date. Flask 3.1.3 declares
`Werkzeug>=3.1.0`, so the 3.1.9 pin satisfies Flask's declared dependency range.

Sources:
- https://pypi.org/project/Werkzeug/3.1.3/
- https://pypi.org/project/Werkzeug/3.1.9/
- https://pypi.org/project/Flask/3.1.3/

The updated pin has **not** been installed or runtime-tested in this isolated environment.
The complete wheelhouse must include `Werkzeug==3.1.9`.


## Alternative environment recheck — 20 December 2026

The available Python interpreters were rechecked; all are Python 3.13.5 and none contains Flask, Werkzeug, or Blinker. The Railway JobInja project was inspected read-only and contains only the `production` environment and `jobinja-flask` service. No development environment is available there, and no Railway cloud task was run against production. Do not use the production environment as a dependency-building environment.

The current full pytest collection remains blocked by the Flask import in `tests/test_api.py` (198 collected, one collection error, 33 API functions not collected). The independent suite passes 196, skips one opt-in Gemini test, and deselects one Flask-backed test. Three static launcher contract tests pass; native Windows execution remains unverified. The synthetic browser fixture passes all four viewports after a test-only wait was added for the asynchronous scan-detail response.
