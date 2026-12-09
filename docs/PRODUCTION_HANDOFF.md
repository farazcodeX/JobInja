# Daily employer pipeline deployment and evidence

> [The December 7 pilot evidence](evidence/README.md) records the later successful browser-assisted collection and local replay of 15 real résumés. The deployment requirements below still apply to cloud and unattended runs.

## Baseline and release decision

PR 15 was already merged. Its head was bcfebba6d2424ed4b5c5d34b5d6a99ecc4c07379 and the follow-up starts at merge 4092110f5e79d136ebdb5c795e7493edff0ebc10. The earlier code already connected browser collection, evaluation, JSON checkpoints, CSV, Excel and Flask. Use controlled staging only. Record the deployed revision with git rev-parse HEAD.

## Employer access

Run python scripts/check_jobinja.py from the deployment network. JSON goes to stdout and the summary to stderr. The standard-library probe tests the configured HTTPS route without cookies, credentials or redirect following. With an HTTP proxy DNS and TCP apply to the proxy. CONNECT rejection precedes origin HTTP. A rejection after TLS can still come from an intermediary. Authenticated proxies may return 407 because credentials are omitted.

On December 7 both public roots returned CONNECT 200, TLS 1.3 and HTTP 200 HTML. The earlier CONNECT 403 was at the proxy. Public panel HTML contained CAPTCHA and lacked a password field. The separate interactive browser previously showed reCAPTCHA. Executor Chromium reported ERR_CERT_AUTHORITY_INVALID. Have IT verify the network and trust chain. Never disable verification.

No public official employer API contract was verified. Ask Jobinja support about authorized API access, permissions, pagination, stable IDs, read-status side effects, download limits and repeated access. No private endpoint is assumed.

Use Python 3.12 and install requirements-browser.txt plus python -m playwright install chromium. Use the same service identity throughout. Follow [the browser guide](development/JOBINJA_BROWSER_RUNNER.md). Complete challenges visibly. Confirm the protected route and a unique signed-in marker. The login fields, posting links, IDs, next controls, description, applicant lists, download actions and filenames remain unverified on the real site. Keep the contract outside Git. The adapter keeps employer navigation on the panel origin and supports PDF/DOCX downloads from the panel and explicitly verified download origins. Its automatic sign-in uses a single same-origin POST form. Use manual login for multi-step flows. Inspect a permitted test posting before any broad scan. Stop if opening a CV changes application state unexpectedly.

Use the README environment table. Set a private 0700 data directory and separate browser state. Leave JOBINJA_MANIFEST unset. Match each approved posting ID to HR's description and weights. Configure the optional description marker to detect changes. Unmatched posting sets leave the run partial and the shared workbook unchanged. Review outputs even on failure. Browser retries reuse a digest-verified archive when the application record is clear of review issues. Authorize and verify any request to refresh a previously archived original. Unverified or invalid originals may require a new transfer. Restore or correct it and rerun. Historical scores need explicit review when rubrics change.

## AI Core

Use a Gemini Developer API project eligible for free usage, with billing disabled if free-only operation is required. Verify regional availability, quotas and data terms at https://ai.google.dev/gemini-api/docs/pricing before sending anything. Free-tier data handling may be unsuitable for real CVs. Use synthetic data until HR approves. The existing masking is partial.

Set JOBINJA_GEMINI_MODEL=gemini-3.1-flash-lite and inject GEMINI_API_KEY privately. Leave JOBINJA_OPENAI_MODEL unset. The service reads process variables. The example file is a template. The browser collection CLI alone does no evaluation. Use the Flask scan. Gemini returns schema-constrained evidence. The application checks Persian sentence counts, criterion coverage and evidence substrings, then calculates weighted scores. Review factual quality independently. Transport errors, 429 and selected server failures get one bounded retry. Persistent failure or invalid JSON leaves a review issue. There is no paid fallback.

Run JOBINJA_TEST_LIVE_GEMINI=1 python -m pytest -q tests/test_gemini.py -k live using a synthetic CV. A skipped test supplies no live evidence. Verify actual applicant association and HR agreement separately.

## Shared storage

