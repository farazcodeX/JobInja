# Remaining live acceptance — 26 December 2026

**Current authoritative record:** [remaining live acceptance evidence](evidence/REMAINING_LIVE_ACCEPTANCE_2026-12-26.md). Earlier sections are historical.

| Stage | Classification | Result |
|---|---|---|
| Git recovery | VERIFIED LOCAL | Prior history preserved on dedicated local follow-up branch |
| Gemini post-download intake | VERIFIED LIVE | Preserved real synthetic provider HTTP 200, structured evaluation/profile/XLSX and deduplication; not repeated |
| Employer worker | BLOCKED | Verified Debian Chromium 156 installed; host rejects profile socket creation (EPERM); signed-in scoped worker required |
| Private original | BLOCKED | Exact private original path absent |
| HR share | BLOCKED | No approved share configured |
| n8n | BLOCKED | Tenant HTTP 404; owner Cloud console requires magic-link sign-in |
| Existing Railway service | VERIFIED LIVE (read-only) | `1afd3fdb`, correct project/service/volume confirmed; authenticated dashboard HTTP 200 (0 applications) |
| Private encrypted backup destination | VERIFIED LOCAL (synthetic) | Owner-approved private workspace, CMS AES-256-GCM, exact decrypt/restore and tamper rejection passed |
| Production backup / restore | BLOCKED | CLI login verified before runtime restart; SFTP hostname resolution failed; no backup or isolated production restore |
| New Railway deployment | BLOCKED | Backup/restore gate unsatisfied; post-deploy verification PENDING |
| Local regression | VERIFIED LOCAL | 302 passed, 6 skipped; encrypted and plain scoped isolated-restore tests passed; separate browser-enabled run failed at host socket creation |

---

# Sequential final live acceptance — 26 December 2026 (Gemini follow-up)

See [current stage evidence](evidence/FINAL_LIVE_ACCEPTANCE_2026-12-26.md) for verified bundle ancestry, direct execution attempts, outstanding live gates and operator actions. The prior continuation record below is historical.

| Stage | Current classification | Result |
|---|---|---|
| Git recovery | VERIFIED LOCAL | Exact bundle heads/ancestry imported, main preserved |
| Gemini post-download intake | VERIFIED LIVE | Actual Gemini HTTP 200; 3 criteria, score 50, persisted applicant/profile/XLSX; repeat intake completed without another provider call |
| Employer worker | BLOCKED | CLI preflight rejected missing verified contract/scope; no real collection |
| Private original | BLOCKED | Private directory empty; intake test skipped |
| HR share | BLOCKED | Actual local health reports not configured; no approved share |
| n8n | BLOCKED | Existing workflow URL HTTP 404, no instance |
| Railway existing revision | VERIFIED LIVE (read-only) | `1afd3fdb`; home/static 200, unauthenticated scan status 401 |
| Production backup / restore | BLOCKED | Trial plan; zero backups or schedules; no authorized independent export |
| New Railway deployment | BLOCKED | Backup gate unsatisfied; post-deploy verification PENDING |
| Local regression | VERIFIED LOCAL | Follow-up: 297 passed, 6 skipped; separate genuine Gemini intake 1 passed |

---

# Live acceptance continuation — 25 December 2026

**Authoritative continuation record.** Branch `feat/jobinja-live-acceptance-completion`, based on immutable `2f9bbb4cf1b56ff4d29f44d2c2e8dee9ac37ef83` (parent recovery `28aef29`). Implementation tested: `e9546915ef46baec317510ca2116ab6dcdf174c1`. Baseline main remains `b89faecda3c60d25869ba0eb40e86dc8127ac55a`. No remote writes or merge.

## Current acceptance matrix

