# JobInja Product Extension — Release Candidate

**Date:** 20 December 2026  
**Branch:** `feat/jobinja-full-product-completion`  
**Starting HEAD:** `9f52a5404deb9876f909ad75446d9bb3a44a8b58`  
**Release state:** Source and fixture-verified candidate; not production-accepted.

## Product changes in this candidate

- Added a Recruitment Postings module that groups authorized imported applications by posting identity, shows applicant counts and latest application dates, and explicitly reports when active/closed status or last synchronization time is not provided by the source.
- Added a Recruitment Pipeline module with independent HR-owned stages: `new`, `reviewing`, `shortlisted`, `rejected`, `hired`, `on_hold`, and `needs_hr_review`.
- Added `GET /api/jobs`, `GET /api/pipeline`, `PATCH /api/applications/<id>/workflow`, and the `review_stage` applicant filter.
- Added a separate, validated `workflow.json` sidecar with atomic writes, path-redirection checks, canonical application IDs, cross-process locking, and internal notes limited to 500 characters.
- Added the HR-stage summary to the dashboard and workflow editing to applicant details.
- Integrated the sidecar with Demo Mode isolation and verified backup/restore; backups lock the workflow writer during a consistent snapshot.
- Improved dependency recovery so metadata-only wheel inspection is never marked as a complete dependency closure. Both offline installers now perform native offline dependency resolution before installation.

## Verification

- Dependency-independent regression subset: **210 passed, 1 skipped, 1 Flask-backed test deselected**.
- Targeted workflow, backup, storage, Demo Mode isolation, and wheelhouse recovery tests: **38 passed**.
- Synthetic Playwright product-shell checks passed at 1440×900, 1280×800, 768×1024, and 375×812.
- Five-repeat 5,000-row frontend benchmark: median dashboard-ready 392.17 ms (1440×900), 344.45 ms (768×1024), 322.15 ms (390×844); no horizontal overflow.
- JavaScript syntax, Python in-memory compilation of 63 source/test files, POSIX launcher syntax, and `git diff --check` passed.

The browser fixture uses stubbed synthetic API responses. The benchmark is a frontend fixture measurement, not a Flask or production benchmark.

## Remaining acceptance blockers

- The current execution environment has Python 3.13.5, but Flask 3.1.3 and Werkzeug 3.1.9 are missing and Pydantic 2.14.4 is not installed (2.13.5 is present).
- PyPI host DNS resolution fails and direct HTTPS package retrieval is unavailable. No Linux or Windows wheelhouse was downloaded.
- `tests/test_api.py` cannot be collected because importing `jobinja.api` raises `ModuleNotFoundError: flask`. All 33 API test functions (including the new posting/pipeline tests) are written but not collected or claimed as passed.
- No live Flask HTTP acceptance, real backend browser journey, current application screenshot, native Windows execution, or third-party integration acceptance was performed.
- The current screenshot catalog contains 13 requested views and 0 current live captures.

## Run and dependency recovery

Use `README.md` for local Demo Mode setup. For offline dependency recovery, follow `docs/development/WHEELHOUSE_RECOVERY.md` and `docs/development/DEPENDENCY_RECOVERY_REPORT.md`. The connected Windows bootstrap creates separate Linux and Windows wheelhouse archives; each target installer verifies hashes and runs its own native offline dependency resolver before installation.

## Safety boundaries

This work used only synthetic data. No real employer session, candidate CV, Gemini call, production scan, production n8n schedule, Railway production mutation, or deployment was performed. No commit was created and no remote was configured. Existing uncommitted changes are intentionally preserved in this release-candidate workspace.
