# JobInja Product Documentation

> Historical build evidence. For the latest verified local runtime and limitations, see [current acceptance](../LOCAL_ACCEPTANCE.md).

JobInja is a Persian-first, RTL HR workspace for authorized application intake, private CV archiving, evidence-based evaluation review, scan monitoring, and Excel reporting.

## Product modules

1. Executive Dashboard
2. Applicant Management
3. Recruitment Postings
4. Recruitment Pipeline
5. Scan Management
6. Evaluation and HR Rubric
7. Reports
8. System Status

Demo Mode creates two synthetic applications, one PDF CV, one DOCX CV, synthetic evaluation results, and an Excel workbook. Its data root is separate from real-mode storage. Demo Mode does not call Jobinja, Gemini, OpenAI, n8n, or any external service.

## Documentation

- [Product walkthrough](PRODUCT_WALKTHROUGH.md)
- [Screenshot catalog](SCREENSHOT_CATALOG.md)
- [Runtime acceptance report](RUNTIME_ACCEPTANCE_REPORT.md)
- [Dependency recovery report](../development/DEPENDENCY_RECOVERY_REPORT.md)
- [Adopted UI/UX standard](../design/JOBINJA_UI_UX_STANDARD.md)
- [Resume Agent requirements traceability](../requirements/RESUME_AGENT_TRACEABILITY.md)
- [Screenshot directory](screenshots/README.md)

## Current acceptance status

- Synthetic data generation and workbook export: **verified locally without Flask**.
- Synthetic records remain idempotent on repeated Demo Mode execution: **verified**.
- Recruitment-stage sidecar persistence and validation: **verified with unit tests**.
- Recruitment-posting and pipeline UI interactions: **verified in synthetic browser fixture at four viewport sizes**.
- Dependency-independent regression subset after the product extension: **210 passed, 1 skipped, 1 Flask-backed test deselected**.
- Actual Flask HTTP server and API integration: **blocked by missing Flask 3.1.3, Werkzeug 3.1.9, and Pydantic 2.14.4 mismatch**.
- Live browser end-to-end workflow: **not verified**.
- Current live screenshots: **0 of 13 requested views**.
- Native Windows launcher: **static inspection only**.

The synthetic browser fixture includes applicant and scan-detail dialogs, recruitment-posting navigation, pipeline grouping, and HR-stage update interactions at four viewport sizes. It uses stubbed API responses. It is not live Flask acceptance. See [the product-extension evidence](../evidence/product-extension-acceptance-2026-12-20/README.md) and the runtime report for exact dependency versions, test results, and blockers.

## Design and performance principles

The supplied NOCTA guide is applied only as a general engineering standard: reuse existing JobInja tokens and components, preserve Persian RTL identity, keep changes scoped, support responsive layouts and accessibility, and measure performance before optimizing. The Resume Agent specification is mapped to the current pipeline in the requirements traceability document. NOCTA music-player, audio, React, Django, PostgreSQL, and Nginx-specific architecture is not transplanted into JobInja.