| Objective | Classification | Evidence or precise blocker |
|---|---|---|
| Gemini genuine request | BLOCKED | Railway production reports key/model variable names; OAuth withholds values, and neither variable is available in this local test runtime. No authenticated Railway CLI/session or human-authorized synthetic rubric registry here. No outbound Gemini request was made. Inject the existing authorized variables into an isolated synthetic test runtime and provide the matching private test rubric approval; follow [the acceptance command](RESUME_PIPELINE_M1.md). |
| Gemini application path | SYNTHETIC / FIXTURE | Real Chromium, local employer fixture, Flask worker and simulated provider HTTP transport: server validation, one request across two scans, persisted score/profile, exact approval fingerprint, model, XLSX score/summary/reason/evidence/missing fields, and relative CV link checked. This does not establish a genuine provider result or live employer acceptance. |
| Jobinja employer Browser Worker | BLOCKED | No operator-authorized contract, narrow approved posting/application scope, authenticated worker browser state or rotated credential in this runtime. Supply those through the private configured runtime; complete any normal human verification. No employer session was accessed or applicants collected. |
| Private original intake | BLOCKED | Expected `/workspace/scratch/41290f17a9ee/private-acceptance/original.pdf` is absent. Restore the authorized original privately; run the opt-in intake test without AI. |
| Intake safety and duplicate prevention | SYNTHETIC / FIXTURE | Text PDF and raster-only PDF pass actual authenticated intake, archive byte equality, retrieval, duplicate prevention, extracted/needs-review state and no provider initialization. Private test uses temporary restricted storage removed on exit. |
| HR shared-folder integration | BLOCKED | Actual authorized path/mount, process identity/write access and HR workstation access are unavailable; Railway has no HR share configuration by name. No file was written to a real HR share. Provide the authorized mount and intended runtime to verify a synthetic write/read and Excel/CV link from HR. |
| HR export/publication | SYNTHETIC / FIXTURE | Existing publication tests plus XLSX/relative CV link checks passed locally. This is not a real shared-folder delivery. |
| n8n Manual Test | BLOCKED | No connected n8n instance or authorized workflow/credential access is available. Provide authorized access to the existing instance and Manual Test workflow, not a token in chat. Unauthenticated status endpoint returned 401; authenticated status and actual execution are unverified. Daily schedule and SMTP remain inactive/unmodified. |
| Workflow structure | SYNTHETIC / FIXTURE | Checked-in n8n contract tests passed; no actual n8n execution. |
| Current Railway site/config | VERIFIED LIVE | Read-only observation, service `jobinja-flask`, production, source `1afd3fdbb3645e15aa906edbc0ba8e5cafaa1f2a`, successful deployment `3e0e9c6e-1111-4547-a487-db13787b31f9`, volume `jobinja-data` mounted at `/data`, zero backups/schedules. 25 Dec 2026, 01:19–01:23 +03:30: HTTPS GET `/` and `/static/dashboard.js` 200; unauthenticated GET `/api/applications`, `/api/scan/status`, `/api/system/health` 401. Authentication, real data integrity and new release behavior are not inferred. |
| Production backup/isolated restore | BLOCKED | Prior native backup request rejected by Railway plan capability; current listing confirms zero backups and schedules. No authorized independent destination, supported authenticated service-shell access or controlled quiescence. The deployed revision predates the backup utility. No volume export or production change performed. |
| Backup/restore application rehearsal | VERIFIED LOCAL | Synthetic application archive created and checksum-verified; isolated restore created, JSON bytes and record verified, resumed Flask profile, original CV API and XLSX reopened with no second provider call. Late out-of-band additions/removals/changes abort publication. The local destination is not proof of off-volume production recoverability. |
| Deployment | BLOCKED | Production backup gate unsatisfied; no deploy, restart, source change, volume mutation, scheduling or paid upgrade. Keep `1afd3fdb` and its deployment ID as rollback references until a reviewed safe deployment. |

## Safety gate and supported alternatives

