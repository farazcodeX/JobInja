# M11 M10 findings and full regression

## Objective and verified base

Fix corrected-source recovery and stale resume availability, then rerun the complete offline workflow. The clean starting branch was `feat/m10-full-verification` at `d01f5ff26dcb4d781dbaef69fca42fe49518e503`. Remote `main` was its parent at `719392db5fa2f0110b6bfd444043f1442b99501a`. M10 was one commit ahead and had not been merged, so M11 branched from the verified M10 commit. The historical M10 report remains intact.

## Finding A. Corrected CV recovery

**Reproduced before implementation.** A synthetic corrupt PDF reached the downloaded checkpoint and failed extraction. Replacing the bundle source under the same ID left it at that checkpoint. The collector keyed the archive name on application identity alone and reused the saved corrupt copy. It had no content comparison or authorized checkpoint transition to a corrected artifact.

**After the fix.** Local bundle entries provide a SHA-256 digest. The collector compares incoming bytes with the current archive, including legacy archives. It stages new bytes, verifies the digest after the copy, and atomically publishes the file before updating the JSON checkpoint. The version name combines application identity and content digest. An extraction failure or review outcome allows a differing source to become the active archived version for the same record. Previous bytes remain available in the private archive. An unreadable retry still fails without scoring. An interruption before the JSON update leaves the prior active path and workbook intact. The next run can reuse the safely published version.

Once extraction succeeds, conflicting bytes flag a manual review outcome. The saved original, checkpoint, and existing evaluation are preserved. Resubmitting the active archived version clears the conflict. Successful retries and repeated scans retain one row per application. Posting and application IDs keep independent records.

## Finding B. Resume availability

**Reproduced before implementation.** Removing an archive produced a 404 on download while list and detail responses still considered the path available. The response was based on metadata alone. The detail dialog kept the download button after a failed request.

**After the fix.** List, detail, and download routes use the same contained regular-file check. Details return a null URL when the archive is unavailable. A file disappearing between lookup and send still gets the same 404. The dashboard renders an unavailable state in the details dialog and replaces a stale button after a 404. Restoring the file and loading details again restores the download control.

## Changed files

| Area | Files |
| --- | --- |
| Python | `jobinja/collection.py`, `jobinja/jobinja_export.py`, `jobinja/storage.py`, `jobinja/resume.py`, `jobinja/api.py`, `jobinja/demo.py` |
| Dashboard | `jobinja/static/dashboard.js` |
| Regression tests | `tests/test_collection.py`, `tests/test_api.py`, `tests/browser_resume_availability.py` |
| Documentation | `README.md`, `docs/ROADMAP.md`, this report |

The existing Flask, JSON, reporting, and n8n architecture remains in use. No runtime dependencies were added. The optional browser check uses Playwright and Chromium.

## Automated regression

Both initial targeted tests failed for the expected reasons on M10. After implementation, **37 targeted collection and API cases passed**. The full suite recorded **77 passed, 0 failed, 0 skipped** under Python 3.12.14 and pytest 9.2.0. The suite includes 12 new cases covering recovery and workbook contents, unsuccessful correction, conflicting versions, a copy consistency failure, a checkpoint interruption, legacy data, same-posting distinct applications, blocked archive targets, availability, guarded downloads, and conflict propagation.

| Coverage measure | M10 | M11 |
| --- | --- | --- |
| Python statements | 716 / 770, 92.99% (rounded 93%) | 782 / 838, 93.32% (rounded 93%) |
| Statements and branches combined | No measurement | 92%. Coverage.py reported 192 branch opportunities and 18 partially covered branches. |

Executed from the repository root using the M10 verification virtual environment. Playwright 1.65.3 was installed there for the browser check.

