# Local Jobinja employer browser runner

Run the browser on an approved workstation that can reach the employer panel. Authentication is verified only when the configured protected page reaches its expected route and an observed authenticated UI marker is visible. Supply selectors from the approved test flow. Use the Phase 2 acceptance record below for the current browser and live verification status.

## Operator setup

On Linux, use Python 3.13 and run these commands from the repository root:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
```

On Windows, run these PowerShell commands from the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-browser.txt
.\.venv\Scripts\python.exe -m playwright install chromium
```

The runner uses the machine's browser network settings. Use Bontech's approved network and any vendor-required proxy settings. An approved installed Chromium can be selected with `--chromium`.

The default state directory is `%LOCALAPPDATA%\JobInja` on Windows and `~/.local/share/JobInja` on Linux. It contains the dedicated browser profile and a separate employer data directory. The runner rejects paths inside the repository, verifies per-user file permissions, and checks Windows ACL ownership and allow rules with PowerShell. Use an approved private NTFS directory on Windows. The Windows ACL and locking paths were implemented and remain untested on Windows. Linux was used for the tests below.

The runner examples below use PowerShell. On Linux, use `python` from the activated environment and pass the private JSON files by path.

## Login and verify

```powershell
.\.venv\Scripts\python.exe scripts/jobinja_browser.py login
```

Verify the sign-in domain in Chromium before entering rotated credentials. Use the sign-in page approved by Bontech and Jobinja. Decline password-save prompts and complete MFA or CAPTCHA yourself if prompted. Press Enter in the terminal once you finish. The command without a contract saves the local profile, reports **authentication unverified**, and exits with code 2.

On a vendor-approved account or test posting, identify the actual protected page and a unique visible signed-in control. Verify that a signed-out browser cannot reach that protected state. Save the verified contract outside the repository. The CLI accepts only the configured employer origin, and the protected page must be distinct from the panel homepage.

```powershell
$Contract = Join-Path $env:LOCALAPPDATA 'JobInja\verified-ui.json'
.\.venv\Scripts\python.exe scripts/jobinja_browser.py login --contract $Contract
.\.venv\Scripts\python.exe scripts/jobinja_browser.py status --contract $Contract
.\.venv\Scripts\python.exe scripts/jobinja_browser.py inspect --contract $Contract
```

Closing Chromium retains the dedicated profile where the vendor preserves its session. Status always probes the protected view. A configured login or challenge control triggers a request for operator action. To end access, open the same profile with `login`, use Jobinja's sign-out control in Chromium, and close the runner. Confirm with `status --contract` that authentication is no longer valid. To clear local session data, remove only `browser-profile` from the private state directory after Chromium has closed. Keep applicant records and workbooks under Bontech's retention policy. The runner emits no cookies, credentials, URLs, screenshots, traces, or applicant text in diagnostic output. It refuses to open an employer session while browser debug settings are enabled.

### Verified UI contract fields

Fill these fields from the actual UI after vendor authorization. Use role and exact accessible name where a control has one. The type definitions are in `jobinja/browser_agent.py`. The test fixture includes a loopback contract solely for synthetic tests.

| Field | Verified information required |
| --- | --- |
| `protected_url` | Actual protected route on the employer origin, beyond the homepage |
| `authenticated` | Unique authenticated control, visible throughout the permitted flow |
| `login_required`, `challenge` | Observed sign-in or challenge controls when available |
| `navigation.postings_link` | Actual link from the protected page to job postings |
| `navigation.postings`, `navigation.applicants` | Visible listing container `ready`, scoped item `links`, observed stable `id_attribute`, and optional observed pagination link `next` |
| `navigation.download` | Observed CV control on the applicant’s detail page |
| `navigation.filename_attribute` | Optional observed filename attribute. A DOCX filename opts into DOCX validation. Otherwise the adapter expects a PDF. |
| `navigation.download_origins` | Optional exact vendor-approved HTTPS origins for document links, viewer pages and redirects. Include the port if required. The panel origin is implicit. |
| `navigation.viewer_document_id` | Optional verified ID of the viewer’s original document link, iframe, embed, or object. Use only a resource observed in the authorized viewer. |
| `navigation.download_verification_paths` | Optional exact, same-origin sign-in or verification paths observed during file delivery. |
| `navigation.rubrics` | Bontech-approved rubrics indexed by verified posting ID |

