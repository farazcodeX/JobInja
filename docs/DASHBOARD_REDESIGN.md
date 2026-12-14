# Persian hiring dashboard redesign

The redesign covers the access gate, the hiring overview, scan status, filters, application results, and application details. The previous stylesheet defined competing palettes, and the narrow table hid information reviewers needed. The revised hierarchy groups totals in one overview, gives the scan a distinct primary action, and keeps the job title, score, status, date, and details action in the mobile list.

[Editable Figma frames for desktop and iPhone](https://www.figma.com/design/XUt5zo9akdWBWW9tqFU2tV)

## Design system

| Element | Implementation |
| --- | --- |
| Typography | Self-hosted variable Vazirmatn for Persian, followed by system, Noto Sans Arabic, Tahoma, and generic sans-serif fallbacks. Page headings scale from 1.7 to 2.25 rem, section headings use 1.2 rem, and small text uses 0.85 rem. |
| Palette | Paper #f4f4f8, white surfaces, ink #222138, navy overview #25223f, and indigo primary action #5146b7. Status labels pair text with green, amber, red, or neutral styling. |
| Spacing and shape | 16–36 px page gutters, 16 px panel radius, 10 px form-control radius, and 44 px minimum control height. |
| Responsive layout | Filters switch to two columns at 850 px. At 600 px the table becomes a compact list and details open as a bottom-aligned sheet. |
| Interaction | Visible keyboard focus, reduced-motion support, a disabled sign-in state during submission, and wrapping for long applicant names. |

## Implementation and verification

The tested implementation modifies jobinja/templates/dashboard.html and jobinja/static/dashboard.css and adds the Vazirmatn WOFF2 font and its OFL license. Flask routes, dashboard JavaScript, and scan behavior are inherited from the acceptance branch.

The full Python suite reported **154 passed and 1 skipped**. Chromium passed dashboard checks with synthetic applications at **1440 × 900**, **1024 × 768**, **768 × 1024**, **390 × 844**, and **360 × 800**. The checks covered sign-in, filters, sorting, details, authorized downloads, scan feedback, and logout. Failure and partial-run fixtures preserved saved applications, and blocked evaluation displayed a blank score. Visual inspection led to refinements for long names and sign-in feedback. Safari and physical iPhone coverage remains open.

Run the checked-in acceptance fixture with Playwright Chromium and project test dependencies installed.

    PYTHONPATH=. python tests/run_release_acceptance.py

The checked-in runner has its own viewport matrix. The five sizes listed above were verified in an extended local run.

## Release status

| Item | Evidence |
| --- | --- |
| Integration base | feat/jobinja-live-dashboard-acceptance at 37a4c6bb0496127af9cb3934bfed1c321158a7ed |
| Design branch | feat/jobinja-dashboard-visual-redesign |
| Tested local implementation commit | 2935759da13e0229d430dceebd3161e4a69ac5de |
| Production acceptance | Pending Railway deployment approval and live checks. See the [production handoff](PRODUCTION_HANDOFF.md). |

The implementation commit is available locally. Publication of the implementation was blocked by missing terminal write credentials and a stalled browser upload. These test results establish local behavior with synthetic data. Employer login, live CV collection, Railway persistence, and authenticated production n8n remain separate acceptance checks.
