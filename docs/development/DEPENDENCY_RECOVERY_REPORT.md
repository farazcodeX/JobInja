# Dependency Recovery Report — 19 December 2026

## Outcome

**Blocked by environment-level package and network unavailability.** The exact Demo Mode requirements were not changed, no package versions were substituted, and no incomplete wheelhouse was presented as usable.

The source archive was independently verified before this investigation:

- Archive: `JobInja-Full-Product-Completion-2026-12-19.zip`
- SHA-256: `909df7716e5cda8555305dcc43c2bc121d488ae4894dc9cf1da6f25e49c44a2a`
- ZIP integrity: passed
- Files: 119
- Archive/workspace comparison: all 119 files match byte-for-byte; no missing or extra source files.

## Interpreters inspected

All discovered interpreters were Python 3.13.5.

| Interpreter | Flask | Werkzeug | Pydantic | Other relevant packages |
|---|---|---|---|---|
| `/opt/pyvenv/bin/python` | Missing | Missing | 2.13.5 (required 2.14.4) | PyMuPDF 1.26.7, python-docx 1.2.0, openpyxl 3.1.5, pytest 9.0.2, Playwright 1.57.0 |
| `/opt/pyvenv-python-tool/bin/python` | Missing | Missing | 2.13.2 | PyMuPDF, python-docx, openpyxl, pytest and Playwright missing |
| `/opt/terminal-server/pyvenv/bin/python` | Missing | Missing | 2.12.5 | PyMuPDF, python-docx, openpyxl, pytest and Playwright missing |
| `/usr/bin/python3.13` | Missing | Missing | Missing | Application dependencies not installed |

No alternate Python environment contained the required Flask or Werkzeug distributions.

## Required and missing packages

The authoritative `requirements-demo.txt` remains unchanged:

```text
Flask==3.1.3
Werkzeug==3.1.9
pydantic==2.14.4
PyMuPDF==1.26.7
python-docx==1.2.0
openpyxl==3.1.5
```

The dependency checker was executed against the primary interpreter and reported exactly:

- Flask: missing; required 3.1.3.
- Werkzeug: missing; required 3.1.9.
- pydantic: installed 2.13.5; required 2.14.4.

The installed Flask-related transitive packages include Jinja2 3.1.6, MarkupSafe 3.0.3, itsdangerous 2.2.0 and click 8.1.8. `blinker`, a Flask runtime dependency, is missing. The installed Pydantic 2.13.5 uses pydantic-core 2.46.5; the exact pydantic-core pin required by Pydantic 2.14.4 could not be resolved without package metadata from the index. The connected-machine resolver must download the complete dependency closure rather than assuming the installed core is compatible.

OpenAI 3.65.0 and Gunicorn 27.0.1 are not installed. They are not listed in `requirements-demo.txt` and are not required to run the isolated synthetic pipeline. They remain optional/provider or deployment dependencies.

## Package sources and network investigation

The following recovery sources were inspected:

1. All four Python interpreters found on the system.
2. `/mnt/data`, `/opt`, `/tmp`, `/root/.cache`, `/home/oai/.cache`, `/home/oai/share`, `/var/cache/apt/archives`, and `/var/lib/apt/lists` for wheel, source archive, ZIP and Debian package artifacts.
3. Pip configuration files and environment variables for an index URL, package mirror, proxy or wheelhouse configuration.
4. The pip cache location. Pip reports that its cache is disabled because the cache directory is not writable by the current execution user; no matching local wheel files were found in the inspected locations.
5. A bounded package-index request to `https://pypi.org/simple/flask/`.
6. A direct HTTPS connection attempt to a pinned PyPI edge IP, bypassing DNS.
7. The local port-8080 proxy endpoint. Its CONNECT response was HTTP 400 and it did not provide a usable package index.
8. The local APT archive and package metadata directories; no usable Flask/Werkzeug packages or APT package index were present.

Observed network failures:

- `getent hosts pypi.org`: no DNS result.
- `pip download Flask==3.1.3`: retries ended with `Temporary failure in name resolution`.
- Direct HTTPS to the pinned PyPI IP: connection could not be established.
- No configured `PIP_INDEX_URL`, package mirror, or usable outbound proxy was present.

No repeated package-index retries were made.

## Smallest known blocker set

The direct Demo Mode blockers are Flask 3.1.3, Werkzeug 3.1.9, and Pydantic 2.14.4. The missing Flask transitive package `blinker` must also be included. The exact transitive closure for Pydantic 2.14.4 and all platform-specific wheel tags must be resolved on a connected Python 3.13 environment.

