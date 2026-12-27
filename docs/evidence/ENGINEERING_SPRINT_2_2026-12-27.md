# Engineering Sprint II — synthetic verification

Baseline: PR #33 head `0c67ad6ae807f67c16d1fb1215a8d61995df3b0b`; main at start `1f013c4ca206fa4c3f5e1ab7017fb86fe963782c`. Independent stacked branch only; no production, external CVs, provider requests, deployment, or n8n activation.

## Changes and evidence

- Shared PDF/DOCX extraction limits (20 MiB imported original, existing 10 MiB manual limit, 200 pages, 500,000 extracted characters); DOCX rejects duplicate/unsafe paths, encrypted/unsupported entries, links, oversized expanded archives and missing package entries before parsing. Manual invalid uploads do not register applicants. Imported oversized originals are not published to archive. Parser failures expose fixed diagnostics; archived paths reject single backslashes and NUL.
- Provider adapters cap responses; OpenAI validates completed structured output; Gemini observes bounded retry delays rather than retrying long quota windows, resets usage metadata, and does not cache semantically invalid evidence. Existing bad cache rows are evicted on validation; corrupted SQLite reports a controlled error without external requests.
- Scan state and lock files now reject redirected ancestor directories. Concurrent duplicate manual upload regression holds the first worker at a deterministic gate and verifies 409/201/409, one saved applicant and one original. Existing atomic replacement, concurrent process lock, restart, backup and restore, and workflow tests remain unchanged and run.
- CSV neutralizes formula/control prefixes; XLSX continues to preserve literal text, relative links and numeric scores. Eliminate repeated worksheet-wide max-row/max-column scans per row by using explicit row/column coordinates.
- Local HTTP subprocess smoke verifies real loopback Flask startup, health/readiness, synthetic scan completion, workbook download and shutdown. Linux CI adds this smoke; Windows CI adds native pinned dependencies, storage/ACL/resume/report/manual/scan/launcher tests and actual batch-launcher HTTP smoke. Windows results require the runner, not Linux inference.

## Reproduction

```sh
python -m pip check
python scripts/check_demo_environment.py
python -m compileall -q jobinja scripts tests
node --check jobinja/static/dashboard.js
bash -n start.sh
sh -n deploy/start-flask.sh
python -m pytest -q -ra
python -m coverage run --branch --source=jobinja -m pytest -q -ra
python -m coverage report
python tests/launcher_http_smoke.py
python scripts/benchmark_api_fixture.py --rows 100 500 1000 5000 --repeats 10
```

Local Linux Python 3.12.16 with all pinned Demo Mode dependencies verified. Coverage before the last cache-error regression: 337 passed / 6 skipped, 75% combined statement/branch coverage. Final full suite: **338 passed, 6 skipped in 15.66s**; focused final security/provider/reporting/scan suite: 87 passed, 2 opt-in provider skips. Six skips: two opt-in live Gemini pipeline cases, one browser-dependent test, one private-original test, and opt-in real Gemini/OpenAI calls. No live external service access was authorized.

## Performance (local synthetic, not production)

Ten repetitions per Flask test-client route; P95 nearest rank, Python tracemalloc peak separately measured (not whole-process RSS); XLSX one timed export per dataset. Before = exact PR #33 head; after = row iteration fix. Both runs overlapped on same host, so API timing noise is not evidence of improvement.

| Rows | Dashboard median / P95 ms (after) | Applications median / P95 ms | Jobs median / P95 ms | API peak MiB (max) | XLSX before / after ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 3.65 / 6.66 | 4.24 / 4.99 | 1.91 / 3.09 | 0.35 | 38.89 / 35.08 |
| 500 | 12.45 / 12.86 | 10.73 / 11.14 | 8.19 / 8.37 | 1.32 | 375.44 / 221.34 |
| 1,000 | 24.84 / 29.24 | 20.27 / 104.38 | 16.02 / 20.16 | 2.63 | 1371.02 / 429.71 |
| 5,000 | 139.65 / 223.87 | 105.92 / 198.79 | 86.79 / 224.17 | 13.18 | 36971.39 / 1597.52 |

5,000-row XLSX measured ~23x faster (one sample per variant). 100-row paginated application response stays around 34.2 KB at all sizes. JSON snapshot parsing still scales linearly; no claim of production load, browser rendering speed, or long-duration memory leak verification.

## Remaining limits

- All seven local browser fixture/acceptance entry points were attempted; no accepted screenshots or successful browser journey. `/usr/bin/chromium` is a shell launcher whose required `/usr/lib/chromium/chromium` is absent; Playwright reports browser launch closure. Existing browser CI installation and suite retained. No actual RTL/responsive sign-off.
- Native Windows and CPython 3.13 execution require GitHub Actions. Local Unix shell syntax checked; real Flask subprocess worked using 3.12.16, not the strict 3.13 shell launcher.
- Existing backup/restore and n8n contract tests are synthetic/offline; no encrypted production backup acquisition, live n8n connectivity, provider billing/keys, employer authentication, or deployment.
- No claims of exhaustive penetration testing or full concurrency/fault matrix; no changes to application architecture, branding or AI 1 branch.

## Native Windows CI follow-up

First pushed workflow run 52069779095 exposed nine native directory/ACL failures and one platform-normalized malformed ZIP fixture (79 passed, 10 failed). Rather than permitting other identities, new directories now get an explicit current-user-only DACL and owner, with encoded PowerShell arguments and safe reason codes; existing directory ACLs are verified, never silently rewritten. The archive validator checks original ZIP entry names before platform normalization. Synthetic report tests now let the application create private child directories. Added Unicode private-directory reopen regression. Follow-up Linux full suite: 339 passed, 6 skipped (17.38s; before the final original-ZIP-name check, which was separately focused-tested). Native CI rerun required.

Second run 52070154579: Linux—including all seven Chromium acceptance commands—passed. Windows ZIP fixture passed; remaining private-directory setup failures (80 passed, 10 failed) confirmed that PowerShell ACL mutation was not reliable on the native runner. The third revision uses Windows `CreateDirectoryW` with a protected security descriptor containing only the current user SID and owner, avoiding post-creation ACL mutation. Existing directories are still checked, never rewritten; a new synthetic regression verifies broader existing access is refused repeatedly. Linux regression passed 339 tests before the additional ACL regression, and the five focused private-directory tests passed after it. Native validation depends on the next CI run.

Third native run 52070523516 isolated the blocker to PowerShell's ACL read (80 passed, 11 failed); atomic directory creation did not raise an error. Replaced that dependency with direct Windows `GetNamedSecurityInfoW`, `EqualSid`, `GetAclInformation` and `GetAce` verification: require the actual current-user owner, a non-null DACL, and only basic allow ACEs for that SID; reject unsupported ACEs and verify without mutation. Read errors remain fail-closed with a fixed message plus numeric Windows error. The prior published checkpoint passed 340 local tests / 6 skips. Windows revalidation remains mandatory.
