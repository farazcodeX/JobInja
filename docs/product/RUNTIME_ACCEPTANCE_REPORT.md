# JobInja — Runtime Recovery and Product Acceptance Report

> Historical build evidence. For the latest verified local runtime and limitations, see [current acceptance](../LOCAL_ACCEPTANCE.md).

**Audit date:** 2026-12-19
**Result:** Partial completion. The synthetic processing pipeline and dependency-independent regression pass, but the actual Flask website cannot start in this environment.

## 1. Source provenance and baseline correction

The supplied directive's archive filename and SHA-256 did not identify the same archive. The actual files were verified:

| Archive | SHA-256 | Files |
|---|---|---:|
| `JobInja-Runtime-Recovery-Source-and-Evidence.zip` | `bc10b38eedaa16c0e358eb96c9fb331c3ab7f9c47d9113fe549f66c4b8be58d5` | Source baseline |
| `JobInja-Ultimate-Local-Completion.zip` | `6c0499c352d172592a57ec2a1de9df3ed277e69eadf9e85afa6fa714a912cf87` | 113 |
| `JobInja-Final-Integrated-Delivery.zip` | `78b71788207a8bd208e6f6f5e58bc91f235f07c209d0d410a4ff392a64ad1154` | 117 |

The expected hash `78b717...` belongs to `JobInja-Final-Integrated-Delivery.zip`, not `JobInja-Ultimate-Local-Completion.zip`. The current writable workspace was compared file-by-file against the 117-file Final Integrated archive and is its working copy with subsequent local modifications.

The recovered source had **no `.git` metadata**. No prior branch, commit history, or historical ancestry can be independently verified. A new local-only repository was created for this delivery on `feat/jobinja-full-product-completion`. Its initial root commit is `b3559b0285fee438f285f74302f488a70cb9edd5`; this is new snapshot history, not a reconstruction of the original project history. No remote is configured.

## 2. Implemented in this acceptance pass

- Updated the Werkzeug pin to `3.1.9` in `requirements-demo.txt` and `requirements.txt`. The previous `3.1.3` pin has published Windows `safe_join` advisories; 3.1.9 is the latest stable release shown by PyPI on the audit date and is compatible with Flask 3.1.3's declared `Werkzeug>=3.1.0` requirement.
- Added authenticated `GET /api/scans/<run_id>` to retrieve one persisted scan attempt, returning 404 for an unknown run and 503 for invalid/unavailable history.
- Added deterministic newest-first/oldest-first application-date sorting with timezone normalization and missing dates last; score ordering keeps unscored records last.
- Added a per-run **Details** action to Scan Management. The dialog displays run identity, source mode, status, timestamps, resume lineage, collection counts, reason code, and sanitized error/recovery information.
- Added an API regression test for scan detail retrieval and authorization. This API test is not executable until Flask is installed.
- Extended the synthetic Playwright product-shell fixture to exercise the scan-detail dialog at all four viewports.
- Updated the README endpoint map, Resume Agent traceability, product walkthrough, screenshot catalog, and dependency recovery documentation.
- Re-ran the five-repeat, 5,000-application frontend fixture benchmark and refreshed its JSON evidence.

Security sources for the Werkzeug pin:
- https://pypi.org/project/Werkzeug/3.1.3/
- https://pypi.org/project/Werkzeug/3.1.9/
- https://pypi.org/project/Flask/3.1.3/

The 3.1.9 package was not installed in this runtime.

## 3. Python and dependency state

Python: **3.13.5** (`/opt/pyvenv/bin/python`).

