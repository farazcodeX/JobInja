# JobInja Product Walkthrough

> Historical build evidence. For the latest verified local runtime and limitations, see [current acceptance](../LOCAL_ACCEPTANCE.md).

## 1. Entry point and navigation

The application is a single-page Flask/Jinja workspace. The main navigation is Persian and RTL. The sidebar exposes eight modules: Overview, Applicants, Recruitment Postings, Recruitment Pipeline, Scan Runs, Evaluation and Rubric, Reports, and System Status. The page content is switched by the `data-page` navigation controls in `jobinja/templates/dashboard.html`, with behavior in `jobinja/static/dashboard.js`.

In Demo Mode the workspace is immediately available and a persistent Demo Mode banner identifies the data as synthetic. In real mode the dashboard template initially presents the access gate; protected API routes require the configured bearer token.

## 2. Executive overview

**Purpose:** Give a recruiter a quick summary of the intake and evaluation workflow.

**Main UI elements:** application and evaluation metrics, latest scan status, HR recruitment-stage counts, and workflow shortcuts.

**Available actions:** navigate to applicants, scans, evaluations, and reports. The overview itself is read-oriented; it should not start a scan merely by loading.

**Backend integration:** `GET /api/dashboard` and `GET /api/scan/status`. The dashboard stage summary is calculated from the independent HR workflow sidecar, not from CV-processing checkpoints.

**Demo Mode:** shows counts from the two synthetic fixture applications. The synthetic scan callback re-runs the fixture pipeline only.

**Real mode:** reports counts from the configured application store. Access remains protected. A configured integration indicator is not proof of live third-party connectivity.

**Limitations:** live dashboard rendering and HTTP behavior were not verified because Flask could not be installed in this runtime.

## 3. Applicant management

**Purpose:** Let recruiters find an application and inspect its source record, CV archive metadata, and evaluation evidence.

**Main UI elements:** searchable applicant table, job/status filters, pagination, row-level detail action, and a detail dialog.

**Available actions:** search, filter, paginate, sort newest/oldest by application date or by score, open a detail record, inspect CV metadata, and request a private CV download. Undated applications and applications without a currently valid score remain after populated records in the corresponding sort.

**Backend integration:**

- `GET /api/applications`
- `GET /api/applications/<application_id>`
- `GET /api/resumes/<application_id>`

**Demo Mode:** contains two synthetic applicants: `نمونه یک` and `نمونه دو`. The generated archive contains a synthetic PDF and a synthetic DOCX. No real CVs are used.

**Real mode:** returns the authorized employer's application records and resolves CV downloads through the private archive path. The endpoint must remain protected and must not expose filesystem paths. PDF extraction reads embedded text and DOCX extraction reads document paragraphs/tables. Scanned/image-only PDFs with insufficient embedded text are flagged for HR review; no OCR engine is currently configured or claimed.

**Limitations:** search/filter/detail/download behavior was not exercised in a live browser during this acceptance attempt.

## 4. Recruitment postings

**Purpose:** Give recruiters a single view of the posting identities represented in imported application data.

**Main UI elements:** posting title, applicant count, latest application date, available description, and a shortcut to the matching applicants.

**Backend integration:** `GET /api/jobs` groups records by the source `job_id`.

**Data integrity rule:** the current intake contract does not consistently expose authoritative active/closed state or per-posting synchronization timestamps. The UI explicitly says those values were not supplied; it does not infer that a posting is active because applicants exist.

**Limitations:** posting creation/editing and live source synchronization are not claimed. The module is an operational view of imported posting identities.

## 5. Recruitment pipeline

**Purpose:** Separate recruiter decisions from technical CV-processing progress.

**Main UI elements:** stage counts, applicant groups, and the stage editor in each applicant detail dialog.

**Supported stages:** new, reviewing, shortlisted, rejected, hired, on hold, and needs HR review.

**Backend integration:** `GET /api/pipeline`, `PATCH /api/applications/<id>/workflow`, and the `review_stage` filter on `GET /api/applications`.

**Persistence:** HR stage and optional internal note are stored in the separate `workflow.json` sidecar, with atomic writes and cross-process locking. Importing the same application again does not overwrite the HR-owned stage.

**Limitations:** stage updates are implemented and covered by workflow-store tests and synthetic browser interaction. The Flask route-level tests remain unexecuted until the pinned Flask runtime is restored.

## 6. Evaluation and HR rubric

**Purpose:** Make evaluation provenance and HR authorization visible to a human reviewer.

**Main UI elements:** evaluation status, score, Persian summary, score rationale, rubric version/fingerprint, provider/model, and approval status.

**Available actions:** inspect evaluation results and rubric criteria/status. The interface is a review surface, not an automatic hiring decision.

**Backend integration:**

- `GET /api/evaluations`
- `GET /api/rubric`
- Applicant detail via `GET /api/applications/<application_id>`

**Demo Mode:** displays synthetic fixture evaluation data and a non-production rubric. Its approval state must not be interpreted as a real HR authorization.

**Real mode:** saved evaluations are revalidated at read time against employer, posting, canonical application identity, rubric version/fingerprint, provider/model, and the current approval registry. Approval registry schema v2 requires an exact `employer_id`; schema v1 is rejected. Missing, mismatched, expired, or revoked approvals suppress stale score content and report exports.

