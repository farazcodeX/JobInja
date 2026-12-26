# JobInja

> Start with [current local acceptance and release instructions](docs/LOCAL_ACCEPTANCE.md). Earlier runtime reports and screenshots describe previous builds.

JobInja is a Persian-first HR workspace for collecting authorized Jobinja applications, archiving original CVs, reviewing evidence-based evaluations, and preparing Excel reports for human recruiters.

The application keeps its existing Flask, Playwright, JSON storage, Gemini/OpenAI provider, Excel, and n8n architecture. The web workspace is a lightweight HTML/CSS/vanilla-JavaScript frontend. The supplied NOCTA guide is applied only as transferable design/accessibility standards; the supplied Resume Agent specification is mapped to the existing intake, evaluation, and reporting pipeline.

## Product and runtime documentation

- [Product documentation and walkthrough](docs/product/README.md)
- [Live screenshot catalog](docs/product/SCREENSHOT_CATALOG.md)
- [Dependency recovery report](docs/development/DEPENDENCY_RECOVERY_REPORT.md)
- [Runtime recovery and acceptance report](docs/product/RUNTIME_ACCEPTANCE_REPORT.md)
- [Historical machine-readable acceptance evidence](docs/evidence/runtime-acceptance-2026-12-20/README.md)
- [Adopted UI/UX and accessibility standard](docs/design/JOBINJA_UI_UX_STANDARD.md)
- [Resume Agent requirements traceability](docs/requirements/RESUME_AGENT_TRACEABILITY.md)

## What the application provides

- **Overview:** applicant and evaluation counts, latest scan status, and workflow shortcuts.
- **Applicants:** search, job/processing/recruitment-stage filters, pagination, applicant details, CV metadata, evidence, internal HR notes, and private CV downloads.
- **Recruitment postings:** imported and locally created postings with applicant counts, local edit/archive controls, and authenticated PDF/DOCX intake for active local postings. Active/closed state is explicitly shown as unavailable when the source does not provide it.
- **Recruitment pipeline:** a persistent HR-owned stage per applicant (new, reviewing, shortlisted, rejected, hired, on hold, or needs HR review), separate from the technical CV-processing checkpoint.
- **Scan history:** persisted scan attempts, partial results, verification requirements, and failure reasons.
- **Evaluation review:** evaluation status and rubric version/fingerprint, with HR approval status. Approval registry schema v2 binds each approval to the exact employer ID as well as posting, rubric fingerprint/version, provider, and model.
- **Reports:** generate and download the Excel worklist. Scores whose current approval is missing, expired, revoked, or mismatched are omitted.
- **System status:** safe configuration indicators for storage, archive, evaluation provider, HR rubric, browser contract, backup destination, HR share, and n8n. A configured indicator does not imply a live connectivity test.

All real applicant data and original CVs remain in the configured private data directory. Evaluation summaries and scores support human review; they are not automatic hiring decisions.

See [the 20 December 2026 product-extension release-candidate report](docs/RELEASE_CANDIDATE_2026-12-20.md) for implemented scope, verification evidence, and remaining runtime acceptance blockers.

## Start the isolated Demo Mode

Demo Mode is the recommended first run and presentation path. It uses synthetic applicants and locally generated PDF/DOCX examples. It does not call Jobinja, Gemini, OpenAI, or n8n and cannot access real-mode application records. It binds only to `127.0.0.1`.

### Windows

1. Install Python 3.13 and enable the Python Launcher.
2. Double-click `start.bat`.
3. Wait for the startup message.
4. Open <http://127.0.0.1:3000>.
5. Use the sidebar to explore applicants, recruitment postings, the HR pipeline, scan history, evaluations, reports, and system status.
6. Press `Ctrl+C` in the terminal window to stop the server.

The launcher creates `.venv` only when it does not exist. It checks every exact Demo Mode package pin, reports missing or mismatched distributions by name, and installs only when validation fails. It does not reinstall packages on every launch. The launcher also refuses to start a second local server when port 3000 is occupied. If a local `wheelhouse/` directory exists, it installs from that directory without contacting the network.

### Linux / macOS

```bash
chmod +x start.sh
./start.sh
```

Open <http://127.0.0.1:3000> and stop the process with `Ctrl+C`.

### Demo isolation

The default demo data directory is `data/demo`. It is created with per-user private permissions; redirected path components are rejected. The demo runner refuses to start if it detects real-mode application stores, scan history, browser session material, or unrecognized existing files in that directory. Use a new dedicated directory if the safety check refuses startup.

Demo applicants, documents, scores, and workbook content are synthetic. The UI displays a persistent Demo Mode banner. The scan button reruns the synthetic fixture pipeline only. Demo scan history is source-marked and rejects unmarked or real-mode scan records; use a new dedicated demo directory if an older unmarked scan store is present.

## Dependencies

