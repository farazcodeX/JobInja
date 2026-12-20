# JobInja final development recovery and regression report

**Verification date:** 2026-12-19
**Source of truth:** `JobInja-Complete-Optimization-Verified.zip` (the previous generated ZIP was preserved).
**Workspace:** `jobinja-finalization/JobInja-main`.

## Baseline and Git

- Source ZIP integrity was verified before extraction; the original ZIP was not modified.
- The ZIP contains no original `.git` metadata. The local Git repository therefore starts from an imported source snapshot and is not a continuation of `farazcodeX/JobInja` history.
- Local branch: `feat/jobinja-complete-optimization`.
- Previous local HEAD before this verification pass: `3502ae6eeb20a80c1b95ac7660296bf8e9c2b95e`.
- The current working tree changes in this pass add expiry/revocation enforcement, regression tests, and updated evidence/documentation.
- No remote is configured. A read attempt to `https://github.com/farazcodeX/JobInja.git` failed with `Temporary failure in name resolution`; the GitHub connector is not connected in this runtime. Remote default branch, remote branch collision/divergence, push, and PR creation are therefore unverified and not performed.
- Do not push this imported-root history as-is to the original repository: without comparing against remote `main`, it may produce an unrelated-history branch/PR containing the entire project. First fetch the real repository and reconcile the source snapshot on a branch based on its actual default branch without rewriting shared history.
- No secrets, applicant CVs, browser profiles, production data, `.env` files, virtual environments, or generated caches are included in Git.

## Dependency recovery

- Python: 3.13.5.
- A clean virtual environment was created at `/tmp/jobinja-clean-venv`.
- Installing `requirements-verification.txt` from PyPI was attempted in that clean environment and failed because DNS resolution for `pypi.org` is unavailable (`Temporary failure in name resolution`).
- No usable local wheelhouse or cached wheels were found. The original dependency declarations were not changed.

| Package | Required pin | Available runtime |
|---|---:|---:|
| Flask | 3.1.3 | Missing |
| openai | 3.65.0 | Missing |
| pydantic | 2.14.4 | 2.13.5 |
| PyMuPDF | 1.26.7 | 1.26.7 |
| python-docx | 1.2.0 | 1.2.0 |
| openpyxl | 3.1.5 | 3.1.5 |
| pytest | 9.2.0 | 9.0.2 |
| Playwright | 1.65.3 | 1.57.0 |
| coverage | 7.18.0 | 7.13.3 |
| gunicorn (production extra) | 27.0.1 | Missing |
| Werkzeug (Flask transitive dependency) | Resolved by Flask pin | Missing |

See `docs/development/WHEELHOUSE_RECOVERY.md` for exact connected-machine download and offline-install commands.

## Pytest results

- Full collection: **107 tests collected, 3 collection errors**.
- `tests/test_api.py` and `tests/test_reporting.py` cannot import Flask.
- `tests/test_evaluation.py` cannot import OpenAI.
- The executable subset, excluding those three modules and one additional test that imports the missing Flask API, completed with **105 passed, 1 skipped, 1 deselected**.
- The skipped test remains skipped as declared by the existing suite; the deselected API test was excluded only because its Flask import is unavailable. No tests were weakened or rewritten as skips.
- Python compilation: `PYTHONPYCACHEPREFIX=/tmp/jobinja-pycache python -m compileall -q jobinja scripts tests` — passed.
- The full regression suite is **not green** until exact pinned dependencies are installed and all 107 tests collect/run.

Reproduce the available subset:

```bash
python -m pytest -q \
  --ignore=tests/test_api.py \
  --ignore=tests/test_evaluation.py \
  --ignore=tests/test_reporting.py \
  -k 'not test_existing_api_denies_unauthorized_scan_and_real_archived_file'
```

Then, after installing the exact verification requirements, run `python -m pytest -q` without exclusions.

## HR approval security boundary