**Limitations:** the Flask-backed approval, expiry, revocation, and workbook regression tests could not execute because Flask is unavailable. The dependency-independent policy tests are separate from route-level acceptance.

## 7. Scan management

**Purpose:** Provide visibility into intake attempts, partial results, verification requirements, and worker interruptions.

**Main UI elements:** latest scan state, persisted scan history, status badges, timestamps, collection counts, and failure/recovery reasons.

**Available actions:** start a scan from the UI, inspect the latest status, review historical attempts, and open a per-run detail dialog showing the run ID, source mode, timestamps, collection counts, resume lineage, and sanitized outcome. In Demo Mode the scan action invokes the synthetic fixture callback only.

**Backend integration:**

- `POST /api/scan`
- `GET /api/scan/status`
- `GET /api/scans`
- `GET /api/scans/<run_id>`

**Demo Mode:** reprocesses only the two synthetic fixture records and writes source-marked scan history to the dedicated demo scan store. Real-mode or unmarked scan history is rejected.

**Real mode:** scan requests use the configured employer collection workflow and must remain operator-authorized. This acceptance task did not run real collection.

**Limitations:** the scan-detail API regression test was added but not executed because Flask is unavailable; the UI interaction was exercised only through the synthetic browser fixture.

## 8. Reports

**Purpose:** Generate a recruiter worklist in Excel from the effective, currently valid application/evaluation view.

**Main UI elements:** report metadata, generation action, and workbook download.

**Available actions:** request report generation and download the resulting `.xlsx` file.

**Backend integration:**

- `GET /api/reports`
- `POST /api/reports/generate`
- `GET /api/export`

**Demo Mode:** a synthetic workbook was generated directly by the demo pipeline and inspected with OpenPyXL. It contains a header row and two synthetic applicant rows, with Persian names, job titles, summaries, scores, and score reasons. Re-running the fixture pipeline preserved two records and regenerated the workbook.

**Real mode:** reports are generated from the currently effective evaluation view so stale or unauthorized scores are not reintroduced through an old workbook. Download authorization remains part of API acceptance.

**Limitations:** the generated file was verified on disk, but the live Flask download endpoint and browser download event were not tested.

## 9. System status

**Purpose:** Show safe configuration indicators for the services and local resources used by the workspace.

**Main UI elements:** storage, CV archive, evaluation provider, HR rubric, browser contract/runtime, employer session, backup destination, and n8n status.

**Available actions:** inspect configuration status. The status view does not imply that a third-party service is reachable merely because a setting exists.

**Backend integration:** `GET /api/system/health`.

**Demo Mode:** external integrations are explicitly unused. The page should not suggest that Jobinja, Gemini, OpenAI, or n8n is active in Demo Mode.

**Real mode:** shows safe configuration indicators. It does not execute external connectivity probes.

**Limitations:** the page was not loaded from a live server; no real integration credentials or sessions were accessed. Configuration remains environment-managed; there is no separate editable Settings page or secret editor in the UI. The scan history is the current operational activity view; a separate general-purpose audit log is not implemented.

## 8. Demo Mode workflow and isolation

The intended browser demonstration is:

1. Start the server with `start.bat` on Windows or `start.sh` on Linux/macOS.
2. Open `http://127.0.0.1:3000`.
3. Confirm the Demo Mode banner.
4. Review the overview metrics.
5. Search and filter the synthetic applicants.
6. Open each detail dialog and inspect CV metadata/evaluation.
7. Inspect scan history and run the synthetic scan action.
8. Review the rubric/evaluation page.
9. Generate and download the Excel report.
10. Restart the server and verify the dedicated demo store remains usable.

**Executed outside the browser:** the demo runner successfully generated two fixture applications, one PDF, one DOCX, and an Excel workbook. The workbook was inspected and confirmed to contain two data rows. Re-running the runner preserved exactly two fixture records.

**Not executed:** the Flask server, browser navigation, HTTP API requests, CV download route, Excel download route, and restart-through-web acceptance. These require the missing Flask runtime dependencies.

## 9. Responsive and accessibility review

The frontend has responsive CSS and navigation controls, but the requested desktop/tablet/mobile visual review could not be performed against the real application. Existing synthetic frontend fixture measurements are not live-server evidence and are intentionally not presented as acceptance screenshots.

## 10. Safety boundary

This acceptance attempt used only the local synthetic fixture pipeline. It did not access Jobinja, download real CVs, call Gemini/OpenAI, change n8n workflows, activate schedules, alter production credentials, or deploy services.


## 11. Security and reliability corrections in the recovered source pass

The local source review added focused protections and regression tests:

- Archived CV resolution rejects redirected archive roots and symlink/junction components, including paths that resolve outside the private CV root.
- JSON application storage rejects redirected store files, lock files, and existing redirected parent components before reading or writing.
- Private application/browser data directories reject redirected path components and are checked for per-user permissions.
- Excel report generation rejects symlinked destination files and parent directories.
- Gemini cache storage uses the same private-directory policy.
- HR approval registry schema v2 binds approvals to the exact employer ID in addition to posting, rubric fingerprint/version, provider, and model.

These corrections were covered by dependency-independent synthetic regression tests. Flask route-level tests remain unexecuted because the exact Flask/Werkzeug runtime is unavailable.
