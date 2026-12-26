# JobInja final release readiness audit

> Historical audit. For the current local-only release gate, see [remaining live acceptance](evidence/REMAINING_LIVE_ACCEPTANCE_2026-12-26.md).

**Verdict as of December 6, 2026 in Tehran: the offline Python and Flask internship demonstration passed. The full release is not ready with the audited n8n dependency set.** n8n passed functional tests in isolation, but its dependency audit reported critical and high-severity findings. Live Bontech integrations remain externally blocked.

The [native employer collection follow-up](development/NATIVE_EMPLOYER_COLLECTION.md) records the browser runner and the remaining live checks. Results below describe the audited baseline.

## Baseline and clean setup

- Repository: `farazcodeX/JobInja`. Fetched and confirmed `origin/main` at `1c11e3544b98e7e9367a82160b6416a8af604d8f`. M10, M11, and M12 had merged. The checkout was clean and the audit branch did not exist.
- Branch: `chore/final-release-readiness`, created from that commit. The baseline ran in a separate clean Git worktree with a newly created Python 3.12.14 venv. Runtime and development requirements were installed from their manifests. All application modules imported, and the README demo command produced two rows with credential variables unset and no prior generated data.
- The baseline reproduced **94 passing tests** and **790 of 841 statements (93.94%)**. The final implementation ran using that clean installation with the documented optional verification requirements added. The README Flask command started on loopback and returned an authenticated empty dashboard. The acceptance harness invoked the actual bundle-import CLI.
- Optional environment: Node.js 24.22.3, Chromium from the system, Playwright 1.65.3, Coverage.py 7.18.0, and a fresh n8n 2.50.7 install from cached npm packages. Each integration run created new n8n instance data and credentials. Linux and POSIX locking are the verified environment. The Playwright-managed browser download was outside the test run because system Chromium was available.

Reviewed the README, architecture, roadmap, M10–M12 reports, tracked source tree, extraction, evaluation and provider, storage, collection and bundle CLI, workbook exporter, Flask and scan state, demo, dashboard template/CSS/JavaScript, n8n JSON, dependency manifests, ignore rules, and tests. The historical reports were preserved.

## System verification

| Subsystem | Status | Evidence |
| --- | --- | --- |
| Resume extraction | PASS | Synthetic multipage PDF and DOCX with Persian paragraphs, table/merged cells, whitespace and zero-width non-joiner tests. Missing, empty, corrupt, password-protected, unsupported, sparse, and simulated unreadable inputs produced the expected outcomes. Sparse files retain partial text for review. |
| AI evaluation | PASS | Deterministic and mocked tests covered two job descriptions, rubric versions, structured Persian output, required fields and criteria, invalid JSON, provider timeout and evaluation retry. The SDK adapter generated a strict structured-output request with response storage disabled. |
| Scoring and evidence | PASS | Python used rubric weights and verified verbatim quotes. Tests distinguished full and partial support, explicit shortfall, and insufficient evidence. Out-of-range and non-finite persisted scores now fail validation. Synthetic integrated results scored 70 and 35 and both recorded the missing certificate. |
| JSON persistence | PASS | Checked composite identity, schema validation, locked writes, atomic replacement and retry, checkpoint invariants, and refusal to overwrite invalid snapshots. A second process could not acquire the writer lock during a run. |
| Recovery and deduplication | PASS | Verified duplicate bundle entries, repeated imports, same application ID on separate postings, distinct IDs on one posting, corrected corrupt originals, prior artifact preservation, conflicts after successful extraction, interrupted copy and checkpoint writes, and unchanged snapshots on repeat. |
| Collection/import | PASS | Actual normalized-bundle CLI and Flask scans processed both file types and kept exact source bytes. Exercised schema, IDs, rubrics, job associations, unsupported/missing files, path containment, and copy verification. Native Jobinja collection is listed separately. |
| Excel reporting | PASS | Reopened workbook and compared both data rows to JSON, including Persian summary and reason, numeric score, missing qualification, date and status. Verified RTL, headers, frozen/filter rows, score formatting, encoded relative links, literal applicant strings, unavailable and restored originals, and preservation of the previous workbook on failed writes. |
| Flask/API | PASS | Tested all seven protected endpoints, invalid and missing bearer tokens, authorized downloads, JSON error schemas, private-path redaction, invalid IDs and sorting, scan status and overlap, storage error and download races. Real loopback checks confirmed 202 polling and downloads. |
| Dashboard | PASS | Ran both the release browser harness and M11 availability harness at **1440 × 900**, **768 × 1024**, and **375 × 812**. Verified authentication, stats, search, filters, sorting distinct scores, Persian details/evidence, downloads, failed and successful scans, logout, stale download removal and restoration. The final runs had no unexpected console errors or page overflow. |
| n8n workflow behavior | PASS | Imported the real workflow into isolated n8n 2.50.7. Verified actual Flask requests, distinct run IDs, completion/failure, a 409 fixture that continued polling its active ID, and a 60-poll timeout with an accelerated wait. n8n's cron library confirmed 09:00 Asia/Tehran. Two test outcomes reached a loopback SMTP sink. |
| Complete offline E2E | PASS | Fresh store and synthetic manifest, two postings sharing an application ID and a duplicated manifest entry. See the acceptance evidence below. |
| Application security checks | PASS | Verified route auth, cache prevention, CSP, contained file access, and literal spreadsheet cells. Tested storage/error messages with synthetic data. Tracked names and diff checks found no committed actual CVs, workbooks, .env, or matching private-key/API-token patterns. |
| n8n dependency release gate | FAIL | `npm audit --omit=dev --json` returned exit 1 for the isolated n8n installation. See unresolved findings. |

