# JobInja Resume Agent — Requirements Traceability

## Source and security boundary

This document maps the supplied Jobinja Resume Agent specification to the existing JobInja implementation. The uploaded employer brief contained a plaintext password. That password is treated as compromised: it was not read into the application, used, copied, tested, logged, or included in this repository. The account owner must rotate it before any future live access.

The application must use an authorized operator-created browser session or secure runtime environment injection. `JOBINJA_CREDENTIAL_DOCX` ingestion has been disabled. Interactive sign-in remains available through the visible Playwright CLI and its password prompt. CAPTCHA, MFA, anti-bot controls, TLS checks, and rate limits must not be bypassed.

## Functional traceability

| Requirement | Existing implementation | Status and acceptance boundary |
|---|---|---|
| Daily scan orchestration | `POST /api/scan`, persisted `ScanRuns`, inactive `workflows/jobinja-daily-scan.json` with 09:00 Asia/Tehran trigger | Implemented; workflow remains inactive and production schedule is not enabled. |
| Authorized employer-panel access | `jobinja/browser_agent.py`, `jobinja/daily.py`, `scripts/jobinja_browser.py` | Implemented with visible operator sign-in and protected-page verification; live employer authentication is not verified in this acceptance run. |
| Posting discovery | `BrowserContract.navigation.postings` and `EmployerBrowser` | Contract-driven; requires a verified private employer UI contract. |
| Applicant discovery | `EmployerBrowser`, `collect_employer` | Contract-driven; no live application discovery was run. |
| Canonical identity | Application identity is scoped by employer, posting, and application IDs in `jobinja/storage.py` | Implemented and covered by collection/storage regression tests. |
| Deduplication | `JsonApplicationStore` canonical keys and idempotent collection checkpoints | Implemented; synthetic repeat-run evidence remains two canonical records, with no duplicate row. |
| CV availability | Browser adapter and processing issue states | Implemented; missing/failed originals are not reported as successful downloads. |
| Original CV acquisition | Playwright download adapter, preview-to-application matching, digest verification | Implemented; real live download is not part of this acceptance run. |
| Secure storage | Private per-user data directories, hashed archive names, atomic writes, digest validation | Implemented and covered by local security tests. |
| PDF/DOCX extraction | `jobinja/resume.py` using PyMuPDF and python-docx | Implemented; extraction failures remain reviewable states. |
| HR rubric | `JobRubric` with weighted criteria and posting-description binding | Implemented; the actual company-approved rubric is an external business input and is not invented here. |
| Approval enforcement | Schema-v2 employer-scoped approval registry | Implemented; binds employer, posting, version, fingerprint, provider, model, approval time, expiry, and revocation. |
| AI evaluation | `evaluate_resume`, Gemini/OpenAI providers, strict response schema | Implemented; external evaluation is blocked without valid approval and explicit authorization. No real CV was sent to an AI provider. |
| Persian summary | `ProviderAssessment.summary_fa` requires 2–3 Persian sentences | Implemented and schema-validated. |
| Score and reason | Weighted rubric score constrained to 0–100; `score_reason_fa` requires one Persian sentence | Implemented and schema-validated. |
| Missing information | Insufficient-evidence criteria populate `missing_criterion_ids` | Implemented and surfaced in applicant details and Excel. |
| Evaluation persistence | Application checkpoint store | Implemented; official score remains subject to read-time approval revalidation. |
| Excel report | `jobinja/reporting.py` | Implemented with one row per persisted application and eleven columns. |
| Shared HR folder | `JOBINJA_HR_SHARE` and `jobinja/publication.py` | Optional; copies only linked originals and workbook into an existing authorized directory, preserving relative `resumes/` links. Must be configured on the service host. |
| Scan status | `GET /api/scan/status`, `GET /api/scans`, `GET /api/scans/<run_id>` | Implemented with persisted run IDs and outcomes; live n8n verification remains outstanding. |
| Error/retry/recovery | Checkpoints, partial/failed/verification-required outcomes, resumable processing | Implemented and covered by synthetic/local tests; no live CAPTCHA recovery was exercised. |
| HR operational review | Persian dashboard modules for applicants, scans, evaluation/rubric, reports, and system status | Implemented; Flask-backed runtime acceptance is blocked by dependencies. |

## Excel contract

The workbook includes the six business fields required by the specification and additional audit columns:

1. Applicant name.
2. Job title.
3. Relative hyperlink to the original archived CV (when present).
4. Persian summary.
5. Score, only when the current evaluation is valid.
6. One-sentence score reason.
7. Missing information/criteria.
8. Application date.
9. Processing status.
10. Evaluation status.
11. Evaluation block/review reason.

The workbook is generated from persisted application records. When `JOBINJA_HR_SHARE` is configured, the publisher copies the workbook and only the originals referenced by those records, preserving the relative `resumes/` folder structure. It rejects conflicting originals and verifies copied-file digests. The HR share must be a separate, existing, authorized directory; it is not automatically created or made public.

## External inputs that remain required

- A real, versioned HR-approved rubric for each posting, including criteria and weights.
- An employer-approved browser contract describing observed selectors, protected URL, and stable applicant/posting identity attributes.
- An authorized employer browser session completed by an operator.
- Explicit organizational authorization for external AI processing of real CVs, plus an approved provider/model and private provider credential.
- An existing private HR shared directory if the workbook and originals must be published to a shared folder.
- Written permission and rate-limit policy for automated employer-panel collection.

These are business/security inputs, not values to invent. Their absence blocks live evaluation or live collection as appropriate, but does not block synthetic Demo Mode.

## Safe operational sequence

1. Rotate the exposed employer password with the account owner; do not reuse the disclosed value.
2. Complete operator sign-in in the visible browser and verify a protected employer page.
3. Store the resulting browser profile and contract outside the repository in a private per-user directory.
4. Obtain and approve the actual rubric through HR; record the exact employer, posting, version, fingerprint, provider, and model.
5. Keep real-CV AI authorization disabled until the organization explicitly approves the data flow.
6. Run one explicitly approved application in a controlled environment and verify identity, original-file digest, persistence, retry, and deduplication.
7. Validate n8n bearer authentication from the production n8n runtime using read-only status first.
8. Enable the daily schedule only after all live acceptance gates and release approval.

No production scan, employer login, live CV download, external AI call, n8n workflow publication, or schedule activation was performed by this local finalization task.