- The API scan orchestration validates every configured posting rubric against the private registry before constructing a Gemini/OpenAI provider. The same processing closure is used for browser intake, manifest intake, background execution, and resume/replay.
- The standalone manifest CLI independently checks exact OpenAI approval before provider initialization.
- The approval key binds posting ID, rubric version, SHA-256 rubric fingerprint, provider, and model.
- This pass adds optional timezone-aware `expires_at` and `revoked_at` fields. Future approvals, expired approvals, and revoked approvals now block evaluation. Expiry must follow approval; revocation cannot precede approval. The fields remain backward-compatible when omitted.
- A provider/model/approval block is passed into the collection pipeline and hides any stale stored score from the current evaluation view.
- Previously stored evaluations without a rubric content fingerprint are now blocked even when their version string matches; a version label alone cannot prove which exact rubric content was scored.
- Synthetic approval tests: `tests/test_rubric_approval.py` — **7 passed**. They cover exact matching, missing/invalid registry, file permissions, timezone validation, manifest approval, job/rubric mismatch, expiry, revocation and future approval. Collection tests also verify that legacy evaluations without a content fingerprint are not treated as current.
- Gemini cache tests: `tests/test_gemini.py` — **8 passed, 1 skipped** (included in the combined focused run). Cache key inputs include employer scope, provider, model, instruction hash, and input hash; tests cover provider/model, prompt, rubric and resume changes.
- API module execution tests remain blocked by missing Flask. Source-level inspection confirms the API gates provider construction, but the live API regression is not claimed as executed.
- `evaluate_resume` is a low-level validation/scoring primitive, not an authorization boundary. Official production entry points must continue to use approval-gated orchestration. Fixture/demo providers are synthetic only.

## Browser and dashboard verification

- The system Chromium executable exists at `/usr/bin/chromium`.
- The installed Playwright Python package is 1.57.0, not the pinned 1.65.3.
- `scripts/benchmark_dashboard_fixture.py --rows 5000 --repeats 3 --chromium /usr/bin/chromium` completed successfully against synthetic in-page API fixtures.
- Latest dashboard-ready medians: **433.82 ms** at 1440×900, **336.15 ms** at 768×1024, and **389.59 ms** at 390×844.
- Each viewport made four read-only fixture requests; the application listing payload was 11,944 bytes for 50 rows; horizontal overflow was 0 px; scan-start requests were 0.
- This is a frontend fixture measurement only. It is not a Flask/API/production benchmark.
- `tests/browser_download_fixture.py` and `tests/browser_employer_fixture.py` could not start because Flask is missing. `tests/browser_resume_availability.py` could not start because Werkzeug is missing. No full Playwright/browser fixture suite is claimed as passed.

## Other local verification

- Backup, restore, checksum and storage integrity tests are included in the 105 passing tests. No production data was accessed or restored.
- n8n workflow contract tests are included in the 105 passing tests; no production workflow was published or modified.
- Browser contract unit tests are included in the 105 passing tests; they are not a real Jobinja login/download test.
- Production API pagination/access-control tests could not execute because Flask is missing.
- No real Gemini request or CV text transmission occurred.

## Production safety

- No Railway deployment, restart, volume write, production scan, real CV download, Gemini request, n8n publication, or schedule activation occurred.
- Daily production schedule remains unchanged and must remain disabled until separately approved.
- No merge or deployment was performed.

## Next steps to finish publication

1. On a connected machine matching Python 3.13 and the target OS/architecture, download wheels exactly as documented in `docs/development/WHEELHOUSE_RECOVERY.md`.
2. Install the wheelhouse into a clean environment and run the complete pytest and browser fixture suites.
3. Connect the GitHub app/connector or use an authenticated Git CLI on a network-enabled workstation.
4. Fetch `origin`, inspect the real default branch and check whether `feat/jobinja-complete-optimization` already exists. Do not overwrite or force-push any remote branch.
5. Reconcile this source snapshot against the actual remote branch/default-branch history, then publish a branch based on the verified remote history and open the PR. Do not push the local imported-root history blindly.
