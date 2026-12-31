# Portable authorized JobInja intake

**Cloud gate:** CLOUD_OWNER_AUTHENTICATION_REQUIRED. No further automated Cloud login attempts.
**Production gate:** PRODUCTION_ACTIVATION_NOT_AUTHORIZED. Both exports are inactive;
no schedule or email is enabled by this intake workflow.

## Architecture and contract

Import `workflows/jobinja-webhook-intake.json` into an authorized n8n workspace.
The existing daily-scan export remains separate. This workflow accepts an authenticated
POST with JSON, validates an allowlist, forwards it to the fixed trusted JobInja
`POST /api/employer/intake`, returns a safe receipt and polls only the accepted run ID
on `GET /api/scan/status?run_id=...`. The same Flask worker handles multipart browser
downloads and JSON originals; employer/posting/application scope, server-side HR approval,
archive validation, duplicate detection, extraction, scoring, persistence and Excel
remain JobInja's responsibilities. No client-supplied rubric, approval or model is accepted.

Request body (synthetic placeholders; use a real synthetic PDF generated below):
```json
{"employer_id":"synthetic-employer","job_id":"p1","application_id":"a1","candidate_name":"Synthetic applicant","job_title":"Synthetic reporting","filename":"synthetic.pdf","resume_base64":"BASE64_OF_SYNTHETIC_PDF"}
```
Optional `applied_at` is an ISO 8601 date/time string with a date and time separated by T. The server validates the date, field lengths, control characters, filename and canonical Base64 before creating any run. The server also rejects malformed PDF/DOCX structures before registering an applicant; full extraction and archive validation remain in the serialized worker.
Only PDF/DOCX; JSON original limit 8 MiB (approximately 11.2 MiB encoded) to leave
room for common webhook limits. Larger originals use the existing protected
multipart handoff (20 MiB), not arbitrary URLs or filesystem paths.
The receiving workspace's payload limits must be verified before sending any real data.

Generate a synthetic request on a development machine with JobInja dependencies:
```bash
python -c "import base64,json,pymupdf; d=pymupdf.open(); d.new_page().insert_text((72,72),'Synthetic weekly reporting'); print(json.dumps(dict(employer_id='synthetic-employer',job_id='p1',application_id='a1',candidate_name='Synthetic applicant',job_title='Synthetic reporting',filename='synthetic.pdf',resume_base64=base64.b64encode(d.tobytes()).decode())))" > synthetic-request.json
```
Use a separately configured synthetic JobInja employer/posting manifest; the example
identifiers are not production IDs. Never use a real applicant for initial testing.

Response examples (run ID shown is illustrative):
- 202 `{"httpStatus":202,"status":"accepted","runId":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","reasonCode":"processing"}`
- 400 rejected, invalid_payload/invalid_fields/invalid_encoding
- 403 rejected, scope_rejected; 413 rejected, file_too_large
- 409 retry_required, intake_busy (the existing active run may belong to another applicant)
- 503 retry_required, submission_unconfirmed (transport/API failure or unexpected receipt)
- 503 rejected, owner_configuration_required (export default, fails closed)
- 502 rejected, backend_authentication (review backend credential binding)
- Missing/wrong incoming credential is rejected by n8n before the workflow runs. Malformed raw JSON is rejected by the n8n 2.50.23 HTTP parser (422), distinct from the workflow's validated-payload 400. Direct Flask malformed JSON is 400.

A 202 is **not** a successful evaluation. The asynchronous worker's durable status is
available through the authorized JobInja status API and HR interface. After receipt,
the workflow polls every 10 seconds, with a 10-second per-call timeout, at most 30
attempts; transient read errors are retried. Completed is success; partial, failed,
verification_required, busy, poll_timeout and status_unconfirmed flag an error;
no backend error text or applicant personal information is put into the receipt
or terminal error message. Only a matching run ID can satisfy completion.

If busy or submission unconfirmed, retry the identical request (same employer/job/
application IDs and same original bytes) after 10–30 seconds of backoff, with a
bounded operator/client retry budget. Do not retry 4xx scope/validation failures
without correcting the input; do not retry an approval block until authorized HR
resolves it. An HTTP timeout does not prove that the backend rejected the submission.
The server serializes collection workers and reuses a saved valid evaluation. Changed
original bytes with the same identity are a conflict, not a new applicant. A failed
provider attempt can be retried; exactly-once external calls across provider-side
success followed by process crash cannot be guaranteed without provider support.
Inspect the durable run and applicant status before retrying uncertain outcomes.

## Owner configuration / import

1. Complete the official n8n Cloud browser authentication personally; open the intended
   workspace. No password, OTP, magic link or browser cookie is shared.
2. Import workflow from file, leave inactive. In **Validate Intake**, replace the empty
   `apiBaseUrl` with the trusted HTTPS JobInja origin (no trailing slash/path/query),
   after the matching JobInja API revision is available in the chosen test environment.
3. In n8n Credentials create **two independent Header Auth credentials**:
   incoming webhook header `X-JobInja-Webhook-Token` with a strong owner-generated
   secret; attach to Authenticated Intake. Outgoing header `Authorization` with
   value `Bearer <the JobInja API token>`; attach to both HTTP Request nodes.
   Keep the tokens separate, restrict credential/workflow access, do not hardcode
   them in a Code/Set node, URL, workflow export or Git.
4. Verify workflow execution settings: no saved successful/failed/manual execution
   data and no execution progress; no pinned data. In-flight execution memory,
   infrastructure logs and backups may still handle input. Verify the workspace's
   retention, data residency and processing authorization before real CV transfer.
   The 10-second waits are intentionally short; do not enable long-duration/persistent
   waits on sensitive execution data without review.
