# Daily employer pipeline deployment and evidence

> Historical handoff context. The recovered project archive contains no `.git` metadata, so its branch, PR, and commit references below are not independently verifiable against the current local source snapshot. Do not infer current production deployment state from this document.

> [The December 7 pilot evidence](evidence/README.md) records the later successful browser-assisted collection and local replay of 15 real résumés. The deployment requirements below still apply to cloud and unattended runs.

## Baseline and release decision

PR 15 was already merged. Its head was bcfebba6d2424ed4b5c5d34b5d6a99ecc4c07379 and the follow-up starts at merge 4092110f5e79d136ebdb5c795e7493edff0ebc10. The earlier code already connected browser collection, evaluation, JSON checkpoints, CSV, Excel and Flask. Use controlled staging only. Record the deployed revision with git rev-parse HEAD.

## Employer access

Run python scripts/check_jobinja.py from the deployment network. JSON goes to stdout and the summary to stderr. The standard-library probe tests the configured HTTPS route without cookies, credentials or redirect following. With an HTTP proxy DNS and TCP apply to the proxy. CONNECT rejection precedes origin HTTP. A rejection after TLS can still come from an intermediary. Authenticated proxies may return 407 because credentials are omitted.

On December 7 both public roots returned CONNECT 200, TLS 1.3 and HTTP 200 HTML. The earlier CONNECT 403 was at the proxy. Public panel HTML contained CAPTCHA and lacked a password field. The separate interactive browser previously showed reCAPTCHA. Executor Chromium reported ERR_CERT_AUTHORITY_INVALID. Have IT verify the network and trust chain. Never disable verification.

No public official employer API contract was verified. Ask Jobinja support about authorized API access, permissions, pagination, stable IDs, read-status side effects, download limits and repeated access. No private endpoint is assumed.

Use Python 3.13 and install requirements-browser.txt plus python -m playwright install chromium. Use the same service identity throughout. Follow [the browser guide](development/JOBINJA_BROWSER_RUNNER.md). Complete challenges visibly. Confirm the protected route and a unique signed-in marker. The login fields, posting links, IDs, next controls, description, applicant lists, download actions and filenames remain unverified on the real site. Keep the contract outside Git. The adapter keeps employer navigation on the panel origin and supports PDF/DOCX downloads from the panel and explicitly verified download origins. Its automatic sign-in uses a single same-origin POST form. Use manual login for multi-step flows. Inspect a permitted test posting before any broad scan. Stop if opening a CV changes application state unexpectedly.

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

Use a Linux service with Python 3.13, one replica, and a persistent writable volume. Gunicorn runs one Flask worker with concurrent HTTP handling. Start it from the repository root using the following build and start commands:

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

Automatic sign-in can read JOBINJA_USERNAME and JOBINJA_PASSWORD only from secure runtime environment injection. Document-based credential loading is disabled; remove any legacy document-source setting. Interactive operator sign-in uses a visible browser and a password prompt. The browser only requests environment credentials when it finds the expected same-origin login form. The visible login path remains available after session expiration or a verification prompt. Never share the browser profile or credentials.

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

## Optimization sprint: backup, cache, paging and acceptance

### Verified backup and isolated restore

Set `JOBINJA_BACKUP_DIR` to a mounted directory **outside** `JOBINJA_DATA_DIR`. Run from the repository root:

```bash
python scripts/jobinja_backup.py backup --data-dir "$JOBINJA_DATA_DIR" --destination "$JOBINJA_BACKUP_DIR"
python scripts/jobinja_backup.py verify /path/to/jobinja-backup/backup.zip
python scripts/jobinja_backup.py restore /path/to/jobinja-backup/backup.zip /tmp/jobinja-restore-check
```

The backup process obtains the same application and scan locks used by the writers; if either writer is active, it exits without publishing a partial archive. It snapshots regular persistent files, detects source changes while copying, writes an internal per-file SHA-256 manifest, checks ZIP CRCs and every file digest, and publishes a unique backup directory without replacing an earlier backup. `.env*`, credential/token/secret/browser/session/contract paths, temporary download suffixes, log/temp directories and lock files are excluded. Do not place API keys or browser profiles in the persistent data directory. `metadata.json` records the archive size, SHA-256, file count, verification status, commit/version where available, and whether the destination device differs from the application-data device.

