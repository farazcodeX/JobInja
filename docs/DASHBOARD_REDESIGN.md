# Dashboard redesign

## Status

The redesigned Persian RTL dashboard is implemented in the application source:

- `jobinja/templates/dashboard.html`
- `jobinja/static/dashboard.css`
- `jobinja/static/dashboard.js`

Design reference: [JobInja · Persian HR workspace in Figma](https://www.figma.com/design/XUt5zo9akdWBWW9tqFU2tV/).

## Design direction

The interface uses a restrained Apple-inspired product sensibility without copying Apple's interface: clear hierarchy, calm surfaces, consistent spacing, restrained indigo accents, readable typography, subtle depth, and responsive controls.

- Canvas: warm near-white lavender (`#f5f5fa`).
- Primary text: deep navy/indigo (`#24213f`).
- Primary action: indigo (`#5146b7`).
- Primary metric: dark navy surface.
- Cards: white with subtle borders and low-elevation shadows.
- RTL: Persian content and labels remain right-to-left; technical eyebrow labels use left-to-right text direction.

No remote font or analytics dependency is loaded by the dashboard. The font stack prefers Vazirmatn if installed locally, then system UI fonts and Tahoma.

## Functional behavior retained

The redesign preserves the existing DOM hooks and Flask API contract:

- Bearer-token login and logout.
- Dashboard metrics and latest scan status.
- Start scan and poll the persisted run ID.
- Job, status, candidate-name, and score-order filters.
- Applicant detail dialog with evaluation summary, evidence, missing criteria, and evaluation status.
- Protected Excel and original CV downloads.
- Explicit messaging for partial, failed, and verification-required runs.

The token remains in page memory only. It is not written to local storage, cookies, or URL parameters.

## Responsive behavior

- Desktop: full applicant table and five metric cards.
- Tablet: three metric columns and two-column filter layout.
- Phone: metric cards become a two-column grid; the applicant table transforms into individual readable cards. Applicant name and job title remain visible, score/status/date labels are explicit, and the details action remains accessible.
- Very narrow phones: filters and primary actions stack vertically.
- The detail dialog becomes a bottom sheet on phone layouts and respects the device safe-area inset.
- Reduced-motion preferences are respected.

## Evaluation and privacy cues

The dashboard displays missing/blocked/failed evaluation states without converting missing scores to zero. A note reminds reviewers that scores and summaries support human review and are not an automatic hiring decision.

## Validation

The source-level dashboard hooks are covered by `tests/test_dashboard_assets.py`. The JavaScript syntax can be checked with:

```bash
node --check jobinja/static/dashboard.js
```

The complete project suite should be run with:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

A successful fixture suite does not establish a live Railway deployment or real Jobinja access. Verify the deployed revision and perform a controlled, authorized acceptance test separately.

## Release notes

This redesign replaces the prior duplicated green/blue CSS overrides and the narrow-screen behavior that hid job-title and date columns. The mobile view now presents each application as a card instead of hiding important fields. README instructions distinguish the local synthetic demo from production.
