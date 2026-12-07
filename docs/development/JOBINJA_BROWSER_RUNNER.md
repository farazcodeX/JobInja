# Local Jobinja employer browser runner

Run the browser on an approved workstation that can reach the employer panel. Authentication is verified only when the configured protected page reaches its expected route and an observed authenticated UI marker is visible. Supply selectors from the approved test flow. The Codex Cloud proxy rejected the HTTPS tunnel before TLS, so live sign-in, postings, applicants, and CV downloads remain unverified.

## Operator setup

On Linux, use Python 3.12 and run these commands from the repository root:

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
| `navigation.download`, `navigation.filename_attribute` | Observed resume action on applicant detail and its filename attribute |
| `navigation.rubrics` | Bontech-approved rubrics indexed by verified posting ID |

Each control is an object containing `role` and optional `name`. The adapter uses links actually rendered inside the configured listing. If the panel uses controls without stable links, IDs, or visible filename metadata, the observed UI needs a matching adapter change before live use. Same-origin downloads are the current boundary. Separate vendor download hosts require verification before extending it.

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

The limit caps applicant-detail discovery. The adapter opens the observed CV control and uses Chromium's download event. The expected format comes from the observed filename and is verified against the actual bytes by the existing collector. Chromium stages the file locally before the adapter checks size and streams it to the collector. Temporary download files are cleaned up. A missing or failed transfer retains the applicant record for retry. The private employer store receives originals, JSON records, and the workbook. The scan makes no LLM calls and leaves Flask and n8n scheduling as they were.

For live acceptance, reopen the browser with `status`, collect one authorized test CV, verify its original download and its JSON/Excel records, and check its protected dashboard entry using the employer data directory. Repeat the same scan and confirm one logical record. When Jobinja supplies no verified digest, a repeat may redownload once to compare content without adding a permanent duplicate.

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