- Python 3.13 is the pinned development target.
- Demo Mode: `requirements-demo.txt`.
- Real API runtime: `requirements.txt`.
- Browser collection: `requirements-browser.txt`.
- Verification suite: `requirements-verification.txt`.

Install manually:

```bash
python -m venv .venv
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

python -m pip install -r requirements-demo.txt
python scripts/check_demo_environment.py
```

For an offline workstation, download the exact pinned wheels on a connected machine using the same Python minor version and operating-system/architecture:

```bash
python -m pip download --only-binary=:all: --dest wheelhouse -r requirements-demo.txt
```

Transfer `wheelhouse/` to the offline workstation and install without contacting a package index:

```bash
python -m pip install --no-index --find-links wheelhouse -r requirements-demo.txt
```

For real API and evaluation tests, use the complete pinned sets rather than the Demo Mode subset:

```bash
python -m pip install -r requirements-verification.txt
python -m playwright install chromium
```

Do not substitute package versions or remove declared dependencies to make tests collect.

## Real mode: authorized configuration only

Real mode is separate from Demo Mode. It requires a private API token and an explicitly configured intake source. Do not copy real applicant data into `data/demo`.

Set environment variables through the local operating system or an approved secret manager. `.env.example` documents variable names; the application does not automatically load `.env` files.

Required for the protected Flask API:

- `JOBINJA_API_TOKEN`: private bearer token.
- `JOBINJA_DATA_DIR`: private application data directory.
- `JOBINJA_MANIFEST` **or** `JOBINJA_EMPLOYER_CONTRACT` plus `JOBINJA_BROWSER_STATE`.

For example, PowerShell:

```powershell
$env:JOBINJA_DEMO_MODE = "0"
$env:JOBINJA_API_TOKEN = "<generate-a-private-random-token>"
$env:JOBINJA_DATA_DIR = "data/jobinja"
$env:JOBINJA_MANIFEST = "private-export/manifest.json"
python -m flask --app jobinja.api:create_app run --host 127.0.0.1 --port 3000
```

Linux/macOS:

```bash
export JOBINJA_DEMO_MODE=0
export JOBINJA_API_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export JOBINJA_DATA_DIR="data/jobinja"
export JOBINJA_MANIFEST="private-export/manifest.json"
python -m flask --app jobinja.api:create_app run --host 127.0.0.1 --port 3000
```

The dashboard sends `Authorization: Bearer <JOBINJA_API_TOKEN>` in memory only. It does not persist the token in browser storage.

### Jobinja employer browser

Employer credentials must never be loaded from a DOCX or other project document. `JOBINJA_CREDENTIAL_DOCX` is rejected. Use a visible operator sign-in or secure runtime environment injection; rotate any password previously disclosed in the supplied employer brief before future live access. Install `requirements-browser.txt` and follow [the browser runner runbook](docs/development/JOBINJA_BROWSER_RUNNER.md). Use only an authorized employer account and private browser state. CAPTCHA, MFA, and anti-bot verification must be completed by the operator. JobInja must not bypass these controls.

### Gemini / OpenAI and HR approval

External evaluation of real CV text is disabled unless the relevant provider, model, privacy authorization, and exact HR approval are configured.

- `JOBINJA_BROWSER_AI_AUTHORIZED=0` is the safe default for browser-collected CVs.
- `GEMINI_API_KEY` / `OPENAI_API_KEY` are private provider credentials.
- `JOBINJA_GEMINI_MODEL` / `JOBINJA_OPENAI_MODEL` select one provider/model.
- `JOBINJA_RUBRIC_APPROVALS` points to a private approval registry.
- Every official score must match the current posting ID, rubric version and SHA-256 fingerprint, provider, model, approval timestamp, expiry, and revocation state.

The API revalidates saved evaluations before returning applicant scores/details, evaluation listings, rubric status, dashboard metrics, or Excel exports. Invalidated scores are withheld. A missing or invalid rubric/approval blocks official evaluation. Do not send real CVs to an external provider without explicit organizational approval.

See [HR evaluation approval](docs/HR_EVALUATION_APPROVAL.md).

## API modules

All `/api/*` endpoints require bearer authentication in real mode.

