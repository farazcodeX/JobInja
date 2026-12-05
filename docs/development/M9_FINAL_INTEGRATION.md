# M9 Final integration

The offline release demonstration now runs from the same Flask scan endpoint used by the dashboard and n8n. The demo produces synthetic originals, validated Persian evaluations, application checkpoints, and an Excel workbook without live credentials.

## Changes

- `jobinja/demo.py` adds `--serve` for a loopback-only dashboard with the deterministic fixture pipeline. The existing offline export command and data layout remain usable. The demo checks for the bundle import store before writing to its output directory.
- `jobinja/api.py` accepts a store and scan callback for the demo. Production startup continues to use the configured local manifest and optional model provider.
- `tests/test_api.py` verifies that the protected demo scan produces two evaluated records on repeat and that a bundle import directory is rejected by the demo.
- The README now covers a joint dashboard and n8n walkthrough. Architecture and roadmap are current, and `.env.example` lists Flask settings without secret values. No runtime dependencies were added.

## Acceptance

| Check | Result |
| --- | --- |
| Python and JavaScript checks | All 65 pytest cases passed. `pip check` and `node --check jobinja/static/dashboard.js` passed. |
| End-to-end scan | Imported the workflow into isolated n8n 2.50.7 and ran it against a fresh Flask demo. Verified one PDF and one DOCX under distinct posting IDs, with a matching rubric and stored Persian evaluation for each. |
| Workbook and original links | Opened the Persian workbook and confirmed two rows and both links resolving to the generated originals. |
| Dashboard and protected downloads | Chromium at 1440 × 900 and 390 × 844 displayed both scored records. The desktop check opened an evaluation, downloaded the original PDF and workbook, and polled a manual scan to completion. The API suite checked anonymous request rejection. |
| Repeat scan | The dashboard scan after the n8n run kept exactly two applications and both originals. The original files and JSON snapshot retained their hashes and modification times. |
| Recoverable failures | The full suite covered invalid resumes, interrupted downloads and listings, failed evaluation retries, atomic snapshot failures, and overlapping runs. |
| Live Jobinja | Both Jobinja hosts returned proxy HTTP 403. Employer credentials were unset. Live retrieval, CV download, status side effects, and deduplication against native IDs remain unverified. |
| Live provider and production n8n | An OpenAI key was unavailable, so evaluation used deterministic fixtures and mocks. The export is inactive. Bontech's schedule and HR delivery remain deployment checks. |

## Remaining release checks

Confirm Bontech's authorized integration and approved network access before touching an employer application. Verify posting and application IDs, job description association, safe viewing and download behavior, and deduplication with an approved test record. Verify the approved live model, protected deployment, shared-folder workbook links from an HR workstation, and n8n production delivery. The README documents the local bundle import and synthetic demonstration.

Branch `feat/m9-final-integration` starts from `e034d0e`, the merge of M8 into main. The closure report records the final SHA and remote verification. Local verification services were stopped after testing.