| Distribution | Required | Installed | Status |
|---|---:|---:|---|
| Flask | 3.1.3 | Missing | Blocks actual web server and API tests |
| Werkzeug | 3.1.9 | Missing | Blocks Flask runtime |
| Pydantic | 2.14.4 | 2.13.5 | Version mismatch |
| PyMuPDF | 1.26.7 | 1.26.7 | Match |
| python-docx | 1.2.0 | 1.2.0 | Match |
| openpyxl | 3.1.5 | 3.1.5 | Match |
| OpenAI | 3.65.0 | Missing | Optional provider; not needed by offline Demo Mode |
| Gunicorn | 27.0.1 | Missing | Production WSGI server; not needed by local Demo Mode |
| pytest | 9.2.0 | 9.0.2 | Verification version mismatch |
| coverage | 7.18.0 | 7.13.3 | Verification version mismatch |
| Playwright | 1.65.3 | 1.57.0 | Browser test version mismatch |

`requirements-demo.txt` contains the exact core Demo Mode pins. OpenAI and Gunicorn are kept out of the Demo Mode dependency set. Missing AI credentials do not prevent the intended Demo Mode from running once Flask and the pinned core dependencies are available.

### Recovery attempts and environment evidence

- The pip cache contains no locally built wheels.
- No local wheelhouse or matching Flask/Werkzeug wheels were found in the accessible package locations.
- No apt archive packages for Flask/Werkzeug were present.
- A bounded direct network check could not resolve `pypi.org` (`Could not resolve host`).
- A direct package-file retrieval attempt also failed.
- No repeated package-index retries were made.

The dependency checker reports the exact blockers. The package pins were not weakened. Follow `docs/development/WHEELHOUSE_RECOVERY.md` to download the complete dependency closure on a connected Python 3.13 machine and install offline.

## 4. Actual application startup

Command attempted:

```bash
python -m jobinja.demo --serve --output-dir /mnt/data/jobinja-acceptance-demo --port 3000
```

Observed result: **exit code 1** at `from flask import Flask` with `ModuleNotFoundError: No module named 'flask'`.

- Port 3000 was available before the attempt.
- No server process started.
- No HTTP 200 was obtained.
- No live Flask API request was executed.
- No actual website screenshots were captured.

The startup failure is an environment dependency failure, not a successful runtime acceptance.

## 5. Synthetic Demo Mode pipeline

PDF processing extracts embedded text; DOCX processing reads paragraphs and tables. Image-only/scanned PDFs with insufficient embedded text are flagged for manual review. OCR is not implemented or claimed.

The non-web Python pipeline was executed twice against a new isolated directory.

- First run: exit 0.
- Second run: exit 0.
- Persisted records: exactly 2.
- Record source: `fixture` only.
- Original synthetic CV files: 2 (one PDF, one DOCX).
- Workbook: 3 rows including header, 11 columns.
- Workbook hyperlinks: 2, both relative archive references.
- Repeated processing created no duplicate application records.
- Demo directory permissions: `0700`.

The workbook was opened with OpenPyXL and its sheet, headers, first data row, and hyperlinks were inspected. This verifies the actual synthetic Python pipeline and Excel generation. It does **not** verify the Flask HTTP download endpoint or browser download.

## 6. Automated tests

### Full collection attempt

Command:

```bash
python -m pytest --collect-only -q -p no:cacheprovider
```

Result:
- **195 tests collected**
- **1 collection error**
- Error in `tests/test_api.py`: `ModuleNotFoundError: No module named 'flask'`
- `tests/test_api.py` contains 32 test functions (including parametrized authorization cases) that were not collected.

### Dependency-independent regression

Command:

```bash
python -m pytest -q --ignore=tests/test_api.py \
  -k "not test_existing_api_denies_unauthorized_scan_and_real_archived_file" \
  -p no:cacheprovider
```

Result:
- **193 passed**
- **1 skipped** (opt-in external Gemini test)
- **1 deselected** (Flask-backed API integration test)
- **0 failures** in the executed set.

The result includes storage, backups, restore validation, collection, scan lifecycle, HR approval policy, Gemini caching, reporting, Demo Mode isolation, n8n contracts, and related tests. It is not the full suite.

### Browser and static checks