For either intake mode, mount an existing authorized HR directory on the Flask host and set JOBINJA_HR_SHARE to its absolute path. One writer per destination. Keep the private database, CSV with full CV text, credentials and browser profile outside the share. Grant HR read and directory traversal, including inherited group access on Linux. Check permissions under both service and HR identities. The publisher verifies staged copy hashes, rejects conflicting originals, and replaces the workbook last. Replacement is per file. A locked workbook can leave the prior report and new originals. Close Excel and rerun. Reconcile old copies under the retention policy. For an actual release open the workbook on HR's computer and compare each linked original's SHA-256 with the authorized source. Local fixture success does not establish network permissions.

## Flask and n8n

Follow the [README](../README.md) for API setup, workflow import and credential assignment. Use one Flask process behind private HTTPS. Configure JOBINJA_API_TOKEN via the service secret manager. In n8n set apiBaseUrl to a reachable service DNS address. A container's loopback points inside that container. Prefer a private shared network or approved host gateway. Use Header Auth on both HTTP nodes. Verify unauthenticated requests fail and authenticated status reads succeed from the actual runtime.

`POST /api/scan` starts a background job and returns its ID on HTTP 202. HTTP 409 returns the ID of an existing active job. `GET /api/scan/status?run_id=...` reads the persisted outcome from the service's private data directory. `completed` means the scan finished required work. `partial` means applicants or configured postings need attention. `verification_required` means an authorized operator should complete verification in the normal browser and start a fresh attempt. `failed` records a system, source, or publication failure. A new attempt links to an interrupted run and uses the saved application checkpoints.

The n8n workflow waits between short status requests, follows the exact ID, and retries transient reads. It has a 60-poll limit and no custom workflow timeout. `start_unconfirmed`, `status_unconfirmed`, and `poll_timeout` describe what n8n could observe. Inspect the dashboard or the saved run ID before retrying. Optional SMTP is disabled. The workflow retains its inactive 09:00 Asia/Tehran trigger for acceptance on the target deployment.

Keep JobInja Daily Applicant Scan inactive until the owner confirms the target instance, credentials, 09:00 Asia/Tehran and the destination if a share is configured. Run twice against approved test applications. Compare posting/application keys, row counts, original hashes, evaluation evidence and file access. Change one test CV, interrupt a download, recover and verify the existing record. Verify a real scheduled occurrence and retain redacted execution IDs. No production activation was performed.

### Launch Flask on a production host

Use a Linux service with Python 3.12, one replica, and a persistent writable volume. Gunicorn runs one Flask worker with concurrent HTTP handling. Start it from the repository root using the following build and start commands:

```bash
python -m pip install -r requirements-production.txt
sh deploy/start-flask.sh
```

Set `JOBINJA_DATA_DIR` to an existing absolute path on the private volume. Mount the approved manifest and its originals privately for the first controlled scan. If the deployment will collect directly from the employer portal, also install the browser requirements and provision the authorized private browser profile and contract.

Inject `JOBINJA_API_TOKEN` through the Flask host's secret store. It must match the value already configured in n8n's Header Auth credential, where the header is `Authorization` and the value is `Bearer <token>`. If deploying behind an HTTPS reverse proxy on the same host, use the default loopback bind. In a managed service whose HTTPS ingress connects to the container port, set `JOBINJA_BIND_HOST=0.0.0.0` and use the platform's injected `PORT`. Allow HTTPS access only through the approved ingress. The app's `/` route serves the dashboard login shell and `/api/*` requires the token.

