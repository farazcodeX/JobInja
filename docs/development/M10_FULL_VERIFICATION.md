# M10 Full project verification

## Release assessment

The offline JobInja workflow passed end-to-end verification on the M9 merge, `719392d`. A fresh demo went from an n8n trigger to two scored applications with original PDF and DOCX files, a Persian Excel workbook, and a working browser dashboard. A dashboard rescan left the original files and JSON state unchanged. Approved-bundle import also worked independently of the synthetic demo.

Live employer-panel collection is blocked in this environment. The two recovery findings below matter for live operations even though the offline demonstration passed. This milestone records test results only.

## Scope and environment

| Item | Tested environment |
| --- | --- |
| Source | `origin/main` at the M9 merge, `719392db5fa2f0110b6bfd444043f1442b99501a`, a clean starting checkout |
| Python | Python 3.12.14, fresh venv, project requirements installed from the checked-in manifests |
| Test and coverage tools | pytest 9.2.0 and Coverage.py 7.18.0 |
| Browser | Chromium 156, desktop at 1440 × 900 and mobile emulation at 390 × 844 |
| Automation | n8n 2.50.7 on Node 24.22.3, isolated instance data and synthetic Header Auth credential |
| Data | Generated sample resumes, synthetic job rubrics, mock provider responses, temporary output directories |

`pip check` returned no broken requirements. `node --check jobinja/static/dashboard.js` passed. Tests used local Flask, temporary JSON and XLSX files, isolated n8n data, and a loopback SMTP sink. No actual CVs were used and no emails were sent to HR.

## Automated results

**65 passed, 0 failed, 0 skipped.** The instrumented run measured **93% statement coverage** across `jobinja/` (716 of 770 statements). The coverage measurement applies to pytest, while the independent CLI, browser, and n8n checks below exercised additional paths. It does not measure branch coverage, JavaScript coverage, or the coverage of external integrations.

| Suite | Count | What passed |
| --- | ---: | --- |
| Resume extraction | 11 | Multipage PDF, Persian DOCX and merged table cells, missing and malformed inputs, zero-byte files, protected PDFs, and blank or sparse documents flagged without usable-text success |
| Evaluation | 16 | Different results for two job rubrics, weighted scoring and score limits, missing evidence versus explicit shortfall, rubric validity, Persian output shape, quote checks, basic contact masking, malformed JSON, mocked OpenAI request shape and incomplete response |
| JSON storage | 7 | Job-scoped deduplication, separate postings for the same application ID, saved checkpoints and retry, invalid-store protection, preservation after a failed atomic replacement, contention from a second process |
| Excel report | 4 | Persian text and RTL layout, literal spreadsheet values, resume link targets, refusal of paths outside the resume folder, preservation and regeneration after failed export, repeatable demo rows |
| Collection | 7 | Posting and rubric association, original file bytes, unsupported and corrupt documents, download and listing interruption, evaluation retry without another copy, path validation, optional evaluation |
| Flask API and demo | 18 | All seven API routes reject missing or incorrect tokens, public shell exposes no credentials or records, dashboard metrics and filters, protected resume/workbook downloads, asynchronous and overlapping scans, error states, repeat scan and demo directory isolation |
| n8n workflow contract | 2 | Import defaults, timezone and daily cron configuration, safe credential references, status polling and completion/failure wiring |

Python statement coverage by module was 98% for API and evaluation, 97% for reporting and extraction, 96% for storage, 95% for collection, 89% for scans, 87% for the OpenAI adapter, 84% for the demo, and 69% for the bundle module. The standalone program checks covered the two command entry points outside the instrumented run.

## Independent execution checks

