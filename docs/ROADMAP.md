# Development roadmap

Each milestone starts from the approved base, runs its acceptance checks, and gets a focused branch, a README update, and a report under `docs/development/`. Push the branch for review and verify the remote SHA. Continue to the next dependent milestone after the merge or an explicit decision on its base.

| Milestone | Branch | Acceptance |
| --- | --- | --- |
| M0 Discovery | `feat/m0-project-discovery` | Planning and toolchain checks complete on this branch. Live access remains an M5 dependency. |
| M1 Resume processing (implemented) | `feat/m1-resume-processing` | Extract usable PDF and DOCX text. Flag invalid and low-text files for review. |
| M2 AI evaluation (implemented) | `feat/m2-ai-evaluation` | Two job rubrics, validated Persian output, evidence, and deterministic weighted scoring tests. |
| M3 JSON storage (implemented) | `feat/m3-json-storage` | Persist job-scoped application identity, rule out duplicate records, and verify recovery from a failed stage. |
| M4 Excel reporting (implemented) | `feat/m4-excel-reporting` | One-command fixture-to-workbook demo. A second run keeps the row count unchanged. Verify shared-folder resume links. |
| M5 Jobinja integration | `feat/m5-jobinja-integration` | Verify authorized collection, posting association, original download, and duplicate handling. Local bundle path verified with fixtures. Direct access remains blocked. |
| M6 Flask API (implemented) | `feat/m6-flask-backend` | Protected application data and scan endpoints, status by run ID, overlapping scans rejected. |
| M7 Dashboard (implemented) | `feat/m7-frontend-dashboard` | Data-backed review views, filters, resume access, and manual scan status. |
| M8 n8n (implemented) | `feat/m8-n8n-automation` | Import the workflow, trigger the same API on the Tehran schedule, and test completion and failure handling. |
| M9 Final integration (offline verified) | `feat/m9-final-integration` | Reproduce and document the full demonstration, including repeat scans, and record fixture and live results separately. |
| M10 Full verification (offline verified) | `feat/m10-full-verification` | Rerun M0–M9, record reproducible findings, and verify offline acceptance independently of live readiness. |
| M11 M10 findings and reliability (offline verified) | `feat/m11-m10-findings-hardening` | Preserve previous resume versions, recover corrected resumes after extraction failure, report actual file availability, and rerun full offline regression. |
| M12 Excel availability (offline verified) | `feat/m12-excel-resume-availability` | Keep all rows when archived resumes are unavailable, restore links on regeneration, and preserve atomic export. |
