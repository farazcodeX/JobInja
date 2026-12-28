# Sprint V-B — product integration and acceptance

Baseline: remote main `a70549c406ed67195cc11a5e41a085bd58df76bd` (PRs #36 and #37 merged). Independent worktree/branch `feat/jobinja-sprint-5-product-integration-2026-12-27`. No launcher changes, deployment, external provider calls, production data or production operations. Existing application stack, Persian RTL identity, storage schema and review history are preserved.

## Defect inventory and corrections

| Priority | Observed defect / reproduction at base | Required behavior and implemented correction | Regression |
|---|---|---|---|
| P0 | A scan loads approvals before the download loop. Revoke the registry during the first mocked assessment of a two-applicant manifest; the old snapshot could authorize the next request and persist an assessment after revocation. | Revalidate actual employer/posting/rubric fingerprint/version/provider/model and current registry at each application evaluation boundary, before and after the provider request. Block subsequent requests; do not persist a newly unauthorized result. Wire manual, received, browser, manifest API and manifest CLI entry points. | `test_registry_revoked_inside_provider_does_not_save_or_send_second_cv`, wrong model test; thirteen API approval cases |
| P0 | Received browser original saved with valid approval via a manifest could remain visible after explicit browser-AI authorization was removed, because read-time guard checked only contract configuration or manual source. | Check recorded intake provenance, including browser sources, consistently in saved score access and workbench availability. | `test_employer_download_score_hidden_when_browser_authorization_removed`; API/Excel/bundle/queue assertions |
| P0 | Direct Flask factory demo mode could use a real application store without bearer authorization. | Reject non-fixture data at startup and reads and refuse real external integration configuration in demo mode. Preserve existing dedicated demo factory and fixtures. | `test_demo_factory_cannot_expose_private_store`; existing demo isolation tests |
| P1 | Extracted record could be evaluated despite both archive and original source disappearing between collection attempts. | Require available archive immediately before new assessment; check digest-bound archived bytes, fail/flag conflict instead of evaluating missing or substituted original. | `test_missing_original_never_advances_extracted_record`; existing interrupted archival tests |
| P1/P2 | Dashboard/applicant navigation did not reload these surfaces; score from old approval could remain in DOM, including failed refresh. An asynchronous note/workflow completion could reopen a previously selected applicant. | Reload on navigation, clear stale scores/rows while loading, sequence refreshes, guard duplicate note mutations and only reopen the currently active dialog version. | `browser_product_integration.py`; existing browser workflow and conflict harness |

A stored result is not deleted when authorization changes. It is hidden through all protected API/export surfaces. Explicit browser AI authorization remains separate from rubric approval. Existing registry schema permits a deliberately unset expiry; nonempty expiry must be timezone-aware and strictly follow approval. No claim is made that an already in-flight external network request can be recalled, or that a workstation viewing an already-rendered page receives instantaneous cross-session revocation notifications. The guard checks at provider invocation and persistence; frontend revalidates on navigation/refresh.

## Test evidence

Linux, Python 3.12.16; pre-change base: focused `python -m pytest -q -ra tests/test_evaluation_access.py tests/test_rubric_approval.py tests/test_manual_intake.py tests/test_reporting.py tests/test_workbench.py tests/test_operations.py tests/test_storage.py`: **86 passed, 0 failed/skipped**. After corrections: focused existing suites (API, collection, workbench, demo, manual intake, approval, workflow, employer collection): **142 passed**; new `tests/test_product_integration.py`: **19 passed**. Full local `python -m pytest -q -ra`: **384 passed, 6 skipped, 0 failed, 0 deselected**. Skips: opt-in live Gemini/OpenAI (4), unavailable private original (1), local Chromium not available (1). No existing tests were removed. Node syntax, Python compile and Git whitespace checks passed. Exact feature SHA and exact-head CI results belong in the PR metadata (not self-referential commit contents).

| E2E requirement | Evidence/run scope |
|---|---|
| 01 health/operations | Existing operations and API automated suite: readiness, configuration/connectivity separation, support sanitization, isolated demo smoke and faults. |
| 02 applicant lifecycle | Real multipart synthetic PDF/DOCX, invalid empty/corrupt/unsupported document, missing metadata, duplicate, interrupted archive, extracted preview; actual Flask/JSON. Existing extraction tests cover Persian/mixed text, length and archive limits. |
| 03 approval | Thirteen invalid registry/binding cases at API boundary, no additional provider calls, actual-provider mismatch and mid-scan revocation. |
| 04 HR review | Note CRUD/conflict/concurrency via existing suite; new restart and stale revision scenario; queue scope/activity metrics; existing Playwright harness scheduled for CI. |
| 05 reporting | Actual openpyxl workbook inspection, all access paths (detail/list/dashboard/pipeline/evaluations/workbench/Excel/ZIP bundle), literal formula-like names, scoped rows and aggregate values; unauthenticated exports blocked. |
| 06 restart | New test recreates Flask app, validates notes, stage, chronological revisions, original download and scoped report. |
| 07 isolation | New direct-factory non-fixture guard, existing demo/real separation, corrupt JSON and failed atomic write tests. |

## Browser and native platform evidence

The local Chromium wrapper `/usr/bin/chromium` exists but its binary target `/usr/lib/chromium/chromium` was missing; attempted workbench launch failed before any current-head screenshot or axe result. Do not reuse earlier Sprint III/IV captures as Sprint V-B evidence. CI installs Chromium and runs all existing browser acceptance harnesses plus the new revocation/navigation regression. Expanded visual viewports now include the six requested sizes (1440×900, 1280×800, 1024×768, 768×1024, 390×844, 360×800) while retaining 375 and 320 CSS-pixel reflow coverage. CI uploads synthetic screenshots, measurements, actual CDP font usage and axe results under `synthetic-release-viewports`. Windows native CI also runs the new integration suite; no native Windows execution was claimed locally. Automated axe is not full WCAG certification. External Jobinja login/CAPTCHA, actual AI connectivity, and native PDF/DOCX rendering beyond original download and extracted text are not claimed.

## Reproduction

```sh
python -m pytest -q -ra tests/test_product_integration.py
python -m pytest -q -ra
python tests/browser_product_integration.py --chromium <authorized-local-chromium>
python tests/browser_visual_acceptance.py --chromium <authorized-local-chromium> --screenshots <private-directory> --axe <axe.min.js>
python tests/browser_workbench_acceptance.py --chromium <authorized-local-chromium> --screenshots <private-directory> --axe <axe.min.js>
```

No real CVs, private exports, credentials, browser profiles, external branding/assets or screenshot binaries are committed. The source-checksum manifest includes the new and changed source/evidence files only.
