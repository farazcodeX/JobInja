# JobInja local release | 20 December 2026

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
