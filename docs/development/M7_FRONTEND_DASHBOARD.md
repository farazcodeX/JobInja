# M7 Dashboard

M7 adds a right-to-left Persian dashboard using Flask templates, CSS, and vanilla JavaScript. It reads metrics and applicants from the API, offers search and filters, and shows the applicant's job description, Persian evaluation, evidence, and missing criteria in a detail dialog.

## Implementation and decisions

- `jobinja/templates/dashboard.html` serves the dashboard shell at the root route. It renders no HR records or access tokens on the server.
- `jobinja/static/dashboard.js` passes the token as a bearer header and keeps it in page memory. It tracks scans by run ID, refreshes the dashboard after a scan, and downloads protected files. Applicant-supplied values are rendered as text.
- `jobinja/static/dashboard.css` provides the responsive RTL layout. On narrow screens the role appears under the candidate name, and the full date remains in the details.
- `jobinja/api.py` serves the shell and static assets, retains authentication for data routes, and adds a same-origin content policy. No dependencies were added. README, architecture, and roadmap cover the new interface.

## Verification

- Ran `node --check jobinja/static/dashboard.js`, `python -m pip check`, and `python -m pytest -q`. All 61 tests passed.
- Ran headless Chromium against a local Flask instance with synthetic records at 1440 × 900 and 390 × 844. Verified invalid and valid token handling, live counts, name search, job and status filters, score-sort control, detail dialog, keyboard dismissal, DOCX and XLSX downloads, scan polling and list refresh, logout, and absence of browser token storage. Verified that the mobile layout had no page-level horizontal overflow.

## Limitations and handoff

The dashboard uses the existing M6 token and local bundle scan. Direct live Jobinja collection remains unverified. Browser checks used Chromium and synthetic records. The test server was stopped after verification.

Branch `feat/m7-frontend-dashboard` starts from `3abde14`, the merge of M6 into main. The closure report records the final SHA and remote verification. M8 can use the same scan endpoint for n8n scheduling.