`verify` requires the adjacent `backup.zip.sha256` sidecar. `restore` rejects unsafe paths, symlinks, duplicate entries, checksum failures and existing destinations; it writes to a new isolated directory and verifies the restored tree before publishing that directory. Inspect the restored JSON state, CV count, workbook and file hashes before planning any recovery. A verified backup on the same filesystem/volume is not off-volume disaster recovery. The utility does not upload data; an operator must provision and mount an independent destination. The current Railway workspace previously reported no volume backups and does not permit Railway manual backup/schedules on its current plan, so this application-level utility must be executed and its destination independently checked before any production-backup claim is made.

### Gemini cache and usage

The API requires `JOBINJA_RUBRIC_APPROVALS` to identify a private JSON registry that binds the exact job ID, rubric version, `JobRubric.fingerprint`, provider and model to an HR approver and timezone-aware approval timestamp. A missing, invalid or stale approval blocks external evaluation while preserving intake and saved checkpoints. Browser-mode evaluation also requires the separate `JOBINJA_BROWSER_AI_AUTHORIZED=1` real-CV transfer gate. See [HR approval](HR_EVALUATION_APPROVAL.md) for the registry schema and fingerprint calculation. The API wraps the Gemini provider with a bounded private SQLite cache at `JOBINJA_DATA_DIR/gemini-evaluation-cache.sqlite3`. Cache identity includes employer scope, provider/model, a hash of the complete redacted CV-plus-rubric payload, and the instruction-prompt hash. A different employer, CV, rubric version/content, model or prompt cannot reuse the result. Unscoped calls bypass the cache. Only schema-valid provider assessments are cached; failures and malformed responses are not. The cache stores output evidence and is therefore sensitive HR data even though it does not store raw CV request text. Protect it with the same filesystem permissions and retention controls as application records. `JOBINJA_GEMINI_CACHE_MAX_ENTRIES` bounds entry count (default 1000). When Gemini supplies `usageMetadata`, the service logs model, duration and prompt/output/total token counts without logging CV content or credentials. No before/after production token reduction is claimed until comparable authorized measurements exist.

### Dashboard and API

`GET /api/applications` accepts `limit` from 1 to 100 (default 50) and non-negative `offset`; response fields include filtered `total`, `has_more`, and the distinct `job_titles` list. Filtering and score ordering are applied before slicing; only the current page checks archived-file availability. The dashboard requests one page at a time and reuses the first page fetched during initial refresh. All `/api/*` routes, including application metadata, report and CV downloads, continue to require the exact `Authorization: Bearer <JOBINJA_API_TOKEN>` header. Responses remain `Cache-Control: no-store`.

### n8n authentication and polling

In n8n, use a Header Auth credential with header name `Authorization` and value `Bearer <JOBINJA_API_TOKEN>` on both **Start Scan** and **Read Scan Status**. Store the token only in Railway Variables and n8n Credentials. Start expects HTTP 202 for a new run or HTTP 409 with the existing active `run_id`; polling must send that exact ID as `run_id` and verify the returned ID matches. `running` is polled, while `completed`, `partial`, `verification_required`, and `failed` are terminal for that attempt. Treat 401/400 as permanent credential/request issues and 408/429/5xx as transient only where the workflow's retry policy allows. The checked-in workflow remains inactive and its 09:00 Asia/Tehran trigger must not be enabled without explicit release approval.

### Browser verification and recovery

The existing browser adapter requires an authorized private browser profile and a verified employer navigation contract. It validates posting/application identity, guards preview-row and dialog targets against shared or changing targets, restricts navigation/download origins, validates PDF/DOCX content and size, and records failures separately from operator verification. When the run becomes `verification_required`, an authorized operator completes the challenge in the normal browser; then start a new scan. Saved checkpoints and digest-verified originals are reused where the identity record is clear. Never bypass CAPTCHA, MFA or access controls, and never report a download as successful until the original has passed document validation and its digest has been archived.

### Production acceptance checklist

- [ ] Execute `backup` to a separately mounted destination; retain the output metadata and confirm `destination_device_matches_data: false`; independently verify destination failure boundary, retention, quota, and retrieval. The local receipt leaves `independent_destination: null` because a device ID alone cannot establish independence.
- [ ] Run `verify` and `restore` to a new isolated directory; inspect restored records, report and original-file hashes.
- [ ] Confirm the Gemini cache directory is private and the HR approval flag/rubrics remain unchanged; keep real-CV evaluation opt-in.
- [ ] Confirm pagination and dashboard layout in supported desktop, tablet and mobile browsers.
- [ ] From the actual n8n runtime, verify read-only `GET /api/scan/status` returns 401 without auth and 200 with its Header Auth credential; do not start a scan for this check.
- [ ] For browser acceptance, use only a controlled authorized test posting and operator-assisted verification; confirm canonical identity, original-file signature, size, SHA-256 and repeat-scan reuse.
- [ ] Keep the n8n workflow inactive and do not deploy, restart, run a real scan, or enable the 09:00 schedule without separate approval.

