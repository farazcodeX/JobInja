# Engineering completion · 30 December 2026

Historical baseline evidence. The integration checkpoint below supersedes the earlier branch statuses.

## P0 · HR approval timestamps

Base main `a4f6401c7cda8b0db2f928e2bbd9c6956e7c2225` (merge #44).
Branch `feat/jobinja-engineering-completion-2026-12-30`.
Implementation `f5ddb87a602bf433385557400be2b8bf524b1e28`.
Final tested source and regression commit `a348b53847c6e5c571e3b7fcb0082229bc2a640a`.
The follow-up evidence and checksum commits change no executable files. Resolve the delivery SHA with `git rev-parse HEAD` and check its Actions runs on the PR before merge.

**VERIFIED locally.** On the base, three new intake cases completed evaluation despite malformed approval data. Pydantic interpreted compact future dates such as 20271231, including quoted digits, as Unix seconds in 1970. It also accepted a numeric expiry. This could allow CV processing before the intended approval date.

In jobinja/evaluation.py, RubricApproval now validates input before datetime coercion. Registry timestamps must have a calendar date, time and explicit timezone, e.g. `2026-12-30T12:00:00+03:30`. Existing aware datetime objects and optional null values remain supported. Numeric timestamps, including quoted epochs, require HR review and replacement with explicit timestamps. No registry or applicant data migration runs.

Four additional tests in tests/test_product_integration.py exercise numeric and quoted dates, expiry and revocation. A synthetic PDF receives a valid evaluation before the approval changes. A second DOCX must be blocked without another provider call. Saved scores must disappear from the dashboard, lists, queue, pipeline, detail, Excel and bundle. Existing provider revocation, backoff, duplicate, scope and legacy approval tests remain in place.

## PR reconciliation

Historical reconciliation checkpoint. PR #45 merged into main as ec6eb96110054e283b4bf770f68ce61c38717a67. PR #47 closed as merged in d4922fb6e699b953b40129f02205b09ead52ef1a, but its base was the #45 feature branch, not main. The main tree equals the #45 head; all seven #47 changed paths are retained by #48, which was retargeted to main at ec6eb96110054e283b4bf770f68ce61c38717a67. Its nine-file consolidated diff includes the archive-integrity, portable storage-name, demo/cache fixes and strict checksum CI. The earlier #48 head dca79a493b4bb8ccd3f1d219cac5becbefa6f07a passed the 199-entry source and exact tracked-coverage check; fresh CI is required against the retargeted base before a normal merge commit. This documentation/checksum correction triggers fresh verification without changing application or workflow behavior. PR #49 will record the completed merge evidence. No Railway or production operation was performed.

| PR | Head | Behind / files | Findings |
|---|---|---|---|
| 31 | 741019de2dc49dcda2d9a2db9d8423a4f82e229f | 83 / 4 | Clean, design documentation and shaping evidence only. No head workflow returned. Independent design review. |
| 39 | 0321257e5768479c959d8cce873bb9425139d9ff | 32 / 20 | Conflicting. Runs 52266789598 and 52266780402 passed. Product integration, browser and workflow coverage already present. Main adds restart and Persian ordering checks. |
| 40 | d67c0955a5451580626359b1d7089c6c0d711f47 | 32 / 16 | Conflicting. Run 52270005588 passed. Same application code as #39. Both share test blob 46d48f5f40a25cff4471f1be7067e72b97b921a7. Main retains approval protections. No backport indicated. |
| 43 | aa1b742ecfe07d640ad3ce58d9f3f901e967a8df | 0 / 6 | Clean. Unique multipart and Persian preview work. Runs 52335967023 and 52335954887 passed. Independent review, recheck shared test and checksum files after merge. |
| 45 | 47859bb19e1757dc6d38df7170019f068bb1c5a8 | 0 / 15 | Merged into main at ec6eb96110054e283b4bf770f68ce61c38717a67. |

Reported recovery objects 2af67ef and 8b56f45 were unavailable in the checkout, advertised recovery branches and local bundle heads. No recovery implementation reconstructed. Current synthetic coverage includes archive verification, corruption, writer locks, mutation during snapshot, traversal, reserved paths, restore isolation and plain/encrypted document round trips. Production recoverability remains NOT VERIFIED.

## Execution

Linux x86_64, Python 3.13.5, Node 24.24.0, local Chromium and axe-core 4.10.3. Main workflow 52323798211 succeeded. Local base 451 passed, 5 skipped. Focused new cases 4 passed, 37 deselected. Full candidate 455 passed, 5 skipped in 205.11 s. Includes 41 product integration, 49 launcher, 17 backup, 11 storage, 9 evaluation-access, 14 download pipeline, 21 Gemini, 10 workbench and 3 offline n8n cases, including skips. No live SaaS calls. No changes to application storage, UI, CI permissions or dependencies.

Reproduce with verification and production requirements installed and an isolated browser. Unset live test flags and private input paths for standard tests.

```sh
python -m pip check
python -m compileall -q jobinja scripts tests
node --check jobinja/static/dashboard.js
bash -n start.sh
sh -n deploy/start-flask.sh
python -m pytest -q tests/test_product_integration.py -k 'numeric or quoted_date'
python -m pytest -q -ra
python tests/launcher_http_smoke.py
sha256sum --quiet -c SOURCE_SHA256SUMS.txt
```

Set JOBINJA_TEST_CHROMIUM to the local executable. Run the eleven browser commands from .github/workflows/ci.yml, from browser_download_fixture through browser_product_integration, with RUNNER_TEMP set to an isolated directory and axe-core 4.10.3 installed under visual-tools. Synthetic screenshots stay outside Git. CI uses Node 22. Dependency consistency and syntax passed. No pip-audit executable was available, so advisory coverage is NOT VERIFIED. No dependency upgrade attempted.

## Five genuine external skips

Run only in separately authorized isolated test environments with secrets supplied privately.

- Intake and browser Gemini cases, two skips. Use JOBINJA_TEST_LIVE_PIPELINE=1, GEMINI_API_KEY and JOBINJA_GEMINI_MODEL, plus an exact JOBINJA_TEST_LIVE_APPROVALS registry or explicitly authorized JOBINJA_TEST_SYNTHETIC_APPROVAL=1. Run `python -m pytest -q tests/test_download_pipeline.py -k live-gemini`. Browser case needs Chromium.
- Private original, one skip. Supply an authorized JOBINJA_TEST_PRIVATE_CV path for offline `python -m pytest -q tests/test_download_pipeline.py -k private_original_intake`. Synthetic text and image-only counterparts remain automatic.
- Gemini and OpenAI adapter calls, one skip each. Set only the requested JOBINJA_TEST_LIVE_GEMINI or JOBINJA_TEST_LIVE_OPENAI flag to 1, plus the corresponding provider API key and JOBINJA_GEMINI_MODEL or JOBINJA_OPENAI_MODEL. Run `python -m pytest -q tests/test_gemini.py -k test_live`. These use synthetic input and require authorization for provider use.

Owner review and merge only after exact-head Linux, Windows and Chromium checks. No production, employer or Railway operation is part of this PR. No claim of completion for subsequent priorities.

## Runtime evidence

VERIFIED · Offline launcher smoke passed from a disposable checkout of the tested commit with a local Linux wheelhouse at the checkout root. The initial attempt without that wheelhouse exited 1 after venv creation before readiness. Online dependency installation remains NOT VERIFIED. The offline run covered Unicode paths, unrelated process survival, loopback readiness, scan, XLSX, shutdown and same-port restart. Operations demo smoke passed.

VERIFIED · Local Chromium download fixture 22 tests and employer fixture 11 tests. Product shell, résumé availability, HR acceptance, manual intake and release workflow passed, including synthetic retry, notes and restart. Visual harness captured 109 screenshots at eight viewport widths (320–1440 px), zero measured findings and zero page errors. It checks rendered Persian glyphs, focus, overflow and axe results. Local evidence directory was /tmp/eng-evidence, intentionally untracked. The optional executable n8n integration was not run.

[Candidate CI](https://github.com/farazcodeX/JobInja/actions/runs/52617025023) tests the two executable commits. Use the PR checks for the final branch and merge checkout. A workflow in progress is NOT VERIFIED.

VERIFIED · Native Windows job 162821578936 passed on a348b53. All eleven isolated Chromium scripts exited 0. Operations Center recorded 27 captures and 12 axe states with zero findings or page errors. Product integration confirmed revalidation, failed refresh, Excel and restart.

HR Workbench: 49 captures, 18 axe states, 0 findings, 0 page errors
