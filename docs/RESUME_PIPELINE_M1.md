# M1 — Automated post-download resume processing

## Implementation

Normal employer browsing still enters `POST /api/scan` and the existing checkpointed collector. No second application store, evaluator, or manual file-import step is introduced. An authorized external downloader that has already obtained an original can also hand it directly to the same worker via `POST /api/employer/intake`.

The intake endpoint is authenticated with the existing bearer token, disabled in Demo Mode, and scoped to the configured employer and approved posting (and the configured applicant allow-list, when present). Its multipart fields are `employer_id`, `job_id`, `application_id`, `candidate_name`, `job_title`, optional `applied_at` (ISO 8601), and `resume` (original PDF or DOCX, at most 20 MiB). Only trusted download adapters should submit confirmed Jobinja identities. The server, not the client, selects description, rubric, revision, approval and evaluation provider. It does not accept a client-supplied score or approval. Keep the token and original private.

A successful handoff returns HTTP 202 and the normal scan status `Location`. Poll that exact location until terminal. A 409 means another scan owns the worker; wait and retry the same verified original. A 503 or interrupted worker is retryable. The submitting adapter must retain the original until the run reports terminal success: 202 means processing was accepted, not that the original is already archived. The browser scan itself handles originals automatically; no external uploader is needed for it.

The existing PDF/DOCX validators confirm signatures, completeness, ZIP integrity and bounded expansion, readability and size. The canonical application key is employer + posting + application; original files have digest-bound archive names and the archive write is atomic. Extraction and evaluation checkpoints are persisted before export. An identical original resumes unfinished stages or reuses completed evaluation without a duplicate or another provider call. An exact matching original may restore a missing or damaged archive. Different bytes cannot replace an already processed original: the previous assessment remains stored but is not current while the conflict is unresolved. The assessment uses existing rubric weighting and evidence validation; explicit strengths are met criteria and areas for improvement are partial/not-met criteria. Unknown evidence remains a separate category, not a proven weakness. Applicant profile and Excel show the structured assessment; new Excel columns are appended after the existing fourteen columns. No automated hiring-stage decision is made.

## Verification results — 21 December 2026

- 285 Python tests passed, 4 skipped (two opt-in external-provider tests, the opt-in live Gemini browser test and the unavailable actual private CV test).
- 22 browser download-adapter and 11 employer-fixture checks passed. Browser product-shell and original-availability checks passed at desktop, tablet and mobile sizes.
- `test_browser_to_app_acceptance[local-transport]` used actual Chromium, a local synthetic employer fixture and the real Flask `/api/scan` worker. The original crossed the actual browser download path; the existing Gemini adapter parsed a simulated transport response and validated all three rubric criteria. Two scans produced one record and one completed provider transport operation. A new app instance read the saved score and evidence; real Chromium rendered the applicant profile, and the XLSX was read back for the saved score, CV link, strengths and areas for improvement. This verifies the actual app handoff but does not prove a live Gemini service invocation.
- Intake regression covered failed provider attempts (503), retry, duplicate, scope/auth denial, invalid original, external-AI disabled, PDF/DOCX parsing, exact-byte repair, and conflicting original preservation. Existing tests also exercise orphaned scan worker and persisted checkpoint recovery.
- No real personal information was submitted to an external AI service, no production data was changed, and no deployment or schedule was activated.

## Outstanding live acceptance (not passed yet)

The previously downloaded real CV was validated locally before this milestone, but its scratch copy is no longer available and the Jobinja session returned to browser verification. The authoritative original must be restored into a private workspace for this release's real-file test. The Railway connector confirmed `GEMINI_API_KEY` and `JOBINJA_GEMINI_MODEL` are configured by name but with values withheld. The local Railway CLI device authorization was requested; the environment has not received credentials. Therefore no real Gemini model invocation or complete milestone acceptance is claimed.

After authorized Railway CLI sign-in, run the *existing application's actual browser acceptance test* with only its Gemini variables injected (no real applicant data or production storage):

```bash
# Run in the source checkout, using the installed pinned verification dependencies.
# Set JOBINJA_TEST_CHROMIUM to the trusted Chromium executable on this host.
railway run --project <project-id> --environment <environment-id> --service <service-id> -- \
  python -c 'import os,sys; e={k:v for k,v in os.environ.items() if not k.startswith(("JOBINJA_","RAILWAY_"))}; e.update(GEMINI_API_KEY=os.environ["GEMINI_API_KEY"],JOBINJA_GEMINI_MODEL=os.environ["JOBINJA_GEMINI_MODEL"],JOBINJA_TEST_CHROMIUM=os.environ["JOBINJA_TEST_CHROMIUM"],JOBINJA_TEST_LIVE_PIPELINE="1",PYTHONPATH=os.getcwd()); os.execve(sys.executable,[sys.executable,"-m","pytest","-q","-s","tests/test_download_pipeline.py","-k","live-gemini"],e)'
```

This test must produce a valid structured model result, one `gemini_request_completed` record (model, elapsed time, token counts only), rubric-derived score, saved application/profile and XLSX. It deliberately sends only the synthetic resume. If credentials or provider are unavailable, the test fails rather than falling back to a mock.

For the private actual-document test, with no external transfer and test-only alias identifiers (not live Jobinja identity verification):

```bash
# Restrict the input and pytest temporary path to private storage.
umask 077
export JOBINJA_TEST_PRIVATE_CV=/private/path/to/already-downloaded.pdf
python -m pytest -q -s tests/test_download_pipeline.py -k private_original_intake
```

This test calls the actual intake API and requires validation, byte-for-byte archive persistence, extraction checkpoint and no provider request. Match the authentic employer/posting/application IDs in the production browser scan before any eventual production rollout; the local private test intentionally does not migrate real applicant metadata into test records. Do not enable external processing until HR/privacy authorization explicitly covers the transfer and the actual rubric/model is approved.