### 26 December sequential live acceptance

The scoped worker CLI preflight stopped before collection because the private verified employer contract and authorized rubric scope are missing. See [current evidence](evidence/FINAL_LIVE_ACCEPTANCE_2026-12-26.md#3-employer-worker--blocked).

HR shared-folder acceptance is blocked: the local application reports `not_configured` and Railway lacks the share setting. The existing instruction to leave the share unset remains valid until Bontech provides an authorized mount and intended service/HR access. [Evidence](evidence/FINAL_LIVE_ACCEPTANCE_2026-12-26.md#5-hr-shared-folder--blocked).

The 26 December n8n workflow access attempt returned HTTP 404, `No instance here`. Restore the actual instance with its existing Header Auth credential before the controlled Manual Test. [Evidence](evidence/FINAL_LIVE_ACCEPTANCE_2026-12-26.md#6-n8n-manual-test--blocked).

Railway production remains healthy on the prior `1afd3fdb` deployment by read-only checks. The current account reports trial plan and no volume backups/schedules. Native manual backups require Pro. No deployment until a privately stored consistent production backup and isolated restore actually pass. [Evidence](evidence/FINAL_LIVE_ACCEPTANCE_2026-12-26.md#7-railway-production--verified-live-read-only-backuprestore-and-deployment-blocked).


### 26 December remaining acceptance follow-up

See [current evidence and exact handoff requirements](evidence/REMAINING_LIVE_ACCEPTANCE_2026-12-26.md). The earlier records above are historical. The actual employer CLI cannot launch the host Chromium; the new terminal `browser_runtime_unavailable` reason is persisted and retryable. The n8n tenant returns 404 before workflow execution, and the owner Cloud console requires sign-in. Leave HR share unset until Bontech supplies the approved mount. Railway is still Trial with zero backups, with official CLI device authorization pending; its volume download capability does not by itself establish a consistent backup. Use the existing locked backup utility and an independent private destination or a supported native backup, then verify an isolated restore before deployment. No schedule/SMTP activation or production write is authorized by this local follow-up.


### Approved encrypted destination and production access — 26 December follow-up

The owner authorized `private-acceptance/railway-backups` outside Git, with a separate protected recipient-key directory. The local acceptance test uses standard OpenSSL CMS authenticated AES-256-GCM and verifies the decrypted exact archive through the existing backup/restore pipeline. Plaintext staging and restore validation should remain in restricted temporary RAM storage when capacity permits. Persist ciphertext and its SHA-256, with the original archive SHA-256 separately recorded in the restricted destination; authenticate/decrypt to isolated staging, verify the original digest and manifest before restoring, and never publish failed decryption output. The private recipient key must stay separate from the backup files, outside Git, with access mode 0600. The approved workspace and key share a retention boundary.

The existing production revision predates the backup utility. The normal utility opens source lock files for writing and can create them, so invoking it against this source without first establishing compatible read-only lock coverage would violate the current no-production-data-modification gate. The approved CLI control plane and read-only dashboard succeeded, but filesystem SFTP failed hostname resolution; native manual backups require Pro. No genuine backup or isolated production restore exists. See [verified evidence and the exact recovery requirement](evidence/REMAINING_LIVE_ACCEPTANCE_2026-12-26.md#26-december-2026--approved-railway-access-and-encrypted-destination-follow-up).

### Reviewed legacy-volume recovery preflight

The provider's deployment metadata and a successful HTTP response do not prove
runtime provenance or that application data is on the persistent mount. On the
owner's already authorized SSH workstation, first verify the service, deployment,
configured volume and AutoDeploy setting through the official Railway UI. In the
running Linux container, use `python --version` and `ps -eo pid,comm` to identify
the Gunicorn worker without disclosing command-line arguments. With Python 3.12+
run the reviewed standalone `jobinja/recovery_inventory.py` via standard input
(`python - --pid <worker-pid>`; supply the script from the reviewed checkout via
the interactive shell's heredoc or supported SSH stdin). This does not install
anything, write files, acquire locks, or read persistent payload contents.

Keep the resulting JSON private. Compare the allowlisted source file hashes
with the provider's source revision using `git show <sha>:<path> | sha256sum`.
Neither a matching file hash nor a process environment SHA alone proves which
code was loaded. If the deployed revision has no provenance endpoint, runtime
provenance remains unverified. Confirm the effective root is on the attached
mount, the inventory is complete, the required artifact categories are present,
and the filesystem accounting and exclusions are explained. An initialized
nonempty applications file is not proof that its dataset is legitimately empty.
A configured scan or workflow store name matching backup privacy exclusions
(e.g. a name containing `token` or `session`) makes preflight incomplete without
an approval digest; backup also refuses the configuration before opening writer
locks. Do not relax privacy exclusions or rename live stores without a separate
reviewed migration.

The metadata-only preflight cannot establish record counts or JSON validity;
those are checked in the separately authorized isolated restore. The total
directory count includes the inspected root, and regular-file counts include
excluded regular entries. A separate metadata recheck detects ordinary concurrent
changes; it is not an atomic snapshot. A changing or incomplete inventory has
no approval digest. The approval digest binds all observed metadata, including regular excluded entries and directories; a distinct selected-file digest checks the payload snapshot. The approval digest also binds effective scan/workflow/approval store
configuration; never reuse an old digest or one computed with different settings.
`PREFLIGHT_METADATA_COMPLETE` is not backup readiness: the preflight explicitly
reports `backup_readiness: NOT_ESTABLISHED`, and does not establish key custody,
destination quota, writer compatibility, or authorization.

**Only after reviewing this evidence and obtaining separate backup approval:**
use the reviewed recovery code in the running container without replacing the
deployed application. The legacy profile is valid only for a verified deployment
whose application and scan writers use the existing `applications.json.lock`
and `scans.lock`; it refuses current-state layouts or custom store names.
The current profile requires the actual existing application, scan, workflow
and job writer locks. Legacy additionally rejects current-only lock files even if
the corresponding JSON does not yet exist. An external approval registry,
unexpected writes, unexplained exclusions, a missing lock, unknown mount,
or an unverified root blocks backup. The encrypted command rechecks included
and excluded metadata while coordinating writers. In a Railway service context
the source must equal the effective configured root on the actual reviewed
`/data` mount: a fallback, ambiguous mount, or source-device staging alias is
rejected before publishing. The normal plaintext backup command cannot be used
for a live source. Restores reject Railway service context and must run on a
separate isolated machine. Re-run preflight if inventory metadata changes; never create
missing lock files or stop writers to make the guard succeed. Ensure the private
scratch has enough free capacity, is outside the live volume on a different
filesystem, and has restricted access. Local free-space checks reject insufficient
snapshot/ciphertext staging capacity; they do not prove external quota or
retention. A separate destination must have independently verified capacity, access,
retention and ciphertext retrieval. Confirm the public certificate fingerprint
with the custodian of the offline recovery key.

```sh
python scripts/jobinja_backup.py backup-encrypted \
  --data-dir "$REVIEWED_DATA_ROOT" --destination "$PRIVATE_CIPHERTEXT_STAGING" \
  --scratch-dir "$PRIVATE_SCRATCH" --recipient-certificate "$PUBLIC_CERT" \
  --expected-inventory-sha256 "$REVIEWED_INVENTORY_SHA256" \
  --lock-profile legacy --recipient-sha256 "$APPROVED_CERT_SHA256"
```

Record the private receipt (ciphertext, archive and manifest digests, counts,
size and recipient fingerprint). Transfer only ciphertext to the authorized
independent destination and independently retrieve and verify its SHA-256.
Do not place plaintext, source inventory, private paths or recovery keys in Git.
The archive verifier requires the supported version-1 schema in both the
manifest and archive metadata; a missing, boolean, or unsupported metadata
schema is rejected even if the payload hashes and sidecar agree.
The backup is not independently recoverable until a separate restore passes.
After separate restore authorization, on an isolated machine with the owner-held
key, use the exact retrieved ciphertext:

```sh
python scripts/jobinja_backup.py restore-encrypted "$RETRIEVED_CIPHERTEXT" "$NEW_ISOLATED_ROOT" \
  --recipient-certificate "$PUBLIC_CERT" --private-key "$OFFLINE_KEY_PATH" \
  --scratch-dir "$PRIVATE_SCRATCH" --expected-sha256 "$CIPHERTEXT_SHA256" --prompt-passphrase
```

Ensure the isolated app has no production credentials, live integrations or
network-facing listener. Compare every manifest entry, record count, original
file digest, restored report and health/read-only application access with the
approved inventory. Check provenance of the isolated application itself; never
restore into the attached live mount. Synthetic fixtures, including an encrypted
two-document restore that verifies legacy identity projection, test engineering
readiness only; they do not prove production recoverability or independent key
custody.
