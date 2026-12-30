# JobInja engineering verification · 30 December 2026

## Release boundary

Reviewed main at f4d04c2e35b9a28c1d218ab5fcdc9f346170c45a. [Post-merge verification](https://github.com/farazcodeX/JobInja/actions/runs/52630476802) passed on Linux and Windows. PR #46 (f7c45acf657c5a111a3ff4fa6f0a25001184cac4) rejects ambiguous approval dates before provider access. PR #43 (current baseline) rejects conflicting multipart declarations and preserves delayed-refresh and Persian preview coverage. Both remain intact.

## Integration boundary

All four PRs are open and Ready for Review. The source branch order is #45 → #47 → #48 → #49. Normal two-parent merge commits synchronize prerequisite feature branches into their dependent heads. No PR was merged and main remains unchanged. PR #45 retains its original head. The evidence branch includes the complete application, deployment and CI changes. No production operation, employer login, live evaluation, scheduled workflow or outbound mail was performed.

### Overlap and resolution

| Original PRs | Overlapping paths | Resolution and behavioral interaction |
|---|---|---|
| #45 / #47 | jobinja/api.py, SOURCE_SHA256SUMS.txt | Combined the archived_resume_digest and directory_accessible imports. Retained authenticated provenance, metadata-only readiness/health and snapshot validation, model redaction, cache validation, portable names and verified original-byte serving. Shared factory and readiness paths execute together in tests. |
| #45 / #48 | .github/workflows/ci.yml, SOURCE_SHA256SUMS.txt | Kept one set of Node 24 action versions, contents: read, persist-credentials: false on both platforms, checkout provenance verification on both jobs, expanded Windows integrity/health tests, Linux strict checksum and tracked scope check, all Chromium/visual/axe checks and artifact retention. No deployment job or runtime credential. |
| #47 / #48 / #49 and #45 | SOURCE_SHA256SUMS.txt | Regenerated all 199 governed files from the exact merged content (five new governed files from #45). Existing design research exclusions unchanged. |
| #48 / #49 (integration checkpoint) | docs/evidence/ENGINEERING_COMPLETION_AND_TEST_GAPS_2026-12-30.md | The inherited report on #48 records its integration and corrects #45 status. #49 combines that checkpoint with the existing evidence and supersedes old independent-run claims. |

Reviewed the complete four original diffs: #45 15 paths, #47 7, #48 2, #49 2. Other unique changes were preserved including .python-version, provenance and runtime verification, read-only operations/private directory/health, Persian diagnostic wording and shell fixture, archive recovery in collection/hr/resume, both original test additions, and the separate deployment evidence report.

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

## Review references and exact source evidence

The tables distinguish branch heads (push checkouts) from GitHub synthetic PR merge checkouts. Merge parents were independently fetched and verified against the recorded base and head. In each integrated PR the base is an ancestor and PR checkout tree equals head tree. Hosted checkout provenance verifies actual Git commit and ordered parents using the event; no runtime deployment was inferred.

| Open PR | Recorded base SHA | Published head SHA | Synthetic PR merge SHA | PR / push runs |
|---|---|---|---|---|
| [#45](https://github.com/farazcodeX/JobInja/pull/45) | f4d04c2e35b9a28c1d218ab5fcdc9f346170c45a | 47859bb19e1757dc6d38df7170019f068bb1c5a8 | 5ff5b3cb4f542d76cddce839dbe9b698cb37750f | [PR](https://github.com/farazcodeX/JobInja/actions/runs/52722149666), [push](https://github.com/farazcodeX/JobInja/actions/runs/52722141651) |
| [#47](https://github.com/farazcodeX/JobInja/pull/47) | 47859bb19e1757dc6d38df7170019f068bb1c5a8 | e5eb0e0d0d782727f8b8f8b34bcb9f8d5b4874eb | 53336d1ed3dedc426d7a4950bd15dae65a17320b | [PR](https://github.com/farazcodeX/JobInja/actions/runs/52727794342), [push](https://github.com/farazcodeX/JobInja/actions/runs/52727785051) |
| [#48](https://github.com/farazcodeX/JobInja/pull/48) | e5eb0e0d0d782727f8b8f8b34bcb9f8d5b4874eb | dca79a493b4bb8ccd3f1d219cac5becbefa6f07a | 9694a33a15cd415fc7d12c164619a889c724acff | [PR](https://github.com/farazcodeX/JobInja/actions/runs/52728504525), [push](https://github.com/farazcodeX/JobInja/actions/runs/52728495110) |
| [#49](https://github.com/farazcodeX/JobInja/pull/49) | dca79a493b4bb8ccd3f1d219cac5becbefa6f07a | This document's published merge commit | Final PR merge ref | [Final checks](https://github.com/farazcodeX/JobInja/pull/49/checks) |

#45 is Ready for Review, with complete PR and push verification successful (Linux 476 passed, 5 skipped; native Windows 230 passed). #47's merged PR checkout returned Linux 484 passed, 5 skipped and Windows 238 passed. #48's integration merge d537fb9a9a5ea4d8a894080a863596c131075549 has the same executable source as its final evidence/checksum successor above. The updated #48 and #49 runs must finish on their exact heads. Final hosted results, including the #49 head and merge SHA (which cannot be embedded in their own source), are recorded in the final review comment on #49 after completion. Old independent PR runs are historical only.

#31 at 741019de2dc49dcda2d9a2db9d8423a4f82e229f remains documentation only. #39 at 0321257e5768479c959d8cce873bb9425139d9ff and #40 at d67c0955a5451580626359b1d7089c6c0d711f47 share superseded product behavior. They are untouched. No recovery history or production readiness inferred.

## Reproduction and limits

Use Python 3.13 in a fresh environment. Install requirements-verification.txt and requirements-production.txt together, run python -m pip check and python scripts/check_demo_environment.py. Set JOBINJA_TEST_CHROMIUM to the isolated executable, leave live flags unset and run python -m pytest -q -ra. On the integrated #48 source tree c13766181d7f990e75a5d4a3e66f2d7202c2a966, Python 3.13.5 returned 484 passed, five external skips, zero failures in 162.90 seconds. Compilation, dashboard JS and shell syntax checks passed. Historical clean online installation and offline wheelhouse evidence is retained from the independent PRs. Current hosted workflow executes the native launcher smoke. The earlier offline wheelhouse run verified a Unicode path, separate working directory, reuse, loopback liveness and readiness, synthetic scan and XLSX, shutdown and same-port restart with an unrelated process preserved. Native Windows CI used --windows-launcher. Physical Explorer and keyboard interaction remain untested.

Run all eleven browser commands and the operations smoke in .github/workflows/ci.yml with a disposable RUNNER_TEMP. The earlier independent #47 run completed all eleven suites. Integrated Chromium, visual and axe evidence must be verified on the exact final checkout using the linked CI and final review comment. Release scenarios covered authenticated filters and details at 1440, 768 and 375 pixels, failed scan retention, blocked blank scores and corrected CV restoration. Product integration covered revalidation, HR, exports and restart. The independent runs captured 109 visual views, Operations 27 and Workbench 49. Operations and Workbench checked 12 and 18 axe states respectively. All three reported zero measured findings and zero page errors. Automated Chromium evidence does not establish other browser or assistive technology acceptance.

Historical Python pip-audit 2.10.1 reported zero known findings across 36 scanned packages. In an isolated npm project with exact n8n 2.50.21, npm audit --omit=dev --json reported 142 affected packages across 2,238 dependencies (32 critical, 66 high, 42 moderate, two low). Audit lock SHA-256 f2ba62fe58df1fc73d2d87c8e9d5b1f0e8193d76fa8fa19b91e2f175e0650f27. These counts include transitive effects and do not determine exploitability or tenant versions. The Flask application does not install this graph.

The prior local n8n CLI imported a disposable copy using tests/release_n8n.py, isolated SQLite, synthetic bearer authentication and a loopback Flask stub. With the wait reduced to zero, HTTP 202 completed and 409 tracked completed, partial, verification_required and failed outcomes in two polls each. The running case stopped at 60 polls with poll_timeout. No scheduler or email node was enabled. This verifies workflow behavior only. The full optional npm install later failed while compiling the unrelated native Kafka dependency due to disk exhaustion. The CLI results do not certify a complete n8n distribution.

## Five genuine external skips

Run only in separately authorized isolated test environments with secrets supplied privately.

- Intake and browser Gemini cases, two skips. Use JOBINJA_TEST_LIVE_PIPELINE=1, GEMINI_API_KEY and JOBINJA_GEMINI_MODEL, plus an exact JOBINJA_TEST_LIVE_APPROVALS registry or explicitly authorized JOBINJA_TEST_SYNTHETIC_APPROVAL=1. Run `python -m pytest -q tests/test_download_pipeline.py -k live-gemini`. Browser case needs Chromium.
- Private original, one skip. Supply an authorized JOBINJA_TEST_PRIVATE_CV path for offline `python -m pytest -q tests/test_download_pipeline.py -k private_original_intake`. Synthetic text and image-only counterparts remain automatic.
- Gemini and OpenAI adapter calls, one skip each. Set only the requested JOBINJA_TEST_LIVE_GEMINI or JOBINJA_TEST_LIVE_OPENAI flag to 1, plus the corresponding provider API key and JOBINJA_GEMINI_MODEL or JOBINJA_OPENAI_MODEL. Run `python -m pytest -q tests/test_gemini.py -k test_live`. These use synthetic input and require authorization for provider use.

Owner review and merge only after exact-head Linux, Windows and Chromium checks. No production, employer or Railway operation is part of this PR. No claim of completion for subsequent priorities.

## Owner gates

Review #45 first and use a normal merge commit into main. Retarget #47 to main after #45 is merged (or confirm GitHub auto-retargeted it), check exact new base/head merge CI, then merge #47 into main. Repeat for #48 and #49 in that order. Never merge a dependent PR into its temporary prerequisite branch. Do not squash/rebase this stack because ancestry is the integration contract. If main changes concurrently, recompute the full manifest and verify the new resulting tree before each owner merge. Require successful final main Linux and Windows jobs. Separately authorize the private offline document, provider tests, employer session and duplicate intake, restricted HR shared-folder access and n8n tenant credential and scheduling checks. Keep deployment and verified independent encrypted recovery under separate owner control. No live acceptance follows from synthetic tests.
