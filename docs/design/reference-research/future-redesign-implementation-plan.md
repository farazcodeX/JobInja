# Future redesign implementation plan (NOT EXECUTED)

## Preconditions
1. For future implementation, verify the approved automation successor and exact application history. This research-only fallback does not include unavailable first-agent commit ed010ad92ef85fdf0658c61b6e5452605b586498.
2. Finish independent live automation and production safety/backup gate to owner's satisfaction. This visual research does not authorize deployment.
3. Complete protected reference research and exact viewport matrix where allowed; review design evidence and decide authority of new guide vs existing standard.
4. Obtain explicit owner authorization for redesign. Create/review design branch from verified required baseline or reviewed successor; no main merge/push without authorization. Revalidate routes, tokens and file locations.
5. Establish baseline screenshots of actual Flask app with synthetic/authorized data. Do not copy reference assets. Current historical frontend paths: jobinja/templates/dashboard.html, jobinja/static/dashboard.css, jobinja/static/dashboard.js. Preserve Flask/Gunicorn, Playwright, JSON and integrations.

## Stages
For each implement only scoped frontend change; preserve methods, routes, auth, payloads, status/error semantics and storage. Validate actual application and UI, keyboard and five widths before next stage. API paths are historical checkout evidence, not verified recovered baseline.

| Stage | Likely files/areas and preserved contract | References | Functional / responsive / regression acceptance |
|---|---|---|---|
| 1 Shell & nav | dashboard.html/js/css; GET / and existing hash module history | 001,009,015 | Existing feature destinations, skip link, aria-current, Back/Forward, no dead link; keyboard and wrap/nav at 360–1440; browser_product_shell_fixture |
| 2 Tokens/CSS | dashboard.css :root; no endpoint changes | 001,003,012 | Preserve accent and font; shared scale and actual contrast; no duplicate palette; dashboard assets and visual diff |
| 3 Shared components | HTML/CSS/JS; existing events/native dialog | 005,007,011–014 | Buttons/forms/filter chips/badges, all states and targets, escaping/labels; keyboard focus/close, 5 viewports; dashboard/browser fixtures |
| 4 Dashboard | existing overview, /api/dashboard and /api/scan/status | 003,004 | Actual counts/pipeline, missing and stale states; stacked metrics; test_api and scan fixture |
| 5 Applicant list | application query, /api/applications | 005 | Filter/search/sort/page and count contract, preserve essential mobile columns; test_application_query, test_api and browser_hr_acceptance |
| 6 Profile/resume | native detail; /api/applications/<id>, /api/resumes/<id> | 005,008,015 | Authorized original file download and unavailable states; mobile close/scroll; browser_resume_availability, test_download_pipeline |
| 7 AI rubric/evidence | existing evaluation detail; /api/evaluations, /api/rubric | 005–008 | Score with actual scale, criterion proof, approved rubric/privacy and no approval bypass; test_evaluation, test_evaluation_access, test_gemini |
| 8 HR workflow | /api/pipeline, PATCH workflow, rubric decision | 007,014 | Human-owned actions only, persisted workflow not technical stage; error+audit; test_api, browser_hr_acceptance |
| 9 Job postings | /api/jobs and associated applicant linkage | 003,005 | Real status/no fabrication, edit permissions, clear applicant relation; responsive list; posting/API tests |
| 10 Scan history | /api/scans and run detail, status | 004,006–007 | Real checkpoints, partial/error/retry without false progress; run IDs/times; test_collection, test_employer_collection, browser fixture |
| 11 Reports/export | /api/reports, /api/export | 003,005,008 | Verified actual Excel/CV links and authorized download, chart data accessible; report data integrity tests |
| 12 System/settings | /api/system/health, rubric routes, existing private config | 003,012–016 | Distinguish verified/configured/degraded, no secret exposure, approvals intact; test_health, test_credentials, test_publication, test_private_directory |
| 13 Responsive | CSS logical properties/existing breakpoints | 009,011–012; mobile REFERENCE PENDING | 1440×1000,1280×800,768×1024,390×844,360×800, long Persian strings, mixed data, no page overflow |
| 14 Accessibility and visual regression | dashboard assets and existing tests | all curated + actual app baselines | WCAG 2.2 AA checks, keyboard, reduced motion, zoom, safe focus, synthetic data; focused suite per change then relevant integrated regression |

## Release safety
No redesign coding in this milestone. Live integration tests are distinct from fixtures; record actual Flask/browser runs and screenshot paths. Rerun focused changed tests and final integrated checks, not unchanged suites just to recite old counts. Preserve CV/Excel routes, Gemini consent, local private intake, HR share and n8n integration, Railway volume and verified restore gate. No production deploy from design branch. Each stage requires a before/after comparison, feature parity and explicit test evidence; unresolved blockers labeled PENDING.


## Historical Figma-first evidence update — 2026-12-26

Figma-first prerequisite replaces previous reference-library prerequisite. OAuth reconnection → validate plan → create JobInja — ApplyLink Reference & Design System → create ten specified pages → import real images + exact verified tokens/geometry → annotate missing font and private UI → review with owner. No application redesign before approval. [Evidence, current blockers and next gate](FIGMA_FIRST_MEASUREMENT_ADDENDUM.md).


## Historical Figma-connected update — 2026-12-26

[Future direction board](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-178) and [current acceptance ledger](FIGMA_CONNECTED_CONTINUATION.md) provide the implementation gate. Direct mount of first-agent commit remains prerequisite; do not commit on stale historical branch. Starter limits 3 pages, so all ten desired sections are boards. No redesign or publishing.


## Current gate

Documentation-only publication uses the independently verified public main baseline. Actual redesign remains unauthorized. Resolve the [final research blockers](FINAL_RESEARCH_ACCEPTANCE.md), review Figma, and verify the approved application successor before implementing.