## Full offline acceptance evidence

1. An empty store received a synthetic corrupt PDF and a valid DOCX mapped to different postings. A second entry repeated the DOCX application. The initial scan retained two records, assigned no score to the corrupt PDF, and gave the DOCX 35 with its expected rubric, exact quote, and missing certificate.
2. The same application ID and corrected PDF reached the exported checkpoint at score 70. The earlier corrupt archive remained byte-for-byte intact. Both Persian summaries, explanations, missing criteria, original links, dates, and statuses matched the JSON records in the downloaded workbook. Only two evaluations ran across all repeat scans.
3. Removing the active PDF kept both workbook rows and the DOCX link. The PDF cell was unavailable without a hyperlink. Restoring it brought the hyperlink back. The separate browser availability run confirmed an absent file on load, a file removed after details opened, an HTTP 404, and a working download after restoration.
4. Chromium signed in and read the actual Flask records. Manual rescans, a deliberately failed scan, and the n8n scan were visible through the protected API. The final JSON digest, both source files, and the preserved corrupt archive matched their expected bytes. Temporary servers and test data were scoped to the harness and cleaned up.

## Defects reproduced and fixed

| Severity | Before | Fix and regression |
| --- | --- | --- |
| High | An XML-forbidden character in valid applicant text aborted the entire workbook and openpyxl included the value in its exception. | Strip only XML-forbidden characters at the workbook boundary. Reopen the result and verify that the row remains and a leading equals sign is still literal text. |
| Medium | A looping resume symlink in a manifest escaped as a path-bearing runtime exception. | Normalize resolution failures into a sanitized validation error. Verify that the error excludes the synthetic directory. |
| Critical data-integrity validation | A persisted evaluation could accept scores below zero, above 100, or NaN. Normal scoring already used bounded weights. | Bound result scores and evidence coverage during validation, and disallow non-finite scores. Regression cases cover all three invalid scores. |
| Medium | A workbook removed after lookup returned generic storage HTTP 503. | Return the same 404 used for an initially missing workbook. Verify the status and sanitized body with a simulated file-removal race. |
| Low | Chromium's default icon request returned HTTP 404 and logged a browser error. | Serve a public empty 204 for the icon probe. The route and full browser harness cover the correction. |

