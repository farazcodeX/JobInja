# M8 n8n automation

M8 adds an importable daily n8n workflow for the protected Flask scan API. The schedule defaults to 09:00 Asia/Tehran and the manual trigger uses the same path.

## Implementation and decisions

- `workflows/jobinja-daily-scan.json` starts a scan, validates the returned ID, and polls that ID every five seconds. HTTP 409 with an active run ID joins that run. Polling stops at a terminal state or after 60 reads, with a 420-second overall execution timeout.
- The outcome records scan status, HTTP status, run ID, and issue count. Failed, busy, timed-out, and review-needed outcomes surface as failed n8n executions for operator attention. Flask retains the application checkpoints and deduplication.
- The optional SMTP step sends an outcome summary without applicant data. It is disabled in the export. Configure both HTTP nodes with an n8n Header Auth credential and use n8n's SMTP credential store if enabling notifications. The export contains no credential binding or token.
- README, architecture, and roadmap document setup and execution. `tests/test_n8n_workflow.py` checks the import defaults and graph wiring. No Python dependencies were added.

## Verification

- All 63 pytest cases passed, including two workflow contract cases. `pip check` passed.
- Imported the workflow into isolated n8n 2.50.7 with a synthetic credential and executed it twice against local Flask. Each run polled its returned run ID and the JSON store retained one application. An invalid bundle produced a failed Flask scan and a failed n8n execution.
- A local HTTP fixture returned 409, then running, then completed. n8n followed the active ID and made two status calls. A local SMTP sink received the expected outcome and run ID with the notification step enabled in a test copy.
- Evaluated the cron expression with n8n's cron library and confirmed it resolves to 09:00 in Asia/Tehran.

## Limitations and handoff

The exported workflow is inactive. Production activation, a daily trigger firing on Bontech's n8n instance, and real HR email delivery were outside the local verification. Jobinja live access remains unverified. The local Flask and test services were stopped after verification.

Branch `feat/m8-n8n-automation` starts from `7ad1e25`, the merge of M7 into main. The closure report records the final SHA and remote verification.
