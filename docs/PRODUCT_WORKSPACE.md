# JobInja Product Workspace

## Scope

The web client is a Persian-first, RTL HR workspace implemented with the existing Flask/Jinja, CSS, and vanilla JavaScript stack. It deliberately retains the existing indigo/warm-neutral visual identity and central CSS tokens rather than importing another product's brand system.

## Workspace modules

| Module | Frontend | Backend contract |
|---|---|---|
| Overview | Real aggregate metrics, latest scan, workflow shortcuts | `GET /api/dashboard`, `GET /api/scan/status` |
| Applicants | Search, job/processing/recruitment-stage filters, pagination, detail modal, private CV download, HR stage and note editor | `GET /api/applications`, `GET /api/applications/<id>`, `PATCH /api/applications/<id>/workflow`, `GET /api/resumes/<id>` |
| Recruitment postings | Imported posting identities, applicant counts, latest application date, source provenance; unknown posting state is disclosed rather than inferred | `GET /api/jobs` |
| Recruitment pipeline | Persistent HR-owned stage counts and applicant groups, independent of technical processing checkpoints | `GET /api/pipeline`, `PATCH /api/applications/<id>/workflow` |
| Scans | Persisted newest-first run history, state and error details | `GET /api/scans`, `POST /api/scan`, `GET /api/scan/status` |
| Evaluations | Current score/status, rubric version/fingerprint, approval reason | `GET /api/evaluations`, `GET /api/rubric` |
| Reports | Report metadata, generation, protected workbook download | `GET /api/reports`, `POST /api/reports/generate`, `GET /api/export` |
| System | Safe service configuration indicators | `GET /api/system/health` |

All API routes remain bearer-protected in real mode. The system page reports configuration state only; it does not claim that a third-party service is reachable merely because settings exist.

## HR workflow persistence

Recruiter-owned decisions are stored separately from imported application snapshots in `workflow.json`. This avoids a re-import resetting the review stage. Supported stages are `new`, `reviewing`, `shortlisted`, `rejected`, `hired`, `on_hold`, and `needs_hr_review`. An optional internal note is limited to 500 characters. The workflow store uses the same atomic replacement, path-redirection checks, and cross-process lock strategy as application storage.

Verified data backups include `workflow.json` and acquire its lock alongside the application and scan locks before taking a consistent snapshot.

The posting list groups by the source `job_id`. The current intake contract does not consistently supply an authoritative active/closed posting state or per-posting synchronization timestamp. The UI therefore reports those fields as unavailable rather than guessing.

## Read-time evaluation approval gate

Saved scores are not automatically trusted because they were valid when first written. Before a score is returned in dashboard aggregates, applicant lists, applicant details, evaluation listings, or Excel reports, the API compares the stored evaluation with the currently configured job rubric and current approval registry.

The check requires:
- Exact posting/job identity.
- Exact rubric version and SHA-256 fingerprint.
- Exact canonical application identity.
- Exact currently selected provider and model.
- A valid, effective, non-expired, non-revoked HR approval.

If any check fails, the response exposes a blocked evaluation state and reason but no score or evaluation body. Excel reports are regenerated from this effective view, so an old workbook cannot bypass a later approval revocation. When the exact approval becomes valid again, the saved result may be shown again if every other binding still matches. Migration-conflict records remain blocked.

The check is read-only: it does not rewrite the persisted application record.

## Isolated Demo Mode

`jobinja.demo.create_demo_app` enables Demo Mode only for a dedicated local data directory. It:
- Creates two synthetic applications and synthetic PDF/DOCX examples.
- Uses an in-process fixture evaluator.
- Makes no Jobinja, Gemini, OpenAI, or n8n requests.
- Refuses directories containing recognized real-mode stores, browser session material, or non-fixture records.
- Binds the demo server to `127.0.0.1`.
- Allows API access without a secret only when the request originates from the loopback interface.
- Displays a persistent Demo Mode banner.

Demo Mode uses `data/demo` by default. It must not be pointed at the real `JOBINJA_DATA_DIR`.

## Local startup

- Windows: double-click `start.bat`.
- Linux/macOS: run `./start.sh`.

The launchers create `.venv` only when absent and install `requirements-demo.txt` only when the required imports are missing. The demo dependency set omits the OpenAI SDK because synthetic mode does not need it. The launchers do not overwrite an existing environment or silently downgrade package pins.

## Design and performance governance

The interface follows the supplied design guidance's general principles: a single token source, restrained visual hierarchy, reusable controls, accessible focus, responsive navigation, reduced-motion support, and no dead navigation controls. Music-specific NOCTA components and identity are not copied.

Performance is measured with `scripts/benchmark_dashboard_fixture.py` and `tests/browser_product_shell_fixture.py`. The saved benchmark is a local synthetic frontend measurement only. It is not a Flask/API or production measurement.

## Known limitations

- The current storage model persists the latest evaluation, not a complete versioned evaluation history.
- The system-status page shows safe configuration indicators; it does not execute external connectivity probes.
- The local environment used for this implementation does not have Flask installed, so Flask API integration tests and a live local server launch could not be executed here.
- No Windows execution was available; `start.bat` was reviewed but not executed on Windows.
- Real Jobinja collection, live Gemini evaluation, production n8n, and Railway deployment were not tested or performed.