- Synthetic Playwright product-shell fixture: **passed** at 1440×900, 1280×800, 768×1024, and 375×812. It exercises navigation, applicant details, scan details, report action, and horizontal-overflow checks against stubbed API responses.
- `python -m compileall -q jobinja scripts tests`: passed.
- `node --check jobinja/static/dashboard.js`: passed.
- `bash -n start.sh`: passed.
- `tests/browser_employer_fixture.py` and `tests/browser_download_fixture.py`: not run because they require Flask.

The scan-detail API test was added but remains unexecuted because the entire API test module cannot import Flask.

## 7. Frontend fixture benchmark

Environment: Python 3.13.5, Playwright 1.57.0, system Chromium, 5,000 synthetic applications, 50 rows per page, five repeats per viewport.

| Viewport | Median dashboard-ready | Application-list payload | Horizontal overflow |
|---|---:|---:|---:|
| Desktop 1440×900 | 408.05 ms | 11,944 bytes | 0 px |
| Tablet 768×1024 | 330.56 ms | 11,944 bytes | 0 px |
| Mobile 390×844 | 327.82 ms | 11,944 bytes | 0 px |

The fixture used five stubbed API requests and made zero scan-start requests. These measurements do not represent Flask request latency, persistence performance, Railway performance, or production performance.

Evidence: `docs/evidence/product-workspace-benchmark-2026-12-19.json`.

## 8. Product documentation and screenshots

The NOCTA UI/UX principles are applied only as general standards: existing JobInja visual identity, Persian RTL, responsive behavior, accessibility, consistent components, and evidence-based performance work. Music-player-specific features and architecture were not copied.

The Resume Agent specification is mapped in `docs/requirements/RESUME_AGENT_TRACEABILITY.md`. The exposed employer password from the earlier specification was not used, copied, tested, or added to the project. Its owner must rotate it before future authorized access.

- Product modules documented: Overview, Applicants, Scan Management, Evaluation/Rubric, Reports, System Status.
- Current live screenshots: **0**.
- Requested inventory: 11 views.
- Desktop/tablet/mobile live screenshot coverage: none.
- Reason: the Flask application could not start.
- Synthetic browser fixtures are not screenshots and are not represented as live product evidence.

Documentation:
- `docs/product/README.md`
- `docs/product/PRODUCT_WALKTHROUGH.md`
- `docs/product/SCREENSHOT_CATALOG.md`
- `docs/product/screenshots/README.md`

## 9. Git provenance, Windows, integrations, and production safety

- The current workspace has an existing `.git` repository on `feat/jobinja-full-product-completion`, with four commits and starting HEAD `76e8e68325d5e348856786e11fda1e29d2ebb6ff` at the beginning of the 20 December acceptance run.
- The source ZIP does not contain `.git`; the existing workspace history was preserved.
- No remote is configured; no push, PR, merge, or deployment was performed.
- Railway was inspected read-only: the JobInja project has only the `production` environment and `jobinja-flask` service. No development environment exists; no cloud task was run against production and no Railway configuration was changed.
- `start.bat`: static inspection and three static launcher contract tests passed; native Windows execution was not available.
- `start.sh`: shell syntax passed; actual server startup remains blocked by missing Flask.
- Browser employer session: not accessed or verified.
- Jobinja CAPTCHA/login: not attempted.
- Real applicant CVs: none accessed or downloaded.
- Gemini/OpenAI: no real applicant data sent; no external AI calls made.
- n8n workflow file: `active: false`; timezone setting is `Asia/Tehran`. n8n is not installed locally; no local workflow execution or production workflow modification occurred.
- Production scan/schedule: not started or enabled.

## 10. Remaining blockers and next acceptance sequence

1. **Runtime dependencies:** provide the complete Python 3.13 wheelhouse for `requirements-demo.txt` and `requirements-verification.txt`, including Flask 3.1.3, Werkzeug 3.1.9, and Pydantic 2.14.4.
2. Run `scripts/check_demo_environment.py`.
3. Start the actual Flask app and verify HTTP 200 plus static assets.
4. Run the complete pytest suite, including `tests/test_api.py`.
5. Run employer/download Playwright tests against the live Flask server in synthetic mode.
6. Verify real Flask-backed Demo Mode search, details, CV downloads, report generation/download, and persistence across restart.
7. Capture and inspect the 11 genuine product screenshots.
8. Execute `start.bat` on native Windows 11/Python 3.13.