Railway documents [volume backup and isolated restore](https://docs.railway.com/volumes/backups), [authenticated CLI SSH](https://docs.railway.com/cli/ssh) and [volume file downloads](https://docs.railway.com/cli/volume). Native backup/restore to an isolated service is preferable if the owner authorizes the plan capability and any associated charges. The CLI file-download mechanism alone does not provide a consistent application snapshot. For a controlled alternative, an authorized operator must establish a private independent destination and authenticated shell/export access, confirm that all writers are coordinated or quiescent, review backup code compatibility with the deployed version, transfer a consistent snapshot privately, and verify checksum, expected files/JSON, counts and application readability in an isolated restore. Do not copy the live volume blindly or use an in-place restore. No CLI is installed or authenticated in this isolated workspace; the connector has no service-shell/file-download operation. Deployment remains blocked until one of these methods has actually succeeded.

## Focused regression evidence

Linux CPython 3.13.5, pinned local virtual environment, Chromium 158 (same recovered executable). Testing occurred 25 December 2026 +03:30 against the implementation committed as `e954691`.

- `tests/test_backup.py tests/test_download_pipeline.py tests/test_publication.py tests/test_n8n_workflow.py`: 26 passed, 2 opt-in skips.
- After enhancing Excel-link verification, `tests/test_download_pipeline.py tests/test_rubric_approval.py`: 18 passed, 2 opt-in skips.
- After using actual raster-only synthetic PDF, `tests/test_download_pipeline.py -k private_intake_acceptance_harness`: 2 passed, 7 deselected.
- Skips are unconfigured genuine Gemini and unavailable private original. Counts overlap and are not additive. The full suite was not rerun: the previous 288 passed/5 skipped belongs only to `28aef29`; the previous 21 focused cases and five browser suites belong to `2f9bbb4`.
- Backup inventory comparison detects ordinary external mutations during copying; it is not a substitute for coordinated writers or a filesystem-level atomic snapshot. Existing security gates and stack preserved.

---

# Historical recovery follow-up — 25 December 2026

Verified local branch `feat/lead-engineering-recovery` at `28aef29` against its delivered format-patch. The 288 passes and five skips below belong to that revision. This follow-up ran focused tests.

The manifest CLI now preserves employer scope when the approval registry is malformed. Three focused CLI/employer-scope tests passed. Seventeen extraction and n8n workflow-structure tests passed.

Local browser acceptance used Chromium 158.0.8127.0 from the npm package `@sparticuz/chromium@158.0.1`, installed outside the project. Four actual Flask demo viewports (1440×900, 1280×800, 768×1024, 375×812) displayed two synthetic applicants and opened and dismissed the details dialog with no document overflow. [Screenshots](evidence/recovery-browser/) show the synthetic applicant list at each width. The HR browser journey exercised backup/restore on synthetic data and separate HR approval decisions.

All five standalone browser suites passed (22 download cases, 11 employer fixture cases, product shell, resume availability and HR acceptance). The focused browser-to-Flask local-transport pytest case passed with simulated provider transport.

**Production gate blocked.** Railway confirmed the live service uses `1afd3fdb` and the `jobinja-data` volume is mounted at `/data`. The manual backup request was rejected because this workspace plan lacks volume backups. The service listed zero backups. Deployment requires private backup access and a successful isolated restore rehearsal. Local synthetic backup tests cannot establish recoverability of this volume.

| Live acceptance | Outstanding dependency |
|---|---|
| Employer worker | Operator-authorized private contract, scoped posting/application and authenticated worker state. Railway variable names do not include the contract or browser-state settings. |
| Gemini | Service variable names are present. The connector redacts their values and this test runtime lacks the private model/key injection needed for the synthetic live test. |
| Original private intake | The specified private `original.pdf` is absent. Restore the authorized original privately to run the existing original-intake test. |
| Company share | Supply the mounted authorized share and HR workstation access for write, retrieval and Excel-link verification. |
| n8n | Supply the authorized instance URL and workflow access. No n8n connector or signed-in instance was available here. The checked-in schedule stays inactive. |

## Previous recovery acceptance at `28aef29`


Baseline: `main` / `origin/main` at `b89faecda3c60d25869ba0eb40e86dc8127ac55a` (PR #26), full clone, clean before changes. Local branch `feat/lead-engineering-recovery`; no remote write. Git history contains 94 baseline commits. Refer to the branch commit for this acceptance revision. Linux, CPython 3.13.5, declared direct pins installed unchanged, Gunicorn 27.0.1, Node 24.24.0.

## Current acceptance matrix

| Area | Result | Evidence / limitation |
|---|---|---|
| Repository baseline | PASS | Non-shallow clone, clean starting tree, `git fsck`; existing remote `main` preserved. |
| Dependencies/runtime | PASS | All declared verification/production pins installed; `pip check`, demo pin checker, both Linux launchers verified. |
| Website | PARTIAL | Actual `start.sh` Flask and authenticated Gunicorn HTTP; nine core API responses each, CV and report downloads. Chromium wrapper lacks underlying executable; official browser download denied HTTP 403. No current live screenshots or full visual/keyboard acceptance. |
| Demo isolation | PASS | Two repeat scans, two synthetic CVs; original PDF/DOCX and portable ZIP verified. Regression covers separate mode stores and backup/restore. |
| Resume processing | PASS (local) | Automated extraction, invalid/corrupt, original archive, retries and identity regression. No private original supplied. |
| Jobinja employer browser | BLOCKED | No private authorized contract, browser state, rotated credential or verified browser executable. Existing fixture behavior is not live-panel evidence. |
| Dedup/retry | PASS (local) | HTTP repeat scans; regression for manifest, archive, recovery and conflicting bytes. Real-panel duplicate test blocked. |
| AI provider | BLOCKED | Live synthetic calls explicitly skipped; no authorized provider key/model available. No real CV transmitted. |
| Official evaluation | PARTIAL | Schema-v2 tests passed; read-time revalidation now also applied to scan and CLI reports, even for unseen saved records. Actual organizational rubric and data-transfer approval absent. |
| Excel/shared storage | PARTIAL | Persian RTL workbook reopened; relative ZIP/share links resolved to originals in synthetic tests. Real HR share not configured; verify mount, permissions and HR Excel client. |
| n8n | PARTIAL | Checked-in inactive 09:00 Asia/Tehran workflow and contract tests passed; no actual n8n instance/credentials available. |
| Windows | NOT RUN | Native Windows environment unavailable. |
| CI | PARTIAL | Added Python 3.13 verification workflow with browser fixture steps; no remote CI execution or publication. |
| Railway | PARTIAL | Read-only service inspection: live SUCCESS at `1afd3fdb` rather than current `main`; `/data` volume mounted, health check `/`, no staged changes, no volume backups or schedule. No deployment or production-data mutation authorized. |
| Security | PARTIAL | Bearer 401/no-store, employer scope fail-closed, report approval, archive/share mapping and mode-isolation regression. Non-exhaustive history scan of 388 text blobs found no company email, recognizable provider/GitHub key, or PEM private-key matches. Credential from supplied private brief must be rotated; never use it. |
| Documentation | PASS (current local record) | This file supersedes previous acceptance counts and prior dependency/runtime blockers; older reports are retained as history. |

## Railway read-only findings (25 December 2026)

Production `jobinja-flask` is live on `main` pinned to `1afd3fdbb3645e15aa906edbc0ba8e5cafaa1f2a` (latest successful deployment 21 December 2026, 21:07 UTC). The previously deployed `b89faec` revision is removed. Railpack, health check `/` (120-second timeout), `/data` volume, no pending changes. The connector listed provider/token/runtime variable names only; the employer contract, browser state, explicit browser-AI authorization, approval registry and HR share variable names were absent. No variable values were requested. The volume has zero backups and no scheduled backups. Before any authorized release, arrange an independent, verified private backup and safe restore rehearsal, set the exact intended source commit, and verify authenticated health and file/report endpoints. Do not initialize, reset or delete `/data`. No Railway changes made.

## Reproduction and evidence

From the branch root with CPython 3.13:

```bash
python -m pip install -r requirements-verification.txt -r requirements-production.txt
python -m pip check
python scripts/check_demo_environment.py
python -m compileall -q jobinja scripts tests
node --check jobinja/static/dashboard.js
bash -n start.sh
sh -n deploy/start-flask.sh
python -m pytest -q -ra
```

**288 passed, 5 skipped, 4.93 s** in the final suite. Skip reasons: unavailable approved Chromium, opt-in live Gemini browser pipeline, no private original supplied, opt-in Gemini and OpenAI provider calls. No test failures. Four added regressions cover unseen revoked-score publication, CLI export, conflicting employer scope and redirected share paths. The actual `bash start.sh` run returned 200 for dashboard/applications/jobs/pipeline/evaluations/rubric/reports/scans/system health, produced two complete repeat scans, downloaded both originals, reopened the RTL XLSX and ZIP-linked originals, and generated a report (201). The actual `sh deploy/start-flask.sh` run returned 401 without bearer auth and 200 with a generated synthetic token for nine core endpoints; responses set `no-store`.

All five standalone Playwright suites were attempted; no browser scenario can be accepted in this run because the system Chromium executable is missing and Playwright's download returned 403. Run the existing browser commands below on a host with a trusted executable; the CI workflow also installs one. No screenshots were produced for the current build. Do not equate any previous fixture screenshot with current visual evidence.

Next external gates: rotate the exposed employer credential; obtain employer authorization and operator-created session, a verified live posting/applicant/download contract, and controlled repeated collection; authorize and test the actual provider using synthetic text before any real CV; obtain HR rubric/privacy sign-off; mount and verify the company share from both service and HR accounts; run the existing n8n Manual Test with Header Auth; inspect backup/volume and exact release revision in Railway before an explicitly authorized release. Keep schedule, email and deployment inactive.

---

## Historical 20 December 2026 local release record


## Run the demo

Extract the entire archive into a writable directory. Use CPython 3.13. On Linux run `bash start.sh` inside JobInja. On Windows use the source archive and run `start.bat`. Open http://127.0.0.1:3000 and keep the terminal open. Stop with Ctrl+C. The source archive needs package-index access or a matching wheelhouse. The offline archive includes the Linux x86-64 wheels for the demo only. Install Python with venv and ensurepip or provide python3 with pip supporting --python. Do not copy the Linux wheels onto Windows.

Demo initializes two synthetic applications. Start a scan, wait for completion and repeat. Open a posting, inspect the applicant, download the original CV, edit the stage and note, then check history. Download the ZIP report and extract it before following relative workbook links. Restart in the same directory to verify saved changes. Keep data/demo private and separate from any real intake. The demo has no employer or AI connection.

## Authenticated mode

Follow the repository README for private storage and the provider configuration. Use the pinned production requirements and deploy/start-flask.sh for the single-worker server. The launcher disables the optional Gunicorn administration socket, which this sandbox denies. The HTTP worker requires no such socket.

Posting edits are local. Archiving does not close an external advertisement. Only empty local postings can be deleted. Manual upload is limited to active local postings in authenticated mode. Use PDF or DOCX within a 12 MiB request, including multipart overhead. Identical bytes on that posting are treated as a duplicate. Manual intake is for human review and has no automatic AI submission.

Use a separate JOBINJA_HR_APPROVAL_TOKEN and a private JOBINJA_RUBRIC_APPROVALS registry. Never share the administration token with scan clients. Configure the employer, provider, model and source rubric before granting authorization. Review the rubric in the Persian interface, confirm consent and record the approver. Revisions require fresh approval. Missing, mismatched, expired or revoked grants block scoring. Browser AI still needs separate explicit authorization. Protect external configuration, approval files and secrets independently of data backups. Verify each backup before restoring into a fresh isolated directory as described in README.

## Regression findings

The original private-directory run reproduced 259 passes, nine failures and one optional skip. The cases below are in tests/test_api.py.

| Case | Finding and correction |
|---|---|
| dashboard_listing_details_and_downloads | Loopback demo access returned 200. Check remote demo denial (403) and authenticated-mode denial (401) independently. |
| demo_app_runs_the_scored_pipeline_twice | The demo already seeds two records. Verify isolation, correct starting count and repeated scans with a shared lock filename. |
| demo_refuses_to_use_bundle_import_directory | The expected message was stale. Assert the isolation refusal. |
| scan_refreshes_mixed_resume_links_and_keeps_saved_applications | The fixture mixed a demo store with a real scan. Use a matching real store and check retained applications. |
| manifest_evaluation_and_authorized_publication, both parameter values | Patch the lazy provider in its defining module and supply a matching synthetic employer and scoped approval. Check both publication conditions. |
| manifest_incomplete_evaluations_are_visible_and_never_complete, gemini_key | Missing employer identity blocked evaluation before the missing-key check. Supply matching approval and verify the missing key. |
| Same test, failure | Patch the real provider lookup and exercise the provider failure after authorization. |
| publication_failure_keeps_private_results_for_retry | Use the correct provider lookup and authorized fixture so publication failure and retained private results are exercised. |

Two employer browser fixtures also needed current provider lookup or authorization setup. No production authorization bypass was introduced. Private directory creation, demo and real lock separation, backup integrity, scoped posting identity and a direct lxml pin are covered by implementation changes and runtime checks.

## Verification

Debian Linux, CPython 3.13.5. Run from the project directory with verification dependencies in the active environment. The browser runs used a supplied Chromium 158 executable at /tmp/chromium. The standard Playwright browser build and native Windows remain unverified.

```bash
export PYTHONPATH="$PWD" JOBINJA_TEST_CHROMIUM=/tmp/chromium
python -m pytest -vv -ra
python -m pip check
python scripts/check_demo_environment.py
node --check jobinja/static/dashboard.js
bash -n start.sh
sh -n deploy/start-flask.sh
python tests/browser_download_fixture.py
python tests/browser_employer_fixture.py
python tests/browser_product_shell_fixture.py --chromium /tmp/chromium
python tests/browser_resume_availability.py --chromium /tmp/chromium
python -u tests/browser_hr_acceptance.py
```

275 passed, 0 failed, 1 opt-in live Gemini skip and 0 deselected. Seven new pytest cases cover scan cleanup, repeated restore, posting identity, PDF and DOCX uploads with portable reports, HEAD requests and approval binding. Browser suites passed 22 download cases, 11 employer cases, four shell layouts, three availability layouts and two HR scenarios. The evidence archive includes separate HTTP and browser harnesses for Flask and authenticated Gunicorn, with synthetic inputs only. Both servers passed 1440×900, 1280×800, 768×1024 and 375×812 checks. Authenticated scans intentionally reported partial results without scoring authorization.

Three workflow structure tests passed. Live n8n execution, employer sign-in and retrieval, external AI scoring, and Windows setup through downloads remain unverified. Keep production scheduling disabled. No deployment or publication was performed. Earlier reports under docs describe prior builds. This source snapshot has no Git metadata.
