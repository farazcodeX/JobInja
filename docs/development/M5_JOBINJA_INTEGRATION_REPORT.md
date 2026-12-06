# M5 Jobinja collection and M0–M5 verification

This report records the local bundle milestone. The [native employer collection follow-up](NATIVE_EMPLOYER_COLLECTION.md) tracks the later Playwright implementation and live acceptance checks.

## Implementation

- `jobinja/jobinja_export.py` validates a local, project-defined bundle manifest. It binds authorized originals to their posting metadata and approved rubric. It is an import format for data Bontech supplies, and support for a Jobinja-native format remains unverified.
- `jobinja/collection.py` deduplicates using source, posting ID, and application ID. Candidate name serves display purposes. It saves original PDF and DOCX bytes under an identity-derived filename and publishes each copy atomically.
- The collector advances the existing extraction, evaluation, and storage checkpoints and uses the existing Excel exporter. It retains the original after a failed evaluation. An interrupted listing leaves completed checkpoints available on rerun. Unsupported originals require review, and corrupt supported originals are retained with a processing issue.
- `jobinja/demo.py` now drives the same collection pipeline with generated originals and deterministic assessment. `tests/test_collection.py` adds seven fixture and mock cases. The README, architecture, and roadmap reflect the new source and remaining access dependency. There are no new dependencies.

## Access investigation and side effects

The cloud proxy returned HTTP 403 to HTTPS CONNECT for both `jobinja.ir` and `panel.jobinja.ir`. The employer credential variables were unset. An unofficial community project does not establish an official employer integration, export contract, or permission to automate.

Direct account authentication, job retrieval, application retrieval, identifier semantics, supported native exports, CV download behavior, and whether a view or download changes status remain unverified. No employer login or candidate operation ran. The bundle import performs local reads and writes and does not contact the employer panel.

The live check requires a Bontech-authorized access route and an approved network path. Confirm vendor support and view/download side effects on a test posting before accessing active applications. The local import can be used once Bontech provides an authorized export and a mapping to the manifest. Scope the store to one employer account and preserve stable IDs across imports. For changed descriptions on a previously registered posting, reconcile the job version before rerunning.

## Full-project verification

| Check | Result |
| --- | --- |
| Python tooling and dependency consistency | `python -m pip check` passed. |
| M1–M4 and M5 automated tests | 45 passed. M1 had 11 extraction cases, M2 had 16 evaluation cases, M3 had seven storage cases, M4 had four reporting cases, and M5 had seven collection cases. |
| Collector fixtures and mocks | Passed posting and application association, distinct posting records for the same applicant, byte-for-byte copies, unsupported and corrupt files, interrupted download and listing recovery, evaluation retry without recopying, and path validation. |
| Offline CLI end to end | Ran the demo twice with credential variables removed. Both runs preserved two distinct records, the same scores and Persian summaries, and two workbook rows. Both original links resolved. The original files and JSON checkpoints retained their contents and modification times. |
| Bundle import CLI | Imported a synthetic PDF from a local manifest without an API key. Verified the extracted checkpoint and workbook link. |
| Live Jobinja | Blocked by proxy policy and unverified authorized access. |
| Live OpenAI | No API key configured. Provider tests use mocks. |
| Flask and frontend | Deferred to later milestones. No API or browser application is present. |

The milestone is partially complete. Local import and the M0–M5 offline workflow are verified. Direct Jobinja collection and clicking links from the HR workstation remain outstanding. Branch `feat/m5-jobinja-integration` starts from `bfa15d5`, the merge of M4 into main. The closure report carries the final SHA and verified push.