No production access or real employer authorization is required to complete steps 1–8 except the future live Jobinja employer-panel acceptance, which remains a separate operator-authorized task.


## 11. Historical re-verification of the previous release archive (19 December 2026)

This section records a fresh run against the exact release archive named in the current acceptance instruction, rather than relying solely on the earlier report.

### Baseline and Git

- Release archive SHA-256: `909df7716e5cda8555305dcc43c2bc121d488ae4894dc9cf1da6f25e49c44a2a`.
- ZIP CRC/integrity: passed.
- Archive inventory: 119 files.
- All 119 archive files match the existing writable workspace byte-for-byte; no source files were missing or extra.
- The existing `.git` directory was present. The branch and history were independently inspected: `feat/jobinja-full-product-completion`, HEAD `2c53c8183b317bd0c1b7da349a615e207ac7585d`, with the two existing local commits. The working tree was clean before this documentation update. No remote is configured.
- The archive itself contains no `.git` directory; the workspace's Git history was therefore retained rather than recreated.

### Dependency recovery re-check

Four Python 3.13.5 interpreters were inspected. None has Flask or Werkzeug installed. Only the primary interpreter has the three exact document/report packages; its Pydantic version is 2.13.5 rather than 2.14.4. No local wheelhouse, usable pip cache, APT package archive, or configured package mirror was found. A direct package-index request failed due to DNS resolution; a direct-IP HTTPS attempt also failed to connect. See `docs/development/DEPENDENCY_RECOVERY_REPORT.md` for the detailed inventory.

The exact dependency checker still fails for the three direct pins it identifies: missing Flask 3.1.3, missing Werkzeug 3.1.9, and Pydantic 2.13.5 instead of 2.14.4. No requirements were weakened.

### Test and browser re-run

- Full collection: **195 tests collected, 1 collection error**. The error is importing `tests/test_api.py` because Flask is missing. The module contains **32 test functions** that cannot be collected.
- Dependency-independent regression: **193 passed, 1 skipped, 1 deselected, 0 failures**.
- Synthetic product-shell Playwright fixture: passed at 1440×900, 1280×800, 768×1024, and 375×812. This remains a stubbed-API frontend fixture, not a live Flask browser test.
- Python compilation, `node --check jobinja/static/dashboard.js`, and `bash -n start.sh`: passed.
- The actual documented server command was attempted again. It exited with code 1 at `from flask import Flask`, with `ModuleNotFoundError: No module named 'flask'`. No server remained running and no HTTP response was verified.

### Synthetic processing, documents and workbook

The isolated synthetic processing command was run twice against the same directory.

- Two records persisted after both runs, with the same stable keys.
- Both original synthetic resume files remained byte-identical across the two runs.
- The PDF and DOCX both yielded non-empty embedded text (68 and 67 characters respectively).
- The workbook opened successfully with OpenPyXL, one Persian worksheet, 11 columns, one header row and two application rows.
- Both workbook resume hyperlinks are relative paths and resolve to the corresponding archived original files.
- The workbook's cell values and hyperlink targets were semantically identical after regeneration. Its binary SHA-256 changed because XLSX is a ZIP container whose metadata can change between writes; byte-for-byte workbook identity is not claimed.
- The demo output directory had mode `0700`.

This proves the local non-web synthetic pipeline and its repeat behavior. It does **not** prove Flask restart persistence, HTTP Excel download, or browser resume download.

### Remaining product acceptance boundaries