A Railway service with one replica and an attached volume is an option if the owner approves the workspace, usage charges, and a network-reachable, bearer-protected HTTPS endpoint. A Railway internal hostname is scoped to its private network. Use an approved HTTPS ingress reachable from n8n Cloud, with its published egress allowlist if the deployment uses IP restrictions. Keep bearer authentication in place. [Railway networking](https://docs.railway.com/networking) · [n8n Cloud outbound IPs](https://docs.n8n.io/manage-cloud/cloud-ip/)

Before running the draft workflow, test the actual deployed origin from production n8n using two read-only `GET /api/scan/status` requests. Use an isolated manual test and keep redirects disabled. Expect HTTP 401 without a credential and HTTP 200 with the existing Header Auth credential. Confirm the authenticated result is JSON from JobInja. Then set the verified HTTPS base URL in `Settings → apiBaseUrl` and run the draft's **Manual Test** trigger against the controlled intake. Match the returned run ID with its polled terminal result and verify private access to the workbook and originals. Leave the schedule unpublished.

## Bontech deployment prerequisites

The repository contains no Bontech n8n URL or deployment manifest. The checked-in workflow leaves its API origin blank. The controlled local harness injects its own loopback origin. The infrastructure owner must provide the following:

| Owner | Required configuration or access |
| --- | --- |
| Employer administrator | Approve exact posting and applicant IDs. Use a visible browser for CAPTCHA or MFA. Confirm the results of opening CV details and downloading. |
| Windows or Flask host owner | Service account, private profile and data paths, installed browser, trusted certificate chain and route to the employer panel. Access to deploy the reviewed commit and restart the API service. |
| Gemini project owner | Confirm access to gemini-3.1-flash-lite and supply GEMINI_API_KEY directly through the Flask service secret environment. Confirm authorization for applicant data before enabling live evaluation. |
| n8n owner | Actual instance URL and version, workflow/project access to import, edit, publish, and inspect executions, plus permission to create or use the HTTP Header Auth credential. Confirm private Flask URL reachable from each n8n worker. |
| n8n infrastructure administrator | For self-hosted n8n, retain the existing N8N_ENCRYPTION_KEY in the managed secret store, with the same value on all workers and restarts. On a new deployment, provision it before creating credentials. Configure persistent credential database storage and preserve the key for restoration. |
| Operations owner | Configure failure notifications using the existing Error Workflow or the workflow's optional SMTP node. Supply the approved recipient and credentials separately. |

Bontech confirmed there is no HR share. Leave JOBINJA_HR_SHARE unset. Excel, CSV and originals stay in the private data directory. Export endpoints require the API token. Local publication is still covered by regression tests for installations that configure a share.

### Controlled live acceptance

Run the browser probe under the account that will run Flask. On Windows set JOBINJA_BROWSER_CHANNEL to msedge or chrome to use the installed browser, or set JOBINJA_CHROMIUM to the approved executable. Browser trust and proxy policies must apply to the service account. If Chromium rejects the certificate, have IT verify the origin and intermediary chain and apply the approved trust configuration through host policy. Do not ignore certificate errors.

```powershell
$env:JOBINJA_BROWSER_CHANNEL = "msedge"
python scripts/jobinja_browser.py probe --headless
python scripts/jobinja_browser.py login
python scripts/jobinja_browser.py status --contract $env:JOBINJA_EMPLOYER_CONTRACT
```

The first visible sign-in can save a profile before the protected route and marker are known. With no contract this command reports that authentication is unverified. In the visible browser inspect the protected page, postings and applicants controls on the approved account. Save the verified private contract. Role with accessible name, exact label and test ID are supported. Add the observed empty-state marker if available. Current pagination requires a navigable link. Adapt the portal adapter if the observed controls use another mechanism.

Automatic sign-in can read JOBINJA_USERNAME and JOBINJA_PASSWORD from the runtime. To use the authorized brief, point JOBINJA_CREDENTIAL_DOCX to a private copy outside Git. Environment credentials take precedence as a pair. The browser only requests them when it finds the expected same-origin login form. The visible login path remains available after session expiration or a verification prompt. Never share the profile or brief.

For the first scheduled trial, use an isolated JOBINJA_DATA_DIR. Configure approved_applicants in the private contract as a map from each configured posting ID to its exact allowed applicant IDs. Include matching posting rubrics. This scope is enforced on every scan, including the schedule. A scan reports a partial outcome when an approved record is missing and leaves any optional shared workbook untouched. Use an approved test CV for the Gemini probe before authorizing a real CV evaluation. An opt-in probe uses synthetic Persian text and checks the actual structured response.

In the production instance import the inactive workflow, set Settings → apiBaseUrl to the deployed private Flask origin, and assign an encrypted Header Auth credential to Start Scan and Read Scan Status. Set Authorization to Bearer followed by JOBINJA_API_TOKEN through n8n Credentials. Never place the token in the workflow JSON. From that runtime verify the API status read, then execute one controlled run and review Outcome. Keep the approved applicant scope in place while publishing for 09:00 Asia/Tehran. Confirm the next run in the instance and inspect the first real Schedule Trigger execution. Record its n8n execution ID, Flask run ID, start and finish UTC timestamps, Tehran schedule time, outcome and item count. Exact model and employer account evidence require the live services.

## Reproduction

Install requirements-verification.txt, Node and n8n 2.50.7 in an isolated test environment. Use synthetic credentials and no production secrets. Set the two executable paths for the host.

```sh
export PYTHONPATH=.
export JOBINJA_TEST_CHROMIUM=/tmp/chromium
export JOBINJA_TEST_N8N=/tmp/n8/node_modules/.bin/n8n
python scripts/check_jobinja.py
python -m pytest -q
python tests/browser_employer_fixture.py -v
python tests/browser_download_fixture.py -v
python tests/browser_resume_availability.py --chromium /tmp/chromium
python tests/run_release_acceptance.py --chromium /tmp/chromium --n8n "$JOBINJA_TEST_N8N"
python -m compileall -q jobinja scripts tests
node --check jobinja/static/dashboard.js
```

The optional n8n path runs the native fixture twice via the actual workflow CLI, then checks the same dataset via Flask. The release harness separately exercises the manifest path, error outcomes and a local SMTP sink. Neither activates a daily schedule.

## Verification record, December 7

| Boundary | Status | Evidence |
| --- | --- | --- |
| Public HTTP reachability | COMPLETED AND LIVE-VERIFIED | Both roots reached. CAPTCHA page only for panel. |
| Official employer API | NOT VERIFIED | No verified documentation or vendor confirmation. |
| Real sign-in, discovery, attachments and reruns | IMPLEMENTED BUT LIVE ACCESS BLOCKED | No verified dashboard, real selectors, application IDs or original downloads. |
| Site-specific production contract | NOT IMPLEMENTED | Requires observations from the authorized panel. |
| Python regression | IMPLEMENTED AND TESTED | 134 passed, one opt-in live test skipped, one AnyIO deprecation warning. Ten additional passing cases and one new gated test relative to 124. |
| Browser | IMPLEMENTED AND TESTED | Nine passed including the extended native workflow test. An earlier concurrent run had one generic navigation error in session verification. Isolated rerun passed. Cause unresolved. |
| Gemini | IMPLEMENTED BUT LIVE ACCESS BLOCKED | Four mocked tests passed including retry, timeout and malformed output. No key or actual model response. |
| Shared publication | IMPLEMENTED AND TESTED | Local writes, hashes, collision refusal, partial-copy cleanup, relative links and repeat publication tested. |
| HR workstation | NOT VERIFIED | No mounted target or reader identity supplied. |
| Local n8n and Flask | IMPLEMENTED AND TESTED | Real n8n 2.50.7 CLI executed twice with synthetic employer and deterministic provider. Four unique scored rows remained. Separate harness passed success, failure, 409 tracking, timeout, loopback SMTP and dashboard checks at three widths. |
| Production scheduler and end-to-end run | NOT VERIFIED | Cron calculation checked. No production runtime, credentials, activation or observed daily firing. |

Owners for release sign-off are the employer administrator for permitted test data and observed controls, IT for trusted browser connectivity and the HR mount, HR for provider approval and workbook review, and the workflow owner for credentials, schedule and execution evidence. Keep the schedule inactive until all gates pass.

## Phase 2 download acceptance

See the [browser runner evidence and contract fields](development/JOBINJA_BROWSER_RUNNER.md#phase-2-download-behavior-and-evidence) for the diagnosed viewer and CDN behavior and supported download paths. A production trial requires one authorized saved employer session, an exact posting/application scope, and verification of any document origin or viewer control before use. Verify the complete original and the scan outcome, then confirm a retry leaves one record and reuses the verified archive. Keep the production n8n schedule inactive during this trial.

Phase 2 verification on December 8, 2026 in Tehran:

| Boundary | Evidence |
| --- | --- |
| Python regression | 152 passed. The opt-in live Gemini test was skipped. |
| Chromium on a local server | 14 focused download tests and 11 employer integration tests passed. The latter included actual local n8n runs. |
| Release and dashboard | Manifest-to-Excel acceptance, n8n 2.50.7 polling and timeout handling, and dashboard/download checks at 1440 × 900, 768 × 1024, and 375 × 812 passed with synthetic data. |
| Public Jobinja connectivity | The credential-free proxy probe reached the public panel with CONNECT 200, TLS 1.3, and HTTP 200 HTML. Chromium's separate public navigation probe stopped at a network error before authentication. |
| Authorized live CV acceptance | Blocked. This environment had no authorized saved employer profile, private UI contract, or approved posting/application scope. No authenticated Jobinja request or original CV validation was performed for Phase 2. |