Each control specifies one selector strategy. Prefer `role` with an exact `name`, `label`, or `test_id`. Use `css` for rendered controls without a stable accessible name. Postings, applicant details, and pagination remain restricted to the verified employer origin. Configure separate document origins only after Bontech and Jobinja confirm them. The download allowlist accepts origins without paths, wildcards, credentials, query strings, or fragments. Production uses HTTPS with certificate validation. Loopback HTTP is supported for local fixtures.

For postings with a stable identifier in the last URL path segment, set `navigation.postings.id_from_link_path` to `true`. For an applicant list opened through row controls, set `navigation.applicants.links` to the row selector and `id_attribute` to the row's stable application identifier attribute. Use `navigation.applicants.title` to select the name inside the row. Configure `navigation.applicant_preview` with `open` scoped to the row, `dialog` for the preview container, and `ready` for a loaded control inside it. Set `row_target_attribute` and `dialog_target_attribute` to the attributes that identify the same preview. The runner clicks the observed control and compares those attributes, then looks for `navigation.download` inside the verified preview. Use `approved_applicants` to restrict the first acceptance scan.

## Capture one real CV before mapping the dashboard

The `pilot` command opens visible Chromium and waits for one click on Jobinja's actual download control. It needs no UI contract. Use an approved test posting and applicant. Sign in directly, complete any human verification, and open the approved application in the same Chromium tab. Press Enter in the terminal, then click the CV download in Chromium. The runner captures and validates that file and saves the extracted record and workbook under `pilot-data`. This pilot establishes an operator-mediated download only. Use `status --contract` to verify authenticated UI state independently.

Save a private metadata JSON file outside the repository. Use the actual stable application and posting IDs from the approved test flow, the approved job description and rubric, and a synthetic label for a test applicant. Keep credentials and session information out of this file. This example shows the schema. Replace each value with approved pilot metadata:

```json
{
  "job_title": "Approved pilot posting",
  "application_id": "REPLACE_WITH_VERIFIED_APPLICATION_ID",
  "candidate_label": "Authorized pilot applicant",
  "rubric": {
    "job_id": "REPLACE_WITH_VERIFIED_POSTING_ID",
    "version": "1",
    "description": "Replace with the approved job description.",
    "criteria": [{"id": "test", "requirement": "Replace with the approved criterion.", "weight": 100}]
  }
}
```

With the file saved under the private JobInja state directory:

```powershell
$Pilot = Join-Path $env:LOCALAPPDATA 'JobInja\approved-pilot.json'
.\.venv\Scripts\python.exe scripts/jobinja_browser.py pilot --pilot-file $Pilot --confirm-authorized
```

The two-minute capture accepts one PDF or DOCX from the panel's origin, including a same-origin browser Blob. A separate download host needs vendor verification before extending this boundary. Retrying the same posting and application ID preserves one record. The collector performs local extraction and leaves scoring disabled for this pilot. The pilot store is separate from the automated collector store.

## Automated one-applicant pilot

Run this only after Bontech and Jobinja confirm collection permission and any side effects of opening applicant details or downloading. Use an explicitly approved test posting:

```powershell
.\.venv\Scripts\python.exe scripts/jobinja_browser.py collect --contract $Contract --confirm-authorized --job-id VERIFIED_JOB_ID --limit 1
```

The limit caps applicant-detail discovery. For the live trial, also set `approved_applicants` to the exact authorized posting and application IDs. Use `status` with the authorized saved profile and the private `JOBINJA_EMPLOYER_CONTRACT`. The direct CLI collects locally without evaluation. To verify the persisted scan outcome as well, run the manual Flask scan against the same approved scope in an isolated private data directory. Set `JOBINJA_BROWSER_STATE` to the dedicated authorized profile state. Use an approved evaluator only if HR has authorized it.

### Phase 2 download behavior and evidence