The remaining direct pins already match in the primary interpreter:

- PyMuPDF 1.26.7
- python-docx 1.2.0
- openpyxl 3.1.5

The verification environment is also not exact: pytest is 9.0.2 rather than 9.2.0, coverage is 7.13.3 rather than 7.18.0, and Playwright is 1.57.0 rather than 1.65.3. The installed browser fixture can still run, but its version does not constitute exact verification-environment validation.

`pip check` reports an unrelated shared-environment conflict: MoviePy 2.2.1 requires Pillow below 12.0, while Pillow 12.3.0 is installed. No unrelated shared package was changed.

## Recovery procedure

On a connected, trusted Python 3.13 machine with the same target OS/architecture, create a clean virtual environment and download the complete pinned wheelhouse:

```bash
python -m venv .venv
# Activate .venv
python -m pip download --only-binary=:all: --dest wheelhouse -r requirements-demo.txt
python -m pip download --only-binary=:all: --dest wheelhouse-verification -r requirements-verification.txt
```

Transfer the complete wheelhouse using the approved software-supply-chain process. Review package provenance and hashes before installation. Then install offline:

```bash
python -m pip install --no-index --find-links wheelhouse -r requirements-demo.txt
python scripts/check_demo_environment.py
```

Do not remove or relax any project pin. Do not treat the Demo Mode pipeline's successful non-web execution as a substitute for installing Flask.


## Revalidation — 20 December 2026

The latest source and evidence archives were independently verified again. The source archive is 120 entries, 487,943 bytes, SHA-256 `229052f4a6493d50f7ace10012dc1d10cf785c1c41d55e02d7781a11bf6d57ee`; the evidence archive is 23 entries, 70,934 bytes, SHA-256 `462002a0ccb6e3a0f47eba8600a0e42a08993e66a2a1c692b0cee79a47969c73`. Both ZIP CRC checks pass.

All four available Python 3.13.5 interpreters were checked again: `/opt/pyvenv/bin/python`, `/opt/pyvenv-python-tool/bin/python`, `/opt/terminal-server/pyvenv/bin/python`, and `/usr/bin/python3.13`. None contains Flask, Werkzeug, or Blinker. The primary interpreter still has Pydantic 2.13.5 rather than 2.14.4; PyMuPDF 1.26.7, python-docx 1.2.0, and openpyxl 3.1.5 match. The verification pins remain pytest 9.2.0, coverage 7.18.0, and Playwright 1.65.3, while installed versions are 9.0.2, 7.13.3, and 1.57.0 respectively.

No `.whl` files or project wheelhouse were found in `/mnt/data`, `/opt`, `/usr/local`, or `/usr/lib`. `pip cache dir` reports `/home/oai/.cache/pip`, but the cache is disabled for this execution user because that directory is not writable; `pip cache list` reports no locally built wheels. APT package lists are absent. DNS lookup for `pypi.org` and `files.pythonhosted.org` fails with temporary name-resolution errors, and a direct `container.download` request for the Flask 3.1.3 PyPI metadata failed. No repeated network retries or dependency substitutions were made.

A read-only Railway inventory found the JobInja project has only one environment (`production`) and one service (`jobinja-flask`). No non-production Railway development environment exists, so no cloud task was started against production. Railway was not modified.

The current dependency checker still reports exactly three direct Demo Mode blockers: Flask 3.1.3 missing, Werkzeug 3.1.9 missing, and Pydantic 2.14.4 mismatched. The actual `python -m jobinja.demo --serve` attempt exits at `from flask import Flask` with `ModuleNotFoundError`.

The full pytest collection now reports 198 tests collected and one collection error in `tests/test_api.py`; 32 API test functions remain uncollected. The dependency-independent run passes 196 tests, skips one opt-in Gemini test, and deselects one Flask-backed integration test. Three static launcher contract tests pass. The browser fixture initially exposed a timing race at 768×1024; its assertion now waits for the asynchronous scan-detail response, and all four fixture viewports pass. This remains a stubbed-API test, not live Flask acceptance.

The synthetic CLI pipeline was run twice in a fresh directory. It persisted exactly two fixture applications and two original synthetic documents, produced a three-row/eleven-column Persian workbook, and wrote two relative CV hyperlinks that resolve within the isolated archive. This is repeat-run persistence only; Flask process-restart persistence remains unverified.

Current run logs and structured evidence are in `docs/evidence/runtime-acceptance-2026-12-20/`.
