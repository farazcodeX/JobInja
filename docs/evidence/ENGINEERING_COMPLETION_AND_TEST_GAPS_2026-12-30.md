# JobInja engineering verification · 30 December 2026

## Release boundary

Reviewed main at f4d04c2e35b9a28c1d218ab5fcdc9f346170c45a. [Post-merge verification](https://github.com/farazcodeX/JobInja/actions/runs/52630476802) passed on Linux and Windows. PR #46 (f7c45acf657c5a111a3ff4fa6f0a25001184cac4) rejects ambiguous approval dates before provider access. PR #43 (current baseline) rejects conflicting multipart declarations and preserves delayed-refresh and Persian preview coverage. Both remain intact.

## Integration boundary

PR #45 merged into main at ec6eb96110054e283b4bf770f68ce61c38717a67. PR #47 closed as merged at d4922fb6e699b953b40129f02205b09ead52ef1a into the #45 feature branch, after #45 had merged into main; its changes were absent from main. Because #48 already contained every #47 source/test change, #48 was retargeted to main and verified with fresh PR CI. The consolidated normal merge commit 52434eb1f9a8d3bc78a4e4969b3dc0dda69b9ff2 integrated #47 and #48 together without duplicating #45 or merging #47 again. PR #49 now targets that main commit and carries acceptance evidence only. No production operation, employer login, live evaluation, scheduled workflow or outbound mail was performed.

### Overlap and resolution

| Original PRs | Overlapping paths | Resolution and behavioral interaction |
|---|---|---|
| #45 / #47 | jobinja/api.py, SOURCE_SHA256SUMS.txt | Combined the archived_resume_digest and directory_accessible imports. Retained authenticated provenance, metadata-only readiness/health and snapshot validation, model redaction, cache validation, portable names and verified original-byte serving. Shared factory and readiness paths execute together in tests. |
| #45 / #48 | .github/workflows/ci.yml, SOURCE_SHA256SUMS.txt | Kept one set of Node 24 action versions, contents: read, persist-credentials: false on both platforms, checkout provenance verification on both jobs, expanded Windows integrity/health tests, Linux strict checksum and tracked scope check, all Chromium/visual/axe checks and artifact retention. No deployment job or runtime credential. |
| #47 / #48 / #49 and #45 | SOURCE_SHA256SUMS.txt | Regenerated all 199 governed files from the exact merged content (five new governed files from #45). Existing design research exclusions unchanged. |
| #48 / #49 (integration checkpoint) | docs/evidence/ENGINEERING_COMPLETION_AND_TEST_GAPS_2026-12-30.md | The inherited #48 checkpoint records the incorrect #47 merge target and retargeted acceptance gate. #49 retains the substantive findings and reconciles the actual main history rather than claiming that #47 was merged directly. |

Reviewed the complete four original diffs: #45 15 paths, #47 7, #48 2, #49 2. Other unique changes were preserved including .python-version, provenance and runtime verification, read-only operations/private directory/health, Persian diagnostic wording and shell fixture, archive recovery in collection/hr/resume, both original test additions, and the separate deployment evidence report.

## Prioritized findings and exit criteria

| ID | Evidence and impact | Correction and regression gate | State |
|---|---|---|---|
| P0-ARCHIVE | jobinja/resume.py, api.py, hr.py and collection.py treated an existing readable file as the original. Altered PDF and DOCX bytes could reach applicants’ downloads and reports. | Check digest-bound size and SHA-256, recheck served and ZIP bytes, and reject conflicting replacements. tests/test_product_integration.py and tests/test_download_pipeline.py cover damaged downloads, XLSX and ZIP, exact repair with one evaluation and unchanged identity, and duplicate rejection. Legacy filenames without a digest retain path checks and cannot establish historical byte identity. | Included via consolidated #48 |
| P1-STORE | jobinja/api.py allowed case-insensitive collisions with shared JSON stores, device names and alternate streams. Writes could reach the wrong file on Windows. | Reject all five unsafe configurations before writing JSON. See test_factory_rejects_portably_unsafe_snapshot_names_before_writes. | Included via consolidated #48 |
| P1-CACHE | The app factory parsed inherited cache settings before applying overrides. Malformed input broke even isolated demo startup. | Validate effective real-mode settings without echoing values. Test explicit override, invalid input and demo readiness with two synthetic records in tests/test_product_integration.py. | Included via consolidated #48 |
| P2-CI | .github/workflows/ci.yml used Node 20 actions and could accept a stale or incomplete SOURCE_SHA256SUMS.txt. | Node 24 actions, project Node 22 unchanged, contents read only. Compare exact tracked scope then verify hashes. Isolated negative checks rejected changed api.py and an unlisted tracked file. Existing design reference exclusions remain. | Fixed in #48 |
| P2-N8N | Optional self-hosted orchestration has advisory exposure independent of Python. See audit below. | Require owner review of actual runtime graph and patched vendor release before enabling self-hosted execution. Re-audit and repeat loopback cases. No dependency override or downgrade. | External runtime gate |
| P2-DESIGN | PR #31 includes standalone reference rendering diagnostics for missing Latin glyphs and two overflows. | Review the reference output with its intended fonts separately. The production Chromium checks below exercise the actual interface. | Owner design review |
| P2-EVIDENCE | This file previously described pre-merge candidates and old counts. | Reconcile branch history, reproducible tests, advisory scope and owner gates. | Updated here |

## Review references and exact source evidence

The table distinguishes GitHub synthetic PR merge checkouts from actual merge commits. For #48, the fetched actual PR merge commit had ordered parents ec6eb96110054e283b4bf770f68ce61c38717a67 and ab362d956f8e23e567e2903d212fcf10f0ef4b8e and matched the head tree. Hosted checkout provenance passed on both jobs. #45 and #47 rows are historical and do not imply that #47 directly reached main.

| PR | Final tested base | Final tested head | PR merge checkout | Actual merge commit / destination |
|---|---|---|---|---|
| [#45](https://github.com/farazcodeX/JobInja/pull/45) | f4d04c2e35b9a28c1d218ab5fcdc9f346170c45a | 47859bb19e1757dc6d38df7170019f068bb1c5a8 | 5ff5b3cb4f542d76cddce839dbe9b698cb37750f | ec6eb96110054e283b4bf770f68ce61c38717a67 / main |
| [#47](https://github.com/farazcodeX/JobInja/pull/47) | 47859bb19e1757dc6d38df7170019f068bb1c5a8 | e5eb0e0d0d782727f8b8f8b34bcb9f8d5b4874eb | 53336d1ed3dedc426d7a4950bd15dae65a17320b | d4922fb6e699b953b40129f02205b09ead52ef1a / #45 feature branch |
| [#48](https://github.com/farazcodeX/JobInja/pull/48) | ec6eb96110054e283b4bf770f68ce61c38717a67 | ab362d956f8e23e567e2903d212fcf10f0ef4b8e | 5b23e45ec35c8701c00e75cab426dbe71332edfa | 52434eb1f9a8d3bc78a4e4969b3dc0dda69b9ff2 / main |
| [#49](https://github.com/farazcodeX/JobInja/pull/49) | 52434eb1f9a8d3bc78a4e4969b3dc0dda69b9ff2 | Resolve final head from PR | Resolve exact merge checkout from PR checks | Conditional on fresh verification |

- #45 [PR CI](https://github.com/farazcodeX/JobInja/actions/runs/52722149666) passed (Linux 476 passed, 5 skipped; Windows 230 passed), but [post-merge main CI](https://github.com/farazcodeX/JobInja/actions/runs/52753920337) failed on Linux launcher HTTP smoke restart, before browser suites. The supervisor may not yet have logged readiness when the child accepts HTTP; the smoke could interrupt startup too early. A disposable two-second delay immediately before the supervisor readiness message reproduced the failure. The smoke now requires both actual HTTP health and supervisor readiness before proceeding; unchanged shutdown and port assertions pass with the deliberate delay and with the original launcher. No production launcher change or assertion weakening.
- #47 [historical PR CI](https://github.com/farazcodeX/JobInja/actions/runs/52727794342) passed Linux 484/5 and Windows 238/0; the change set was recovered through #48, not through its original merge commit.
- #48 [new-base PR CI](https://github.com/farazcodeX/JobInja/actions/runs/52757008381) and [push CI](https://github.com/farazcodeX/JobInja/actions/runs/52756998347) passed, followed by [post-merge main CI](https://github.com/farazcodeX/JobInja/actions/runs/52758480727) on 52434eb1f9a8d3bc78a4e4969b3dc0dda69b9ff2. All 199 source manifest entries and exact tracked scope verified. Linux 484 passed, five documented external skips; native Windows 238 passed, zero skips. Chromium and all visual/axe gates passed.
- #49 [fresh exact-head checks](https://github.com/farazcodeX/JobInja/pull/49/checks) and final main verification must pass. The final head, merge SHA, and post-merge run cannot be recorded in their own hashed source; the final immutable evidence will be linked in the PR #49 completion comment.

#31 at 741019de2dc49dcda2d9a2db9d8423a4f82e229f remains documentation only. #39 at 0321257e5768479c959d8cce873bb9425139d9ff and #40 at d67c0955a5451580626359b1d7089c6c0d711f47 share superseded product behavior. They are untouched. No recovery history or production readiness inferred.

## Reproduction and limits

Use Python 3.13 in a fresh environment. Install requirements-verification.txt and requirements-production.txt together, run python -m pip check and python scripts/check_demo_environment.py. Set JOBINJA_TEST_CHROMIUM to the isolated executable, leave live flags unset and run python -m pytest -q -ra. On the integrated #48 source tree c13766181d7f990e75a5d4a3e66f2d7202c2a966, Python 3.13.5 returned 484 passed, five external skips, zero failures in 162.90 seconds. Compilation, dashboard JS and shell syntax checks passed. Historical clean online installation and offline wheelhouse evidence is retained from the independent PRs. Current hosted workflow executes the native launcher smoke. The earlier offline wheelhouse run verified a Unicode path, separate working directory, reuse, loopback liveness and readiness, synthetic scan and XLSX, shutdown and same-port restart with an unrelated process preserved. Native Windows CI used --windows-launcher. Physical Explorer and keyboard interaction remain untested.

Run all eleven browser commands and the operations smoke in .github/workflows/ci.yml with a disposable RUNNER_TEMP. The earlier independent #47 run completed all eleven suites. The retargeted #48 PR and post-merge main workflows passed Chromium, visual and axe gates. Final #49 evidence is recorded in its completion comment after the exact checkout and main checks succeed. Release scenarios covered authenticated filters and details at 1440, 768 and 375 pixels, failed scan retention, blocked blank scores and corrected CV restoration. Product integration covered revalidation, HR, exports and restart. The independent runs captured 109 visual views, Operations 27 and Workbench 49. Operations and Workbench checked 12 and 18 axe states respectively. All three reported zero measured findings and zero page errors. Automated Chromium evidence does not establish other browser or assistive technology acceptance.

Historical Python pip-audit 2.10.1 reported zero known findings across 36 scanned packages. In an isolated npm project with exact n8n 2.50.21, npm audit --omit=dev --json reported 142 affected packages across 2,238 dependencies (32 critical, 66 high, 42 moderate, two low). Audit lock SHA-256 f2ba62fe58df1fc73d2d87c8e9d5b1f0e8193d76fa8fa19b91e2f175e0650f27. These counts include transitive effects and do not determine exploitability or tenant versions. The Flask application does not install this graph.

The prior local n8n CLI imported a disposable copy using tests/release_n8n.py, isolated SQLite, synthetic bearer authentication and a loopback Flask stub. With the wait reduced to zero, HTTP 202 completed and 409 tracked completed, partial, verification_required and failed outcomes in two polls each. The running case stopped at 60 polls with poll_timeout. No scheduler or email node was enabled. This verifies workflow behavior only. The full optional npm install later failed while compiling the unrelated native Kafka dependency due to disk exhaustion. The CLI results do not certify a complete n8n distribution.

## Five genuine external skips

Run only in separately authorized isolated test environments with secrets supplied privately.

- Intake and browser Gemini cases, two skips. Use JOBINJA_TEST_LIVE_PIPELINE=1, GEMINI_API_KEY and JOBINJA_GEMINI_MODEL, plus an exact JOBINJA_TEST_LIVE_APPROVALS registry or explicitly authorized JOBINJA_TEST_SYNTHETIC_APPROVAL=1. Run `python -m pytest -q tests/test_download_pipeline.py -k live-gemini`. Browser case needs Chromium.
- Private original, one skip. Supply an authorized JOBINJA_TEST_PRIVATE_CV path for offline `python -m pytest -q tests/test_download_pipeline.py -k private_original_intake`. Synthetic text and image-only counterparts remain automatic.
- Gemini and OpenAI adapter calls, one skip each. Set only the requested JOBINJA_TEST_LIVE_GEMINI or JOBINJA_TEST_LIVE_OPENAI flag to 1, plus the corresponding provider API key and JOBINJA_GEMINI_MODEL or JOBINJA_OPENAI_MODEL. Run `python -m pytest -q tests/test_gemini.py -k test_live`. These use synthetic input and require authorization for provider use.

Merge #49 only after exact-head Linux, Windows and Chromium checks. No production, employer or Railway operation is part of this PR. No claim of completion for subsequent priorities.

## Owner gates

The actual safe main integration sequence is #45 → consolidated #48 (including #47) → #49. Never merge #47 again or a dependent PR into its temporary prerequisite branch. The #48 merge 52434eb1f9a8d3bc78a4e4969b3dc0dda69b9ff2 is already in main and its post-merge workflow succeeded. Merge #49 only after verifying its new main base, normal merge ancestry, documentation-only diff, exact manifest, and fresh Linux, native Windows, Chromium and accessibility checks. Verify final main CI and record exact final main SHA, PR merge SHA and run links in the #49 completion comment. No squash, rebase or force-push. Separately authorize the private offline document, provider tests, employer session and duplicate intake, restricted HR shared-folder access and n8n tenant credential and scheduling checks. Keep deployment and verified independent encrypted recovery under separate owner control. No live acceptance follows from synthetic tests.