| Endpoint | Purpose |
|---|---|
| `GET /api/dashboard` | Real-time aggregate counts from the application store |
| `GET /api/applications` | Search, filter, sort, and bounded pagination |
| `GET /api/applications/<id>` | Applicant details and only currently approved evaluation |
| `PATCH /api/applications/<id>/workflow` | Persist an HR-owned recruitment stage and optional internal note |
| `GET /api/jobs` | List imported and local posting identities and applicant counts; does not invent external active/closed state |
| `POST /api/jobs`, `PATCH /api/jobs/<key>`, `DELETE /api/jobs/<key>` | Create, edit, archive, or delete an empty local posting |
| `POST /api/jobs/<key>/applicants` | Authenticated manual PDF/DOCX upload for an active local posting |
| `GET /api/pipeline` | Return persisted HR-stage counts and applicant lists |
| `POST /api/employer/intake` | Trusted completed original handoff into the same scan pipeline; see [M1 acceptance](docs/RESUME_PIPELINE_M1.md) |
| `POST /api/scan` | Start or resume the configured intake process |
| `GET /api/scan/status` | Read the latest or selected scan state |
| `GET /api/scans` | Recent persisted scan history |
| `GET /api/scans/<run_id>` | Details for one persisted scan attempt |
| `GET /api/evaluations` | Evaluation status with invalid scores withheld |
| `GET /api/rubric` | Current rubric and HR approval status |
| `POST /api/rubric/decision` | Separate HR administration token required to revise, approve or revoke |
| `GET /api/reports` | Current report metadata |
| `POST /api/reports/generate` | Rebuild Excel using currently valid evaluations; publish to the configured HR share in real mode |
| `GET /api/export` | Download the protected Excel report |
| `GET /api/export/bundle` | Download portable ZIP containing Excel and its linked originals |
| `GET /api/resumes/<id>` | Download the original CV for that application |
| `GET /api/system/health` | Safe configuration status; no secret values |

Pagination uses `limit` (1–100) and `offset`. Applicant sorting supports `date_asc`, `date_desc`, `score_asc`, and `score_desc`; records without dates or valid scores remain at the end of the relevant ordering. The `review_stage` filter applies to HR workflow state, not the technical processing status. HR workflow state is stored in the separate `workflow.json` sidecar so source re-imports cannot overwrite recruiter decisions. Scan execution is asynchronous; an HTTP timeout is not proof of failure. Retain the returned run ID and poll its status.

## Reports and private storage

Original CVs and generated workbooks are stored under `JOBINJA_DATA_DIR`. Use one private data directory per configured employer; a conflicting employer record makes data APIs fail closed. Never repurpose an existing employer directory for another account.

To deliver reports to an authorized HR share, set `JOBINJA_HR_SHARE` to an existing absolute directory mounted on the worker (for example, `/mnt/hr-share` on Linux or a Windows UNC path such as `\\server\HR`). It must be separate from private storage and browser state, with no symlink/junction components. An authorized scan or explicit Generate Report operation copies the linked originals and replaces the workbook last. A failed publication does not delete private records or overwrite conflicting originals. Extract the portable ZIP before opening its relative links. The System Status write probe cannot certify HR workstation access: verify permissions and every link from an HR client. Previously exported copies do not automatically change after approval revocation; regenerate/publish and manage retained copies under HR policy.

The API does not expose filesystem paths. Resume access is tied to a canonical application ID and protected by bearer authentication.

Generate and verify backups:

```bash
python scripts/jobinja_backup.py backup --data-dir "$JOBINJA_DATA_DIR" --destination "$JOBINJA_BACKUP_DIR"
python scripts/jobinja_backup.py verify /path/to/backup.zip
python scripts/jobinja_backup.py restore /path/to/backup.zip /tmp/jobinja-restore-check
```

Restore always targets a new isolated directory. A second folder on the same filesystem is not an independent disaster-recovery backup.

## n8n

The checked-in workflow uses the Flask API's asynchronous start/status contract. Configure its API origin and the existing Header Auth credential with header name `Authorization` and value `Bearer <JOBINJA_API_TOKEN>`. Never put tokens in workflow JSON or notes. Keep the production schedule disabled until live acceptance and explicit release approval.

## Tests and verification

```bash
python -m pytest -q
```

Run the local synthetic dashboard browser benchmark:

```bash
python scripts/benchmark_dashboard_fixture.py --rows 5000 --repeats 5 --chromium /path/to/chromium
```

The browser benchmark uses synthetic API fixtures; it is not a production Flask/Railway measurement. Live Jobinja, Gemini, and n8n acceptance must be reported separately.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Dashboard redesign](docs/DASHBOARD_REDESIGN.md)
- [Product workspace and API map](docs/PRODUCT_WORKSPACE.md)
- [Local product build and verification report](docs/development/PRODUCT_BUILD_REPORT.md)
- [HR evaluation approval](docs/HR_EVALUATION_APPROVAL.md)
- [Browser runner](docs/development/JOBINJA_BROWSER_RUNNER.md)
- [Optimization operations](docs/OPTIMIZATION_OPERATIONS.md)
- [Resume pipeline M1: acceptance and handoff](docs/RESUME_PIPELINE_M1.md)
- [Production handoff](docs/PRODUCTION_HANDOFF.md)

## Security and production safety

Never commit `.env`, provider keys, bearer tokens, browser profiles, CV files, or private manifests. Do not disable TLS verification or bypass CAPTCHA/MFA. Do not activate production n8n scheduling or deploy without explicit authorization.
