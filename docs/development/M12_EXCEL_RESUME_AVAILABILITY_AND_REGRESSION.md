# M12 Excel resume availability and reporting reliability

## Objective and base

Make the Persian Excel export resilient when an archived CV is unavailable. The verified base was `origin/main` at `1e97561190dab02b1c0956d27aedebb40ca1956b`, which includes M10 and M11. The checkout was clean and there was no existing M12 branch.

## Reproduction and root cause

On the merged M11 base, the synthetic offline demo produced a workbook with two links. Removing one archived PDF and rescanning raised `FileNotFoundError`. The old workbook remained byte-for-byte unchanged and still contained the stale link. The workbook exporter used a separate path check that raised on an unavailable original during row construction, before it could publish the new workbook.

## Implementation and decisions

- Reporting now uses the shared archive resolver, also used by collection and the API. It requires a readable regular file inside the archive and rejects absolute paths, parent traversal, escaping symlinks, symlink loops, and invalid path names. Missing or inaccessible files resolve as unavailable.
- The resume column retains the Persian link label and encoded workbook-relative link for a valid archive. An unavailable file gets `فایل رزومه در دسترس نیست` without a hyperlink. Application rows, scores, summaries, missing qualification fields, dates, and status columns remain present. A later export restores a link when the original returns.
- An absent archived file on a pending extraction leaves its saved checkpoint and issue as they were. An already evaluated application keeps its saved evaluation. JSON remains the source of truth.
- Workbook generation still builds a temporary XLSX and publishes it with atomic replacement. An unrelated save or replacement failure propagates, preserves the existing workbook, and cleans up the temporary file.

### Changed files

| Area | Paths |
| --- | --- |
| Implementation | `jobinja/reporting.py`, `jobinja/resume.py`, `jobinja/collection.py` |
| Tests | `tests/test_reporting.py`, `tests/test_collection.py`, `tests/test_api.py` |
| Documentation | `README.md`, `docs/ROADMAP.md`, this report |

The existing Flask routes, dashboard JavaScript, and n8n workflow are exercised without changes. No runtime dependencies were added. M10 and M11 reports remain historical records.

## Regression verification

| Check | Result |
| --- | --- |
| Reporting and adjacent integration tests | **58 passed**, including **19 reporting cases**. Reopened workbooks verified the exact headers, Persian labels, frozen header, RTL, filtering, conditional score formatting, encoded relative links, and mixed or all-missing rows. Cases included PDF and DOCX restoration, unset paths, unsafe paths, unreadability, and a partial save or replacement failure preserving an earlier workbook. |
| Full suite | **94 passed, 0 failed, 0 skipped**. This retained M11 regression coverage for corrected CV recovery, content hashing, artifact preservation, conflicts, availability, download 404s, and deduplication. |
| Python coverage | **790 of 841 statements, 93.94%** (rounded 94%). M11 measured 782 of 838 (93.32%). Coverage.py measured Python statements in `jobinja/`. |
| Dependency and syntax checks | `pip check` returned no broken requirements. The dashboard JavaScript passed Node syntax checking. The repository has no configured formatter or linter command. |
| Offline collection and Flask | Against a running local Flask bundle importer, a synthetic PDF and DOCX both received scores of 70 after the initial corrupt PDF was recovered. Removing the active PDF and rescanning completed successfully. The protected workbook still showed two scored rows, both missing-certificate entries, one valid DOCX link, and no PDF hyperlink. Restoring the PDF and rescanning restored both links. Repeating kept two application records and the exact JSON bytes. |
| Chromium | The committed M11 regression passed at 1440 × 900, 768 × 1024, and 375 × 812 for unavailable-on-load, 404 after opening details, restoration, a valid download, and repeat scan. |
| n8n and Flask | The existing workflow ran through the local Flask demo in n8n 2.50.7. Its missing-PDF and restored-PDF runs completed. Fetching the protected report after each run showed the expected link state, exactly two scored rows, and unchanged JSON. |

### Exact commands

Executed from the repository root using the existing Python 3.12.14 verification environment. The two temporary integration harnesses use synthetic data and loopback services.

```sh
audit=$(cat /tmp/jobinja-m10-current)
"$audit/venv/bin/python" -m pip check
node --check jobinja/static/dashboard.js
"$audit/venv/bin/python" -m pytest -q tests/test_reporting.py tests/test_collection.py tests/test_api.py
"$audit/venv/bin/python" -m coverage run --data-file=/tmp/jobinja-m12.coverage --source=jobinja -m pytest -q
"$audit/venv/bin/python" -m coverage report --data-file=/tmp/jobinja-m12.coverage -m
PYTHONPATH=. "$audit/venv/bin/python" tests/browser_resume_availability.py --chromium /usr/bin/chromium
PYTHONPATH=. "$audit/venv/bin/python" /tmp/jobinja-m12-offline.py
N8N_RUNNERS_BROKER_PORT=45721 bash /tmp/jobinja-m12-n8n.sh
```

## Remaining limitations and acceptance

Workbook links reflect the archive when the report is generated. Removing or restoring a file after generation requires another export. Local path resolution verifies access on the server. HR's Excel client, actual shared-folder permissions, production n8n delivery and deployment, and live AI calls remain unverified. A read-only probe of both Jobinja hosts again received proxy HTTP 403, and employer and OpenAI credential variables were unset.

M12 meets offline reporting and regression acceptance. It is ready for review on `feat/m12-excel-resume-availability`.
