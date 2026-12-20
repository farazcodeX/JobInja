# JobInja optimization operations

## Persistent-data backup

Set `JOBINJA_DATA_DIR` to the persistent application data directory and `JOBINJA_BACKUP_DIR`
to an existing destination outside that directory. For disaster recovery, configure the latter
on a separately managed filesystem or object-storage mount; a directory on the same Railway
volume is only a local verified copy, not an independent backup.

```bash
python scripts/jobinja_backup.py backup
python scripts/jobinja_backup.py verify /path/to/backup.zip
python scripts/jobinja_backup.py restore /path/to/backup.zip /path/to/isolated-restore
```

Restore always targets a new isolated directory. Inspect the restored files and application
manifest before planning any production recovery. Never point restore at the live data directory.
The backup excludes environment files, browser authentication state, partial downloads and
other transient/session material. It records per-file SHA-256 digests and an archive checksum.
A successful local verification does not establish off-volume durability.

## Gemini evaluation and caching

Gemini evaluation remains opt-in for browser-collected applicant CVs. Keep
`JOBINJA_BROWSER_AI_AUTHORIZED=0` until the employer's HR/privacy owners have explicitly
approved external CV processing. Configure `JOBINJA_RUBRIC_APPROVALS` to a private,
permission-restricted approval registry. Each schema-v2 approval must bind the exact employer ID, posting ID, rubric version and
fingerprint, provider, model, approver and timezone-aware approval time. Schema-v1 approvals
are rejected because they were not employer-scoped; reissue them after HR review. Optional
`expires_at` and `revoked_at` timestamps are enforced; future, expired and revoked approvals block
official scoring.

The optional `CachedEvaluationProvider` stores validated assessment results in a private
SQLite cache. Its cache key includes employer scope, provider, model, instruction hash and
input hash (which includes the rubric and CV text); unscoped calls bypass the cache. A prompt,
rubric, model, CV or employer-scope change therefore invalidates reuse. Provider usage metadata
is logged when Gemini supplies it; cache hits do not create a provider request.

## API and n8n authentication

Set `JOBINJA_API_TOKEN` only in the deployment secret manager. Configure the n8n HTTP Header
Auth credential with header name `Authorization` and value `Bearer <the same token>`.
Do not place the token in workflow JSON or node notes. The API protects `/api/*`; missing,
malformed and incorrect bearer values receive HTTP 401. The workflow must retain the exact
`run_id` returned by `POST /api/scan` and pass it to `GET /api/scan/status?run_id=...`.
Do not activate the daily schedule until the owner explicitly approves it.

## Browser verification and resume

Use the authorized employer browser profile and operator-assisted verification. CAPTCHA,
MFA and anti-bot controls must be completed by the authorized operator; never bypass them.
When verification is required, complete it in the authorized browser and resume the existing
scan rather than starting a duplicate scan. Treat only a verified archived CV linked to the
intended employer/posting/application identity as a successful download.

## Environment variables

Required or relevant names (values must remain private):
- `JOBINJA_API_TOKEN`
- `JOBINJA_DATA_DIR`
- `JOBINJA_BACKUP_DIR`
- `GEMINI_API_KEY`
- `JOBINJA_GEMINI_MODEL`
- `JOBINJA_GEMINI_CACHE_MAX_ENTRIES`
- `JOBINJA_BROWSER_AI_AUTHORIZED`
- `JOBINJA_RUBRIC_APPROVALS`
- `JOBINJA_EMPLOYER_CONTRACT`
- `JOBINJA_BROWSER_STATE`
- `JOBINJA_EMPLOYER_ID`

## Production acceptance checklist

- [ ] Independent backup destination is configured and a backup is verified there.
- [ ] A restore is verified in an isolated directory.
- [ ] HR/privacy approval and exact rubric/model approval are present before real CV evaluation.
- [ ] Bearer-authenticated start/status calls are verified against production without starting a scan.
- [ ] n8n workflow credential is configured; daily schedule remains disabled pending approval.
- [ ] Authorized operator confirms employer session and any required verification.
- [ ] One explicitly approved live intake is checked end-to-end before routine scheduling.
- [ ] Dashboard latency and payload sizes are measured against a recorded baseline.

## Reproducible development environment

The project pins runtime, test and browser dependencies in `requirements*.txt`.
Use Python 3.13 and install the verification set in a clean virtual environment:

```bash
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-verification.txt
python -m playwright install chromium
python -m pytest -q
```

For an offline workstation, download the exact pinned wheels on a connected machine
using the same Python minor version and platform:

```bash
python -m pip download --only-binary=:all: --dest wheelhouse -r requirements-verification.txt
```

Transfer `wheelhouse/` to the offline workstation, then install without contacting an
index:

