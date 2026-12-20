# JobInja Product Build — Local Verification Report

Date: 2026-12-19

## Implemented

- Expanded the existing dashboard into eight navigable HR modules: Overview, Applicants, Recruitment Postings, Recruitment Pipeline, Scan History, Evaluations/Rubric, Reports, and System Status.
- Added safe API contracts for scan history, evaluation listing, rubric status, reports, report generation, and system health.
- Added API read-time approval revalidation for saved scores. The gate binds employer account, posting ID, rubric version/fingerprint, canonical application identity, provider/model, approval effectiveness, expiry, and revocation.
- Rebuilds reports from the currently valid evaluation view so stale workbooks do not retain invalidated scores.
- Extracted the read-time policy into `jobinja/evaluation_access.py` for isolated unit testing.
- Added a loopback-only, no-secret Demo Mode factory using synthetic records, PDF/DOCX fixtures, and a fixture evaluator. It refuses recognized real-mode stores, browser profiles, and redirected demo storage.
- Added `requirements-demo.txt`, Windows `start.bat`, Linux/macOS `start.sh`, wheelhouse-aware pinned installation, and Python 3.13 validation.
- Rewrote README for first-time local demonstration and real-mode configuration.
- Added product/API map and reproducible synthetic browser evidence.

## Test evidence

### Python

Latest dependency-independent regression command:

```bash
python -m pytest -q --ignore=tests/test_api.py \
  -k "not test_provider_timeout_becomes_retryable_evaluation_error and not test_existing_api_denies_unauthorized_scan_and_real_archived_file" \
  -p no:cacheprovider
```

Result: **161 passed, 1 skipped, 2 deselected**.

A focused security/demo/scan run:

```bash
python -m pytest -q tests/test_evaluation_access.py tests/test_demo_mode.py tests/test_scans.py -p no:cacheprovider
```

Result: **16 passed**.

Compilation:

```bash
PYTHONPYCACHEPREFIX=/tmp/jobinja-pycache python -m compileall -q jobinja scripts tests
```

Result: passed.

### Collection and blocked integration

Full collection attempt: **161 tests collected, 1 collection error**. `tests/test_api.py` cannot import because Flask is not installed.

Two tests were deselected from the runnable subset:
- `test_provider_timeout_becomes_retryable_evaluation_error` requires the missing OpenAI SDK.
- `test_existing_api_denies_unauthorized_scan_and_real_archived_file` imports the Flask API.

API route integration tests, including the new approval read-time tests, are present but were not executable in this environment. The full Flask-based browser download/employer/resume fixtures are also blocked by missing Flask/Werkzeug.

No dependency pins were changed.

### Browser and performance fixtures

```bash
python tests/browser_product_shell_fixture.py --chromium /usr/bin/chromium
```

Passed at 1440×900, 1280×800, 768×1024, and 375×812. Verified module navigation, applicant details dialog, report action, and zero horizontal overflow using a synthetic in-page API.

```bash
python scripts/benchmark_dashboard_fixture.py --rows 5000 --repeats 5 --chromium /usr/bin/chromium
```

Synthetic frontend-only medians:
- 1440×900: 308.75 ms
- 768×1024: 289.46 ms
- 390×844: 274.98 ms

The fixture uses 5,000 synthetic records, renders 50 rows, makes five stubbed API requests, transfers 11,944 bytes for the application page, and issues no scan-start request. These are not Flask, database, Railway, or production timings.

## Environment limitations

- The supplied working directory was root-owned/read-only. Work continued in `/mnt/data/jobinja-product-build`, a writable copy preserving the existing `.git` metadata, branch, and commits; the original workspace was left untouched.
- Python 3.13.5 is available.
- Flask 3.1.3, Werkzeug (Flask dependency), OpenAI 3.65.0, and Gunicorn 27.0.1 are missing.
- Pydantic is 2.13.5, while 2.14.4 is pinned.
- Pytest is 9.0.2, while 9.2.0 is pinned.
- Playwright is 1.57.0, while 1.65.3 is pinned.
- Coverage is 7.13.3, while 7.18.0 is pinned.
- PyMuPDF 1.26.7, python-docx 1.2.0, and openpyxl 3.1.5 match their pins.
- The package cache and wheelhouse are empty.
- Network DNS/package access was unavailable; dependency installation was not retried repeatedly.
- `start.bat` was reviewed but not executed on Windows.
- The actual Flask Demo Mode server could not be launched in this environment.

## Not verified / not performed

- No live Jobinja employer session or applicant was accessed.
- No real CV was downloaded or sent to Gemini.
- No production n8n workflow or schedule was changed.
- No Railway deployment, service restart, or production data modification occurred.
- No claim of production readiness is made.

## Next local step

Install the exact pinned `requirements-verification.txt` wheelhouse (including Flask, OpenAI, Pydantic, pytest, and Playwright), run the full pytest suite and Flask-based browser fixtures, then execute the new API read-time approval tests against the Flask test client. Run the Windows launcher on Windows before claiming Windows startup acceptance.
