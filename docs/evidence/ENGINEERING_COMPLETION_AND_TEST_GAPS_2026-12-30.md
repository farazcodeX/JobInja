# JobInja engineering verification · 30 December 2026

## Release boundary

Reviewed main at f4d04c2e35b9a28c1d218ab5fcdc9f346170c45a. [Post-merge verification](https://github.com/farazcodeX/JobInja/actions/runs/52630476802) passed on Linux and Windows. PR #46 (f7c45acf657c5a111a3ff4fa6f0a25001184cac4) rejects ambiguous approval dates before provider access. PR #43 (current baseline) rejects conflicting multipart declarations and preserves delayed-refresh and Persian preview coverage. Both remain intact.

Changes below require owner review. The two candidates independently target this baseline. Their combined Git tree 962556e5bf18fbfd2409c33caeea8bc06846bf6c was computed without changing either branch. All 194 governed entries verified in that tree. No production operation, employer login, live evaluation, scheduled workflow or outbound mail was performed.

## Prioritized findings and exit criteria

| ID | Evidence and impact | Correction and regression gate | State |
|---|---|---|---|
| P0-ARCHIVE | jobinja/resume.py, api.py, hr.py and collection.py treated an existing readable file as the original. Altered PDF and DOCX bytes could reach applicants’ downloads and reports. | Check digest-bound size and SHA-256, recheck served and ZIP bytes, and reject conflicting replacements. tests/test_product_integration.py and tests/test_download_pipeline.py cover damaged downloads, XLSX and ZIP, exact repair with one evaluation and unchanged identity, and duplicate rejection. Legacy filenames without a digest retain path checks and cannot establish historical byte identity. | Fixed in #47 |
| P1-STORE | jobinja/api.py allowed case-insensitive collisions with shared JSON stores, device names and alternate streams. Writes could reach the wrong file on Windows. | Reject all five unsafe configurations before writing JSON. See test_factory_rejects_portably_unsafe_snapshot_names_before_writes. | Fixed in #47 |
| P1-CACHE | The app factory parsed inherited cache settings before applying overrides. Malformed input broke even isolated demo startup. | Validate effective real-mode settings without echoing values. Test explicit override, invalid input and demo readiness with two synthetic records in tests/test_product_integration.py. | Fixed in #47 |
| P2-CI | .github/workflows/ci.yml used Node 20 actions and could accept a stale or incomplete SOURCE_SHA256SUMS.txt. | Node 24 actions, project Node 22 unchanged, contents read only. Compare exact tracked scope then verify hashes. Isolated negative checks rejected changed api.py and an unlisted tracked file. Existing design reference exclusions remain. | Fixed in #48 |
| P2-N8N | Optional self-hosted orchestration has advisory exposure independent of Python. See audit below. | Require owner review of actual runtime graph and patched vendor release before enabling self-hosted execution. Re-audit and repeat loopback cases. No dependency override or downgrade. | External runtime gate |
| P2-DESIGN | PR #31 includes standalone reference rendering diagnostics for missing Latin glyphs and two overflows. | Review the reference output with its intended fonts separately. The production Chromium checks below exercise the actual interface. | Owner design review |
| P2-EVIDENCE | This file previously described pre-merge candidates and old counts. | Reconcile branch history, reproducible tests, advisory scope and owner gates. | Updated here |

## Review references

- [#47 application](https://github.com/farazcodeX/JobInja/pull/47) · 26dc4773ef8df80f1dddb6f69478a0619389730f · [PR checks](https://github.com/farazcodeX/JobInja/actions/runs/52722199889) · [push](https://github.com/farazcodeX/JobInja/actions/runs/52722124314). Tree 86d7cd56dce9e29797b99379a7c6b10f7d7bb5ed matches local execution. CI Linux 470 passed and five skipped. Windows 216 passed plus native batch smoke.
- [#48 CI](https://github.com/farazcodeX/JobInja/pull/48) · 60b3672460abe535eccdc43690cd4350b6dc11f0 · [PR checks](https://github.com/farazcodeX/JobInja/actions/runs/52722525645) · [push](https://github.com/farazcodeX/JobInja/actions/runs/52722495501). Tree a7a5adc0cd663a353b1869a9e8dae5f7c32c49c7 matches local workflow. Linux 462 passed and five skipped. Windows 208 passed plus batch smoke. This branch excludes #47 by design.
- #31 at 741019de2dc49dcda2d9a2db9d8423a4f82e229f is documentation only. #39 at 0321257e5768479c959d8cce873bb9425139d9ff and #40 at d67c0955a5451580626359b1d7089c6c0d711f47 share application changes. Their differing browser, CI and evidence files predate current coverage. Main contains their product behavior plus later validation. No backport indicated. Leave disposition to owner.
- #45 moved to 47859bb19e1757dc6d38df7170019f068bb1c5a8 during review. It remains a separate deployment draft, untouched. No recovery history or production readiness inferred.

Both PR and push workflows above completed successfully. Hosted launchers ran from fresh checkouts without a wheelhouse.

## Reproduction and limits

Use Python 3.13 in a fresh environment. Install requirements-verification.txt and requirements-production.txt together, run python -m pip check and python scripts/check_demo_environment.py. Set JOBINJA_TEST_CHROMIUM to the isolated executable, leave live flags unset and run python -m pytest -q -ra. On #47 Linux, Python 3.13.5 returned 470 passed, five external skips, zero failures in 153.11 seconds. Compilation, dashboard JS and shell syntax checks passed. Online installation used pip targeting a clean environment because system ensurepip was unavailable. The offline wheelhouse run of python tests/launcher_http_smoke.py verified a Unicode path, separate working directory, reuse, loopback liveness and readiness, synthetic scan and XLSX, shutdown and same-port restart with an unrelated process preserved. Native Windows CI used --windows-launcher. Physical Explorer and keyboard interaction remain untested.

Run all eleven browser commands and the operations smoke in .github/workflows/ci.yml with a disposable RUNNER_TEMP. All completed locally on #47. Release scenarios covered authenticated filters and details at 1440, 768 and 375 pixels, failed scan retention, blocked blank scores and corrected CV restoration. Product integration covered revalidation, HR, exports and restart. Visual checks captured 109 views, Operations 27 and Workbench 49. Operations and Workbench checked 12 and 18 axe states respectively. All three reported zero measured findings and zero page errors. Automated Chromium evidence does not establish other browser or assistive technology acceptance.

Python pip-audit 2.10.1 reported zero known findings across 36 scanned packages. In an isolated npm project with exact n8n 2.50.21, npm audit --omit=dev --json reported 142 affected packages across 2,238 dependencies (32 critical, 66 high, 42 moderate, two low). Audit lock SHA-256 f2ba62fe58df1fc73d2d87c8e9d5b1f0e8193d76fa8fa19b91e2f175e0650f27. These counts include transitive effects and do not determine exploitability or tenant versions. The Flask application does not install this graph.

The local n8n CLI imported a disposable copy using tests/release_n8n.py, isolated SQLite, synthetic bearer authentication and a loopback Flask stub. With the wait reduced to zero, HTTP 202 completed and 409 tracked completed, partial, verification_required and failed outcomes in two polls each. The running case stopped at 60 polls with poll_timeout. No scheduler or email node was enabled. This verifies workflow behavior only. The full optional npm install later failed while compiling the unrelated native Kafka dependency due to disk exhaustion. The CLI results do not certify a complete n8n distribution.

## Five genuine external skips

Run only in separately authorized isolated test environments with secrets supplied privately.

- Intake and browser Gemini cases, two skips. Use JOBINJA_TEST_LIVE_PIPELINE=1, GEMINI_API_KEY and JOBINJA_GEMINI_MODEL, plus an exact JOBINJA_TEST_LIVE_APPROVALS registry or explicitly authorized JOBINJA_TEST_SYNTHETIC_APPROVAL=1. Run `python -m pytest -q tests/test_download_pipeline.py -k live-gemini`. Browser case needs Chromium.
- Private original, one skip. Supply an authorized JOBINJA_TEST_PRIVATE_CV path for offline `python -m pytest -q tests/test_download_pipeline.py -k private_original_intake`. Synthetic text and image-only counterparts remain automatic.
- Gemini and OpenAI adapter calls, one skip each. Set only the requested JOBINJA_TEST_LIVE_GEMINI or JOBINJA_TEST_LIVE_OPENAI flag to 1, plus the corresponding provider API key and JOBINJA_GEMINI_MODEL or JOBINJA_OPENAI_MODEL. Run `python -m pytest -q tests/test_gemini.py -k test_live`. These use synthetic input and require authorization for provider use.

Owner review and merge only after exact-head Linux, Windows and Chromium checks. No production, employer or Railway operation is part of this PR. No claim of completion for subsequent priorities.

## Owner gates

Review the independent PRs, recompute governed hashes if concurrent edits overlap and require successful post-merge Linux and Windows jobs on the resulting main. Separately authorize the private offline document, provider tests, employer session and duplicate intake, restricted HR shared-folder access and n8n tenant credential and scheduling checks. Keep deployment and verified independent encrypted recovery under separate owner control. No live acceptance follows from synthetic tests.