5. Use the test webhook URL displayed in the editor and **Listen for test event**.
   Send the synthetic request and correct header via your authorized local client.
   Use only a synthetic backend with explicitly isolated approval and fake provider
   transport. Verify response, exact run ID, terminal state, one stored applicant,
   profile and Excel; repeat unchanged and verify no duplicate evaluation.
6. Confirm negative cases (wrong/missing header, malformed request, busy,
   downstream unavailable, invalid/revoked/expired approval). No real providers
   or applicant data in these checks. Leave workflow inactive after the test.
7. Activation requires separate production authorization, verified source revision,
   owner-controlled credentials, Cloud data-processing approval and successful
   tenant acceptance. On activation, use the displayed production webhook URL,
   never a test URL; the schedule/email workflow is not part of this activation.

## Configuration inventory and compatibility

No n8n environment variable or community node is required by the export. Owner
configures the origin and two credentials above. Backend uses its established
`JOBINJA_API_TOKEN`, `JOBINJA_DATA_DIR`, `JOBINJA_EMPLOYER_ID`,
`JOBINJA_MANIFEST` or `JOBINJA_EMPLOYER_CONTRACT`,
`JOBINJA_RUBRIC_APPROVALS` and `JOBINJA_BROWSER_AI_AUTHORIZED`; provider
credentials/model remain only on JobInja, not n8n. Consult the repository's
`.env.example` for exact current names; do not copy it with real values into Git.

The export targets n8n 2.x core nodes: Webhook v2, Code v2, IF v2.2, HTTP Request
v4.4, Respond to Webhook v1.4, Wait v1.1 and Stop and Error v1.
Version compatibility and exact runtime status are separate from Cloud acceptance;
see the PR evidence. Test imports with the tenant's actual version before activation.
Official instructions: https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook/
and https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.respondtowebhook/ .

## Regression evidence

Run `python -m pytest -q tests/test_n8n_workflow.py tests/test_n8n_intake.py` with
Node.js and the verification dependencies installed. These tests execute the
exported JavaScript under Node and the real Flask intake, storage, approvals,
synthetic provider transport, profile and Excel pipeline; that is not itself
an n8n runtime execution. CI includes the same tests on native Windows and Linux.

### Historical local runtime acceptance (2026-12-31, before PR #51 synchronization)

An isolated n8n **2.50.23** npm runtime with Node.js 24.24.0 imported the
inactive export, then re-exported identical nodes, connections, settings and
active flag. A disposable loopback instance with two synthetic Header Auth
credentials and a synthetic TLS Flask backend was used. Actual HTTP receipts:
missing/wrong incoming auth 403; invalid encoding/missing field 400; posting
mismatch 403; valid/duplicate/revoked-approval intake 202. The first two
accepted runs completed and reused exactly one applicant and one synthetic
provider invocation. Revoked approval produced a partial run and no provider
invocation. Actual n8n execution metadata recorded five successful handled
requests and one intentionally failed approval-blocked execution. All three
accepted runs were polled by n8n. The runtime package audit reported 135
affected dependency entries (37 moderate, 66 high, 32 critical); **do not deploy
this test instance**. This audit applies to the isolated npm dependency tree,
not to Cloud. Startup tried to fetch external n8n catalog metadata; DNS denied
it. No external CV/provider traffic was used.

Reproduce with a separately provisioned isolated test-only n8n binary, OpenSSL,
and the repository verification dependencies:
```bash
PYTHONPATH=. python tests/n8n_portable_runtime.py --n8n /path/to/n8n
```
The script creates a disposable workspace with separate synthetic credentials,
HTTPS on loopback, import/export comparison and real webhook/terminal checks.
Do not run it against an owner tenant or a production n8n installation.
Historical focused Linux regression: 104 passed, 1 explicit skip, 8 deselected. See the current PR evidence for integrated-head tests; historical results do not establish combined acceptance. No Cloud tenant execution or production activation. The expanded runtime harness exercises malformed JSON, oversize and malformed originals, worker failure/retry, transient timeout/retry, concurrent duplication, and invalid/expired/revoked approval. It checks exact backend run IDs and terminal execution metadata, not merely submission receipts.

The refreshed disposable npm registry installation for this sprint returned latest/release-v2 2.50.23 (stable tag 2.49.9). Its npm audit identified 141 affected dependency entries: 2 low, 38 moderate, 69 high, 32 critical, including a direct n8n high-severity dependency-chain finding and transitive AWS SDK entries. npm suggested 2.50.11, a downgrade, not a verified safe upgrade. No patched compatible upgrade was demonstrated. Keep this isolated runtime test-only; no inference is made about n8n Cloud.

### Synchronized runtime replay (2026-12-31)

Genuine disposable n8n 2.50.23 replay exited 0 after importing/exporting four identical governed structures (nodes, connections, settings, inactive flag). Observed missing/wrong auth 403, invalid encoding/missing field 400, posting mismatch 403, malformed raw JSON 422, oversize 413, malformed original 400, valid/redelivery/worker retry/transient retry 202, concurrent duplicate 409, timeout/unavailability 503, and three approval-blocked 202 receipts with partial terminal outcomes. n8n persisted 12 successful handled executions and four intentional errors (three approval blocks plus worker failure); four synthetic records and exactly one synthetic provider call. The expected TLS disconnect traceback during the deliberate timeout was confined to this synthetic test fixture. No Cloud or production transmission.