| Check | Result and evidence |
| --- | --- |
| M0 setup and repository | Verified the M9 merge and clean checkout. Installed the project in a fresh venv. Started the components required by the implemented workflow. |
| M1–M4 offline CLI | Ran `python -m jobinja.demo --output-dir <temporary directory>` twice without credential variables. Got two evaluated applications, one PDF and one DOCX. Opened an independently regenerated workbook with openpyxl and verified two score cells, the RTL flag, and both relative links. The original and snapshot SHA-256 values and modification times matched after rerunning. |
| M5 local bundle CLI | Imported a manifest referring to a missing DOCX and saw a failed item without losing the record. Supplied the original and reran to reach `extracted`; the copied bytes matched. An invalid manifest and a model request without an API key each exited with status 2. The invalid-input response omitted the synthetic private marker and preserved existing data. |
| M6 Flask | Started actual loopback Flask instances for browser and n8n tests. Verified that run IDs reset while two scored records persisted when a new app instance opened the store. A separate data set verified ascending and descending score order, including a zero score and an unscored row, along with mean and pending count. |
| M7 dashboard | Against a running Flask server, checked invalid and valid token entry, counts, name search, job and status filters, score-sort control, candidate detail and keyboard dismissal, DOCX and XLSX downloads, scan polling and list refresh, logout, and empty browser storage for the token. Verified no page-level horizontal overflow at the mobile width. |
| M8 n8n + Flask | Imported and executed the workflow twice against a running Flask bundle importer. Both POSTs were followed by polling their returned IDs and the store retained one application. An invalid manifest produced a failed Flask scan and a failed n8n execution. |
| M8 n8n overlap and email | A local test endpoint returned 409, then `running`, then `completed`. n8n polled the reported active ID twice. The enabled SMTP node delivered the expected run ID and completion subject to a local sink. |
| M8 n8n schedule | Published a temporary copy with an eight-second cron interval. It fired automatically and polled the local stub. Separately, n8n’s cron library evaluated the unchanged export as 09:00 Asia/Tehran (05:30 UTC on December 5, 2026). |
| M8 n8n polling limit | A local endpoint kept a run in `running`. The real n8n engine returned `poll_timeout` after exactly 60 status requests. The temporary test copy used a zero-second delay to exercise the full loop quickly. |
| M9 one flow across n8n, browser, and workbook | On a fresh Flask demo, n8n produced two evaluated and exported records under different posting IDs. Desktop and mobile both showed the results. The desktop opened the evaluation and downloaded the original PDF and workbook. The following dashboard rescan kept two rows and did not rewrite the originals or snapshot. |

The initial parallel n8n bundle and combined checks exited before producing execution output. Each passed after rerunning with a separate n8n runner broker port per isolated instance. This affected the verification harness and did not require a repository change. Local services were stopped after their checks.

## Reproduced findings

| Severity | Finding and reproduction | Impact |
| --- | --- | --- |
| Medium | Import a corrupt file with a supported extension. Once it reaches `downloaded` and extraction fails, replace the source in the bundle with a valid file at the same path and rerun. The saved corrupt copy remains and the next scan still reports an issue. | Keeping the first original protects evidence, but there is no supported replacement step for a corrected resume under the same application key. A temporary missing file before the download checkpoint did recover on retry. |
| Low | After a completed demo scan, remove one archived resume in the temporary directory. Applicant detail still reports `resume_available: true`, while the authenticated file route returns 404. | The UI offers a download from stored metadata even when the file has been removed. The download route correctly refuses to serve a missing file. |

## Blocked and unverified checks

- **Native Jobinja collection.** Both `https://jobinja.ir` and `https://panel.jobinja.ir` returned HTTP 403 to the proxy CONNECT request. There was no origin HTTP response. Employer credential variables were unset. An official API/export format, account authentication, native posting/application identifiers, original download behavior, and whether viewing changes application status require a Bontech-authorized live test.
- **Live OpenAI and scoring quality.** The API key was absent. The provider adapter was exercised with mocks and the demo used deterministic outputs. Actual provider availability, model response quality on representative CVs, and Bontech approval for applicant data are pending.
- **Excel on the HR shared folder.** The workbook was reopened and both link targets resolved on local storage. Clicking through in HR's Excel client with its actual shared-folder permissions remains pending.
- **Production scheduling and delivery.** Test n8n instances and local SMTP were exercised. Bontech's n8n host, network, credentials, actual 09:00 delivery, and HR mailbox were outside this environment.
- **Other platforms and durability.** Browser verification used Chromium. Production HTTPS/WSGI deployment, network filesystems and power-loss recovery were outside the test scope.

## Reproduce the local verification

```sh
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -vv
node --check jobinja/static/dashboard.js
python -m jobinja.demo --output-dir data/demo
```

For the combined check, set a private `JOBINJA_API_TOKEN`, run `python -m jobinja.demo --serve`, and import the workflow as described in the README. Run **Manual Test** in n8n, then sign in to the dashboard and repeat the scan. Verify two records, both evaluation summaries, and both original links in the workbook. Use a fresh demo directory if starting from an empty store.

The report branch is `feat/m10-full-verification`. The closure message records the verified remote commit.
