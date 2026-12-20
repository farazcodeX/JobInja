# JobInja product-extension acceptance — 20 December 2026

This evidence records the recruitment-posting and HR recruitment-pipeline extension added to the existing JobInja workspace.

- `acceptance-summary.json` records the repository baseline, product changes, test results, runtime limitations, dependency recovery state, and production-safety boundaries.
- The 210 passing tests exclude `tests/test_api.py` because Flask is unavailable and deselect one additional Flask-backed test in `tests/test_employer_collection.py`.
- The four-viewport Playwright run uses the actual HTML/CSS/JavaScript with stubbed synthetic API responses. It is not live Flask acceptance and does not count as a live screenshot.
- The The targeted workflow, backup, storage, Demo Mode isolation, and wheelhouse recovery test group passes 38 tests. The workflow sidecar is included in verified data backups, and backup snapshot locking now includes the workflow writer lock.
- The full Flask route suite, live HTTP server, native Windows execution, live screenshots, and real third-party integrations remain unverified.

No production service, real applicant record, browser session, Gemini call, or scheduled workflow was used or modified.
- `dashboard-benchmark.json` records the five-repeat, 5,000-synthetic-row frontend benchmark at desktop, tablet, and mobile viewports.