At the verified Phase 1 revision, a loopback browser reproduction collected a direct PDF attachment. An HTML viewer returned HTTP 200 without emitting a download event. An attachment redirected through HTTP 302 to a second origin, returned HTTP 200 with a PDF, and emitted a download event. The old adapter rejected the returned CDN origin. These are two confirmed adapter failure paths. The [earlier live pilot](../evidence/README.md#1-collection-in-the-employer-portal) observed CDN and viewer delivery, but did not isolate an equivalent failing automated request.

For a rendered CV link, the adapter uses Playwright’s request context with the browser’s cookie jar. It checks each redirect target against the exact configured origins before following it. It reads a direct or inline document from the response, or follows one explicitly configured original-document element in an HTML viewer. It does not derive resource URLs from query parameters or run viewer scripts. A native button or same-origin Blob can still emit a Chromium download event. The adapter waits for completion and cancels a stalled transfer.

The existing collector stages the bytes privately and checks length and type. For PDFs it checks the signature, end marker, and an unrepaired parse. Canonical application identity and the SHA-256 digest determine the archive filename. A retry reuses an existing file when its bytes match the recorded digest and the record has no unresolved review issue. An absent archive can be restored from a matching original under the same filename. A valid cached file is reused even if the vendor serves newer bytes later. Detecting updated vendor originals requires a separately approved refresh policy.

An unsuccessful response or invalid file remains retryable with a redacted reason. An observed employer verification boundary awaits operator action through the existing verification-required workflow. A CDN denial retains its actual HTTP status. No existing evaluation or publication rules change. Test the original PDF with an authorized viewer, then repeat against the same application and confirm its record count, archive digest and download count. Keep the candidate identity and data private.

The adapter requires a verified HTTP link, a configured static viewer element, or a supported native download control. Site-specific script-only viewers, private redirect requirements and vendor-specific controls still require observation in an authorized live session. Playwright buffers HTTP response bodies before the adapter applies its size checks. The file-size checks protect the archive but do not cap Playwright’s transfer memory.

## Verification

The full repository suite and the independent Chromium fixture use synthetic data. To rerun the browser fixture on Linux with system Chromium:

```sh
PYTHONPATH=. JOBINJA_TEST_CHROMIUM=/usr/bin/chromium python tests/browser_employer_fixture.py -v
python -m pytest -q -p no:cacheprovider
```

The fixture exercises a protected marker, session reuse across separate Chromium contexts, expiry and a human challenge, two posting and applicant pages, PDF and DOCX downloads, one-applicant collection, repeat deduplication, unavailable download handling, private paths, and redacted errors. The final run passed all 124 repository tests and all seven loopback Chromium checks. The CLI refused a repository state path and a collection attempt without confirmation, each with exit code 2. `pip check` passed.

## Password login and CSV

Install requirements-browser.txt and run `python -m playwright install chromium`.
Prepare the private contract described above using the actual protected route,
signed-in marker, approved postings and observed navigation controls. The
fixture contains synthetic examples only. Optional top-level username_css,
password_css and submit_css override the single-page login selectors.
The automatic path supports a same-origin POST form. Federated or multi-step
login can use the existing visible manual login command.

```sh
python scripts/jobinja_browser.py collect --auto-login --contract /private/contract.json --confirm-authorized --limit 1
```

Use the employer administrator account when prompted. The terminal hides
the password. Complete any browser verification when prompted. Remove the
limit after checking one original and its row. For unattended runs add
--headless and inject JOBINJA_USERNAME and JOBINJA_PASSWORD through the
scheduler's secret manager. A valid saved session skips credential entry.
An unresolved challenge requires a visible run. Monitor nonzero exits.

Successful collection replaces employer-data/applications.csv with a UTF-8
BOM snapshot of all stored applications, including extracted text, status
and relative paths to originals. Keep the directory private. Import IDs as
text in spreadsheet software. Formula-like strings receive a protective
apostrophe. Inspect missing-file rows and download counts. A failed run can
leave the previous CSV in place. The CSV is generated locally from the archive.

### Employer identity and evaluation readiness

Use a permanent account identifier in the private browser contract as `employer_id` or configure `JOBINJA_EMPLOYER_ID`. Use the same identifier in manifest intake for that authorized account. The [manifest guide](../IMPORT_MANIFEST.md#employer-identity-and-legacy-data) documents the v1 backup and migration mapping.

When a posting has been approved for intake but still needs a rubric, put its real posting ID and description in `navigation.posting_descriptions`. Only configured posting IDs are eligible. The scheduled scan leaves its score blank until an approved rubric is supplied. Operator verification remains part of sign-in. Complete it in the authorized visible browser and start a new scan against the same private data directory.

### Worker runtime launch failure

A Chromium process that cannot start is a worker-runtime failure, not an employer-login failure. The CLI exits 2 with a redacted diagnostic; the Flask scan stores terminal `failed` / `browser_runtime_unavailable`. Install a supported Chromium executable and dependencies on the intended worker host, check the private profile directory permissions, then rerun the probe before starting a new scoped scan. The failed run does not create applicant records and does not prevent a subsequent attempt. Do not retry authentication or CAPTCHA to resolve a browser process that never started.

If the diagnostic identifies a denied browser profile socket, use a host that permits Chromium to create its local process-singleton socket. A successful Chromium version check alone does not exercise profile creation. Run the existing CLI probe with the intended executable before employer sign-in.