- No actual Flask HTTP route could be exercised.
- No live Flask browser session or genuine current product screenshot could be captured. The eleven-view catalog remains 0/11.
- Employer/download browser tests that import Flask remain blocked.
- n8n is not installed in this runtime; the workflow file is inspectable but could not be run against the local application.
- The execution environment is Linux and has no `cmd.exe`, PowerShell, or Wine; native Windows startup is not verified. `start.bat` was inspected statically.
- The existing six product modules and environment-managed System Status are the documented workspace scope. A separate editable Settings page and generic audit-log module are not specified as mandatory in the current product requirements; scan history remains the operational run history. Neither was added merely to inflate scope.
- No real Jobinja account, applicant CV, Gemini call, production n8n instance, or Railway deployment was accessed or modified.


## 12. Final engineering revalidation — 20 December 2026

This section supersedes earlier historical baseline statements where they differ. The exact current source/evidence archives and the existing Git workspace were rechecked for this mission.

### Authoritative archive and Git baseline

- Source archive: `JobInja-Final-Acceptance-Source-2026-12-19.zip`, 120 entries, 487,943 bytes, SHA-256 `229052f4a6493d50f7ace10012dc1d10cf785c1c41d55e02d7781a11bf6d57ee`; ZIP CRC passed.
- Evidence archive: `JobInja-Final-Acceptance-Evidence-2026-12-19.zip`, 23 entries, 70,934 bytes, SHA-256 `462002a0ccb6e3a0f47eba8600a0e42a08993e66a2a1c692b0cee79a47969c73`; ZIP CRC passed.
- All 120 source archive files match the corresponding working-tree files byte-for-byte before this acceptance-only test fix. The only other files in the workspace at comparison time were generated Python bytecode caches.
- Existing Git branch: `feat/jobinja-full-product-completion`; starting HEAD: `76e8e68325d5e348856786e11fda1e29d2ebb6ff`; four existing commits; working tree was clean before this run; no remote configured.

### Current dependency and environment recovery

- Runtime: Python 3.13.5, Linux x86_64, glibc 2.41.
- The four available Python interpreters were inspected; none has Flask, Werkzeug, or Blinker. The primary interpreter has Pydantic 2.13.5 rather than 2.14.4. PyMuPDF 1.26.7, python-docx 1.2.0, and openpyxl 3.1.5 match.
- No wheel files or project wheelhouse were found in the accessible locations. Pip cache is disabled because its configured directory is not writable. APT package indexes are absent. DNS resolution for PyPI hosts fails, and direct package retrieval failed.
- A read-only Railway inventory found only one environment, `production`, and one service, `jobinja-flask`; no isolated development environment exists. No Railway task was started and no Railway state was modified.
- `scripts/check_demo_environment.py` still fails for missing Flask 3.1.3, missing Werkzeug 3.1.9, and Pydantic 2.13.5 vs required 2.14.4.

### Actual runtime attempt

The real command `python -m jobinja.demo --serve --output-dir /mnt/data/jobinja-final-runtime-attempt --port 3000` exits with code 1 at `from flask import Flask`, raising `ModuleNotFoundError: No module named 'flask'`. A subsequent listener check found no process on port 3000; `curl http://127.0.0.1:3000/` returned status `000` with connection refused. No HTTP 200, API route, HTTP workbook download, or live Flask browser session was verified.

### Regression and browser results

- Full pytest collection: 198 tests collected; one collection error importing `tests/test_api.py` because Flask is missing. The module contains 32 API test functions that remain uncollected.
- Full `pytest -q`: exits during collection with the same error; no full-suite pass is claimed.
- Dependency-independent suite: **196 passed, 1 skipped, 1 deselected, 0 failures**. The skip is the opt-in live Gemini test; the deselected test is Flask-backed.
- The browser fixture initially failed at 768×1024 because the assertion checked the scan run ID before the asynchronous detail response had populated the dialog. The test now waits for that response before asserting. The final rerun passes at 1440×900, 1280×800, 768×1024, and 375×812. All responses are stubbed synthetic fixture responses; this is not live Flask acceptance.
- Python compilation, `node --check jobinja/static/dashboard.js`, and `bash -n start.sh` pass.
- `tests/test_launchers.py`: three static launcher/dependency-manifest contract tests pass; this is not native Windows execution.

### Synthetic pipeline and workbook