```sh
audit=$(cat /tmp/jobinja-m10-current)
"$audit/venv/bin/python" -m pip check
node --check jobinja/static/dashboard.js
"$audit/venv/bin/python" -m pytest -q tests/test_collection.py tests/test_api.py
"$audit/venv/bin/python" -m coverage run --data-file=/tmp/jobinja-m11.coverage --source=jobinja -m pytest -q
"$audit/venv/bin/python" -m coverage report --data-file=/tmp/jobinja-m11.coverage -m
"$audit/venv/bin/python" -m coverage run --branch --data-file=/tmp/jobinja-m11-branch.coverage --source=jobinja -m pytest -q
"$audit/venv/bin/python" -m coverage report --data-file=/tmp/jobinja-m11-branch.coverage -m
PYTHONPATH=. "$audit/venv/bin/python" tests/browser_resume_availability.py --chromium /usr/bin/chromium
```

## Offline, browser, and automation acceptance

| Check | Evidence |
| --- | --- |
| Bundle, Flask, and Excel | Real local HTTP scan with a synthetic PDF and DOCX under separate job descriptions and a deterministic provider. Initially the corrupt PDF failed without a score and the DOCX scored 70. After correction under the same application ID, both scored 70, each retained its Persian explanation and a missing certificate criterion. Reopening Excel showed two rows, both correct scores, summaries, missing criterion IDs, and links to the originals. The corrupt archive remained intact and input files were untouched by the application. A repeat scan left the JSON bytes unchanged and kept two rows. |
| Flask/API | The regression suite exercised all routes, anonymous and bad-token responses, 404 handling without internal paths, state and filters, cross-process locking, containment, preserved evaluations, conflict status, and existing file downloads. |
| Chromium dashboard | The committed check passed at 1440 × 900, 768 × 1024, and 375 × 812. Each verified a missing file on load, a file removed after details opened, button removal after the actual HTTP 404, restoration, PDF bytes, RTL rendering, dismissal, repeat scan with two visible records, and absence of unexpected console errors or page overflow. |
| n8n and dashboard | n8n 2.50.7 imported and ran the existing workflow against local Flask. The integrated demo produced two evaluated applications and the expected PDF/DOCX links. Desktop and mobile rendered the records and the manual repeat retained both originals and their checkpoint snapshot. |
| n8n outcome checks | A normalized-bundle run repeated without a duplicate. An invalid manifest caused a failed Flask scan and a failed n8n execution. Tested overlapping-run polling against a fixture returning 409 and subsequent statuses. An actual n8n run hit the 60-poll timeout on an accelerated test copy. A loopback SMTP sink received the expected outcome. An isolated temporary copy fired on an accelerated cron. The exported workflow still uses 09:00 Asia/Tehran. |

Additional local harness commands reused the M10 fixtures and temporary loopback services. The synthetic HTTP harness was invoked with `PYTHONPATH=. "$audit/venv/bin/python" /tmp/jobinja-m11-offline.py`. The n8n checks ran with `N8N_RUNNERS_BROKER_PORT=45701 bash /tmp/jobinja-m9-smoke.sh`, `N8N_RUNNERS_BROKER_PORT=45702 bash /tmp/jobinja-m8-email.sh`, `N8N_RUNNERS_BROKER_PORT=45703 timeout 90 bash /tmp/jobinja-m10-timeout.sh`, `timeout 75 bash /tmp/jobinja-m10-schedule.sh`, and `N8N_RUNNERS_BROKER_PORT=45704 bash /tmp/jobinja-m8-smoke.sh`. No local test services are required to keep running.

## Remaining limits and acceptance verdict

- Both Jobinja hosts again returned proxy HTTP 403 with no origin response. Employer credentials were unset. Bontech must provide an authorized integration or supported export, representative sanitized data, and permission to verify native collection behavior and side effects before live acceptance.
- Live provider access and applicant-data approval remain unverified. The OpenAI key was unset and normal regression used deterministic providers.
- Local XLSX links resolved. Actual HR shared-folder access, production HTTPS/WSGI, real scheduled execution and HR email, network-filesystem behavior, and power-loss recovery remain deployment checks.
- If an archive file is removed, an existing workbook may still contain its prior link. Export retains the previous workbook if a required original is missing. Restore the original and regenerate the workbook to reconcile it.

M11 meets offline acceptance. The working branch is `feat/m11-m10-findings-hardening`. The closure message records the exact final commit and verified push.