The initial targeted tests reproduced the XML exception, path leak, invalid-result acceptance, incorrect API status, and icon 404 before the fixes. An initial provider-timeout regression failed while building its SDK stub. Supplying the expected headers interface allowed the test to exercise the actual adapter, which handled the timeout as an evaluation error.

## Final commands and counts

**108 passed, 0 failed, 0 skipped.** Final Python statement coverage measured **805 of 853 statements (94.37%)**, up from the reproduced M12 baseline of 93.94%. Browser and n8n checks ran separately. The repository has no configured Python formatter, linter, or dependency-vulnerability scanner. `pip check` and the JavaScript syntax check passed.

From a new venv with the relevant commands available:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
python -m pip install -r requirements-verification.txt
python -m pip check
python -m pytest -q
python -m coverage run --source=jobinja -m pytest -q
python -m coverage report -m
node --check jobinja/static/dashboard.js
python -m jobinja.demo
python -m flask --app jobinja.api:create_app run --host 127.0.0.1 --port 3000
PYTHONPATH=. python tests/browser_resume_availability.py --chromium /usr/bin/chromium
PYTHONPATH=. python tests/run_release_acceptance.py --chromium /usr/bin/chromium \
  --n8n "$n8n_verify/node_modules/.bin/n8n"
npm --prefix "$n8n_verify" audit --omit=dev --json
```

The audit used temporary coverage paths and free loopback ports. The n8n executable was installed into a fresh prefix with `npm install --prefix "$n8n_verify" --offline --cache "$n8n_cache" --no-audit --no-fund n8n@2.50.7` before running the separate npm audit. The Flask README smoke used a temporary token and an empty data directory. No previous temporary integration scripts are required for the committed harness.

## Unresolved findings and external acceptance

| Severity or boundary | Status | Remaining requirement |
| --- | --- | --- |
| Critical/high, optional third-party automation runtime | FAIL | The npm audit counted **156 affected package entries**, including **30 critical and 78 high**, with `n8n` itself listed high and `n8n-nodes-base` critical. These are aggregate dependency findings. Reachability in the shipped workflow was not assessed. The test runtime stayed on loopback with synthetic inputs. Qualify an approved n8n build and rerun dependency and workflow checks before release. |
| Employer integration | BLOCKED | Both Jobinja hosts returned CONNECT proxy HTTP 403, with no origin response. Employer credentials were unset. Obtain Bontech's authorized integration or supported export and verify IDs, original downloads, and any applicant-status changes. |
| Provider and applicant data | BLOCKED | No approved live provider or API key was available. Routine checks used mocks. Resume content is passed as data, and the adapter has no applicant tools or unrelated records. Pattern-based contact masking, exact quote checks, and structured validation do not establish that a live model's narrative or interpretation is correct or immune to prompt injection. Use approved data handling and human review. |
| HR archive | NOT RUN | Local workbook links resolved. Real Excel client access and HR share permissions require the target workstation and environment. |
| Production deployment | NOT RUN | Private HTTPS/WSGI, the production n8n schedule and HR mail, network filesystem locking, and power-loss recovery require target-environment verification. |
| Python advisory scan and other browser engines | NOT RUN | Installed dependency consistency was checked with pip. No Python advisory audit or Safari/Firefox verification ran. |

## Changed files

- Application: `jobinja/api.py`, `jobinja/evaluation.py`, `jobinja/jobinja_export.py`, `jobinja/reporting.py`.
- Tests: `tests/test_api.py`, `tests/test_collection.py`, `tests/test_evaluation.py`, `tests/test_reporting.py`, `tests/test_resume.py`, `tests/release_n8n.py`, `tests/run_release_acceptance.py`.
- Reproducibility and documentation: `.gitignore`, `requirements-verification.txt`, `README.md`, `docs/FINAL_RELEASE_READINESS_AUDIT.md`.

**Final assessment:** The internship demonstration can be run with the Python CLI and dashboard alone, using only synthetic data and fixture evaluations. Optional n8n automation worked under controlled local testing. The full release has an unresolved automation dependency gate and no verified live Bontech deployment.
