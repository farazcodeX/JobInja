## Summary

Complete the JobInja optimization work while preserving the existing Flask, Python, Playwright, Excel and n8n architecture.

## Included changes

- Private backup/restore tooling and SHA-256 archive verification with isolated restore behavior.
- Gemini assessment caching keyed by employer scope, provider, model, prompt/instructions and input/rubric content; usage metadata is recorded where the provider supplies it.
- Exact HR approval registry matching posting ID, rubric version/fingerprint, provider and model, with expiry/revocation enforcement and stale legacy-score blocking when the rubric fingerprint is absent.
- Additional approval validity checks for future, expired and revoked approvals.
- Browser AI remains opt-in through `JOBINJA_BROWSER_AI_AUTHORIZED=0` by default.
- Dashboard pagination and responsive frontend improvements, with a reproducible synthetic Chromium benchmark.
- Storage integrity, scan recovery, browser identity and n8n contract safeguards.

## Verification status

**Locally implemented and tested:**
- Dependency-independent pytest subset: 105 passed, 1 skipped, 1 deselected.
- Rubric approval tests: 7 passed.
- Python source compilation passed.
- Synthetic dashboard fixture benchmark passed at desktop, tablet and mobile viewports.

**Implemented but not fully tested:**
- Flask API/reporting and OpenAI evaluation tests: blocked at collection because Flask 3.1.3 and OpenAI 3.65.0 are unavailable in the current offline environment.
- Browser fixture scripts: blocked because Flask/Werkzeug are unavailable. Installed Playwright 1.57.0 differs from the pinned 1.65.3.
- Full pytest collection: 107 collected, 3 collection errors; full regression is not green.

**Production-verified:**
- None in this PR. No production services, scans, applicant CVs, Gemini requests, or n8n workflows were touched.

**Remaining blockers:**
- Install exact pinned dependencies from a verified wheelhouse and run the full pytest/browser suites.
- Reconcile the imported source snapshot against the actual remote repository history before publishing this local branch; the ZIP contained no original Git history.
- Production Jobinja verification, live browser download, live Gemini processing, production n8n authentication and Railway deployment remain separate acceptance tasks.

## Safety

- No secrets, CVs, browser profiles, or production data are included.
- No production deploy, scan, n8n schedule activation, or merge was performed.