The actual non-web Demo Mode pipeline was run twice against `/mnt/data/jobinja-final-mission-demo`. Exactly two fixture records persisted; two original synthetic documents (one PDF, one DOCX) remained in the private archive. The workbook opened with OpenPyXL and contains one Persian worksheet, 11 columns, a header plus two application rows, and two relative CV hyperlinks resolving to the corresponding files within the isolated archive. This proves CLI pipeline repeatability and workbook integrity only; it does not prove Flask process-restart persistence or HTTP downloads.

### Clean-room release-candidate validation

A fresh extraction of the source release candidate was used for an independent validation pass. Python compilation, JavaScript syntax, and POSIX launcher syntax passed. The dependency-independent suite passed **196 tests, with 1 skipped and 1 deselected**. The synthetic browser fixture passed at all four required viewports. The non-web Demo Mode pipeline ran twice from the clean extraction: two fixture records and two original synthetic documents persisted, and the workbook contained one header plus two rows, 11 columns, and two relative CV hyperlinks resolving inside the isolated archive. This is clean-room source/pipeline verification, not a Flask server or process-restart test.

### Screenshots and external integration boundaries

- Current live screenshots: **0/11**. No fixture image is counted as a live screenshot.
- Native Windows execution remains unverified; this environment is Linux and has no Windows shell/runtime.
- The local n8n workflow JSON remains inactive. n8n is not installed here and no local workflow execution was performed.
- No real Jobinja employer session, applicant CV, Gemini request, production scan, production n8n workflow, or Railway deployment was used. The production daily schedule remains disabled.

### Evidence files

Logs and machine-readable results are stored in `docs/evidence/runtime-acceptance-2026-12-20/`. The directory contains dependency-check, full collection, full pytest, independent pytest, browser fixture, startup, and static-check logs plus `acceptance-summary.json`.

## Product extension addendum — 20 December 2026

The workspace now includes two additional modules: Recruitment Postings and Recruitment Pipeline. HR-owned review stages (`new`, `reviewing`, `shortlisted`, `rejected`, `hired`, `on_hold`, `needs_hr_review`) are persisted separately in `workflow.json`, with a 500-character internal note and an authenticated `PATCH /api/applications/<id>/workflow` route. The separate sidecar prevents source re-imports from overwriting recruiter decisions. Verified backups include the sidecar and lock it during snapshots.

The posting list groups imported posting IDs and shows applicant counts and latest application dates. The source does not consistently provide active/closed state or per-posting synchronization timestamps, so the UI explicitly reports those values as unavailable rather than inferring them.

Post-extension verification:

- Dependency-independent regression subset: **210 passed, 1 skipped, 1 Flask-backed test deselected**.
- Targeted workflow, backup, storage, Demo Mode isolation, and wheelhouse recovery tests: **38 passed**.
- Synthetic browser product-shell checks: **passed** at 1440×900, 1280×800, 768×1024, and 375×812, including recruitment posting navigation, pipeline grouping, and HR-stage update interaction.
- Synthetic 5,000-row frontend benchmark (five repeats): median dashboard-ready time 392.17 ms at 1440×900, 344.45 ms at 768×1024, and 322.15 ms at 390×844; 0 px horizontal overflow. This is a stubbed frontend fixture, not a Flask or production benchmark.
- JavaScript syntax, Python in-memory compilation of 63 source/test files, and POSIX launcher syntax: **passed**.
- Full Flask API tests remain unexecuted because Flask 3.1.3 and Werkzeug 3.1.9 are missing and Pydantic 2.14.4 is not installed. The newly added route-level tests are written but not claimed as passed.
- The current `tests/test_api.py` module contains **33 test functions** (including parametrized authorization cases); none could be collected because the module import fails before collection.
- Live Flask HTTP acceptance and current live screenshots remain blocked; the screenshot catalog now contains 13 requested views and 0 current live captures.

See [product-extension acceptance evidence](../evidence/product-extension-acceptance-2026-12-20/README.md).