```bash
python -m pip install --no-index --find-links wheelhouse -r requirements-verification.txt
```

If a pinned wheel is unavailable for the target platform, do not silently substitute a
version. Resolve the platform-specific wheel on a connected build machine or obtain an
approved dependency-lock update before running the full suite.

## Evaluation approval enforcement paths

- Dashboard/API scans validate every configured posting rubric against the private
  approval registry before constructing a provider. The same scan function is used for
  browser intake, manifest intake, background execution, and resume/replay.
- The standalone manifest-import CLI independently validates the exact OpenAI approval
  before constructing its provider. Missing, invalid, future, expired or revoked approvals
  leave evaluation blocked.
- A provider/model approval failure also blocks the current evaluation view for records
  with previously saved results; an expired or revoked approval must not leave a stale score
  presented as current. A subsequent valid approval can make a matching saved result visible again.
- The low-level `evaluate_resume` function validates provider evidence and rubric structure;
  it is not itself an authorization boundary. Production entry points must pass through
  the approval-gated orchestration paths above. Synthetic fixture/demo providers are not
  production evaluation paths.

## Dashboard fixture baseline (2026-12-19, rerun)

Reproduce the browser-only fixture measurement with:

```bash
python scripts/benchmark_dashboard_fixture.py --rows 5000 --repeats 5 --chromium /usr/bin/chromium
```

Measured with Python 3.13.5, Playwright 1.57.0 and system Chromium. These are medians
from five local synthetic runs using the actual dashboard HTML/CSS/JavaScript and a
stubbed in-page API contract; they are not Flask, Railway, or production API timings.

| Viewport | Dashboard ready median | API calls | Listing payload | Horizontal overflow |
|---|---:|---:|---:|---:|
| 1440 × 900 | 408.05 ms | 5 | 11,944 bytes / 50 rows | 0 px |
| 768 × 1024 | 330.56 ms | 5 | 11,944 bytes / 50 rows | 0 px |
| 390 × 844 | 327.82 ms | 5 | 11,944 bytes / 50 rows | 0 px |

The initial dashboard load performs one dashboard request, one paginated listing request,
one read-only workbook `HEAD` request, one read-only scan-status request, and one scan-history
request. The fixture observed zero scan-start requests. Actual API query latency and JSON-store
scaling require the pinned Flask runtime and are not measured by this fixture. The latest
benchmark output is retained at `docs/evidence/product-workspace-benchmark-2026-12-19.json`.


## Product workspace and local demo

The Persian HR workspace includes Overview, Applicants, Scan History, Evaluations/Rubric, Reports, and System Status modules. See [Product Workspace](PRODUCT_WORKSPACE.md) for the API map and read-time approval gate.

Start the isolated synthetic demo with `start.bat` on Windows or `./start.sh` on Linux/macOS. Demo Mode binds to loopback, refuses known real-mode data directories, and uses no external services. Its dedicated dependency set is `requirements-demo.txt`.

## Latest frontend fixture measurement

Reproduce the 2026-12-19 synthetic browser benchmark:

```bash
python scripts/benchmark_dashboard_fixture.py --rows 5000 --repeats 5 --chromium /usr/bin/chromium
python tests/browser_product_shell_fixture.py --chromium /usr/bin/chromium
```

The benchmark measured median dashboard-ready times of 408.05 ms (1440x900), 330.56 ms (768x1024), 327.82 ms (390x844) with 5,000 synthetic rows and 50 rendered rows. It made five stubbed API requests, transferred 11,944 bytes for the application page, showed no horizontal overflow, and issued no scan-start request. The product-shell fixture exercises all eight modules at 1440, 1280, 768, and 375 px widths.

These are frontend-only fixture results. They do not measure Flask, persistent storage, external services, or production performance. See `docs/evidence/product-workspace-benchmark-2026-12-19.json`.

## Engineering and AI tool-cost discipline

These JobInja-specific rules adopt the supplied optimization guide without importing unrelated music-streaming architecture:

- Preserve the existing Flask, Playwright, provider, storage and report contracts. Reuse shared validation and scoring; never add a second processing path for downloaded files.
- Inspect the smallest relevant source and regression tests; batch independent reads, avoid repeated unchanged-file scans, and do not regenerate existing verified evidence.
- Keep provider requests bounded, scoped and deduplicated. Reuse only validated assessments whose identity, original, rubric, provider and model still match. Retry transient errors within the configured bounds.
- Iterate on focused tests; run the necessary final regression and acceptance suite. Report measured results, external dependencies and unresolved blockers separately; never classify a mock result as a live model invocation.
- Keep browser sessions, original CVs, applicant metadata, secrets, private manifests and real evaluation results outside Git. Store only sanitized synthetic fixtures and aggregated execution evidence.
