# JobInja

See the [production handoff](docs/PRODUCTION_HANDOFF.md) for Gemini, connectivity diagnostics, live acceptance gates and n8n verification.
Bontech's recruitment assistant archives CVs, prepares Persian evaluations and generates an HR workbook. The dashboard and n8n can trigger either local manifest imports or native Playwright collection. Live Jobinja access still needs site verification.

## Daily employer mode

Install requirements-browser.txt and Chromium. Follow the [browser guide](docs/development/JOBINJA_BROWSER_RUNNER.md) for the private contract and a visible one-CV pilot. Use the same OS account and profile for Flask. Keep all credentials and contract files outside Git.

| Setting | Purpose |
| --- | --- |
| JOBINJA_EMPLOYER_CONTRACT | Absolute path to the verified private JSON. Unset JOBINJA_MANIFEST in this mode. |
| JOBINJA_BROWSER_STATE | Private profile parent used by the browser CLI |
| JOBINJA_DATA_DIR | Private archive, ideally employer-data from the same CLI run |
| JOBINJA_USERNAME and JOBINJA_PASSWORD | Inject through the service secret manager for same-origin POST login when the session expires |
| JOBINJA_CHROMIUM | Optional browser executable |
| JOBINJA_API_TOKEN | Required private Flask bearer token |
| JOBINJA_OPENAI_MODEL and OPENAI_API_KEY | Enable evaluation only after approval to process applicant data |
| JOBINJA_HR_SHARE | Optional existing separate HR directory. Grant the service write access and HR read access. On Linux use an inherited HR group and verify directory traversal. |

Configure each approved posting with its actual description and weighted requirements. Use Persian requirement labels for readable missing-information cells. Set optional navigation.description to the accessible role and name of the description on the first applicant listing to detect changes. Without this control the configured description is authoritative. New or absent posting IDs fail the scheduled run after processing configured matches. Reconcile the contract before rerunning. Existing scores persist across rubric edits and require separate review.

Use the existing n8n workflow and authenticated POST /api/scan. Test manually before activating the schedule. Headless verification challenges require visible sign-in. Monitor terminal status and issue counts. Unscored or unavailable records need review. The private CSV contains full extracted text. Only linked originals and report.xlsx are copied to the HR directory. Publication replaces individual files, leaves historical copies in place and can fail if Excel locks the workbook. Check share permissions and retention separately. Never share the browser profile.

## Install

Use Python 3.12 on Linux with Bash for the verified application setup. Run these commands from the repository root.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Jobinja employer-panel collection

Follow the [browser runner guide](docs/development/JOBINJA_BROWSER_RUNNER.md) from an approved workstation and network. For the one-CV pilot, an authorized operator signs in directly in Chromium, completes any MFA or CAPTCHA, and clicks the download control for an approved test applicant. The runner validates and archives the original PDF or DOCX, extracts text, and writes private JSON and Excel files. The pilot makes no model calls.

Automated collection reuses that browser session and requires the verified employer page contract described in the guide. Select the scan source as described above. In the latest Cloud check, the outbound proxy returned HTTP 403 while opening the HTTPS tunnel to the employer panel. Live sign-in, a real CV download, and repeat-run verification remain release gates. [Employer collection status](docs/development/NATIVE_EMPLOYER_COLLECTION.md)

## Extract a resume

```python
from jobinja.resume import ExtractionStatus, extract_resume

result = extract_resume("sample.pdf")
if result.status == ExtractionStatus.EXTRACTED:
    print(result.text)
else:
    print(result.reason)
```

PDF text is extracted page by page. DOCX extraction covers body paragraphs and tables. Whitespace is normalized while Persian characters and zero-width non-joiners are preserved.

The result includes text, status, and a reason when review or recovery is needed. By default, fewer than 40 letters or digits triggers `needs_review` and preserves any partial text. Use `min_text_characters` to adjust the threshold. Unreadable and unsupported files return `failed`. Scanned PDFs require manual review if they lack a usable text layer. OCR is deferred.

## Evaluate against a job rubric

Use an approved OpenAI model that supports structured output. Set `OPENAI_API_KEY` securely in your environment. Use synthetic data until Bontech approves a provider for applicant data.

```python
from jobinja.evaluation import Criterion, JobRubric, evaluate_resume
from jobinja.openai_provider import OpenAIEvaluationProvider

rubric = JobRubric(
    job_id="reporting",
    version="1",
    description="Build Python reports and query relational data.",
    criteria=(
        Criterion(id="python", requirement="Build Python reports", weight=70),
        Criterion(id="sql", requirement="Query relational data with SQL", weight=30),
    ),
)
provider = OpenAIEvaluationProvider(model="gpt-4.1-mini")
result = evaluate_resume("Built weekly reporting scripts in Python.", rubric, provider)
print(result.model_dump_json(indent=2))
```

Pass only usable extracted text to the evaluator. Remove unnecessary identifying information before use. The evaluator masks common email and Iranian mobile patterns, with other personal details left to the caller.

Weights must total 100. Python awards full weight for supported criteria, half for partially supported criteria, and zero for explicit shortfalls or insufficient evidence. The result lists criteria with insufficient evidence and reports evidence coverage independently of the score. Quotes are checked against the supplied text. Recruiters should verify the interpretation and make the hiring decision. Invalid or incomplete provider responses raise an `EvaluationError` for retry or manual review.

## Store applications locally

The JSON store uses Linux/POSIX file locking. Keep its file in a private local data directory on the processing machine. The repository ignores `data/`.

```python
from jobinja.storage import Application, Checkpoint, JsonApplicationStore

store = JsonApplicationStore("data/applications.json")
candidate = Application(
    source="fixture",
    job_id="reporting",
    application_id="sample-42",
    candidate_name="متقاضی نمونه",
    job_title="کارشناس گزارش‌گیری",
    job_description="Build weekly reports.",
)

with store.run() as run:
    record, created = run.register(candidate)
    if record.checkpoint == Checkpoint.DISCOVERED:
        # Advance after the original resume has been saved successfully.
        run.advance(candidate.key, Checkpoint.DOWNLOADED, resume_path="resumes/sample.pdf")

print(store.records()[0].status)
```

The combination of source, posting ID, and application ID identifies a record. Re-registering it returns the saved record. Each successful stage saves a checkpoint. Call `run.flag(...)` with a `ProcessingIssue` to record a failure or a review outcome while retaining that checkpoint. On retry, resume at the next stage. Treat `RunInProgress` as a busy result when another job owns the lock.

## Run the offline demo

From the repository root, with the dependencies installed, run:

```sh
python -m jobinja.demo
```

Open `data/demo/report.xlsx`. The demo generates a synthetic PDF and DOCX, extracts their text, evaluates it using deterministic fixture responses, saves the records in JSON, and exports the workbook. Running the command again keeps one row per application. The demo requires no credentials or network requests. Use `--output-dir` to choose a dedicated demo folder.

The right-to-left workbook includes Persian headings, filters, score formatting, and resume links. Keep the report and its `resumes/` folder together when moving or sharing the demo. Verify the links using the HR workbook client and its shared-folder permissions before a live rollout.

If an archived resume is unavailable, the next export keeps the application and its evaluation, and shows `فایل رزومه در دسترس نیست` in the resume column. Restoring the file brings back its hyperlink on the next export.

Regenerate just the workbook from a saved snapshot without rerunning extraction or evaluation:

```python
from jobinja.reporting import export_report
from jobinja.storage import JsonApplicationStore

records = JsonApplicationStore("data/demo/demo-applications.json").records()
export_report(records, "data/demo/report.xlsx", resume_root="data/demo/resumes")
```

### Demo the dashboard and n8n together

Set `JOBINJA_API_TOKEN` to a private token in your shell. Start the synthetic dashboard on the local machine:

```sh
python -m jobinja.demo --serve --output-dir data/demo
```

Open the root URL printed by Flask and sign in. Use the scan button to generate and evaluate two synthetic resumes. Open a candidate, download the original, and export the Persian workbook. Run the scan again and verify the dashboard still shows two applications. The server uses deterministic fixture responses and requires no Jobinja or model credentials. Set `--port` if port 3000 is in use, or choose a fresh demo directory to start with an empty dashboard.

For the n8n portion, import the workflow below and point it at this same demo server. Execute **Manual Test**. Reload the dashboard and sign in to see the latest run. Repeat the workflow to verify the application count stays unchanged. Use a separate data directory for authorized Jobinja bundles.

## Import an authorized Jobinja bundle

Jobinja's supported export format remains unverified. If Bontech supplies an authorized export and original files, prepare the following **project-defined JSON manifest** alongside those files. Use the actual posting ID, application ID, job description, and approved versioned rubric. Each resume path is relative to the manifest.

```json
{
  "postings": [
    {
      "title": "Synthetic reporting role",
      "rubric": {
        "job_id": "posting-1",
        "version": "1",
        "description": "Build weekly reports.",
        "criteria": [{"id": "reports", "requirement": "Build reports", "weight": 100}]
      },
      "applications": [
        {
          "application_id": "application-1",
          "candidate_name": "Synthetic applicant",
          "resume_path": "originals/sample.pdf"
        }
      ]
    }
  ]
}
```

```sh
python -m jobinja.jobinja_export /path/to/manifest.json --output-dir data/jobinja
```

The import copies originals, extracts text, and produces `data/jobinja/report.xlsx`. If Bontech has approved the provider and prepared the applicant data for that provider, pass `--openai-model gpt-4.1-mini` with `OPENAI_API_KEY` configured securely to evaluate extracted records. Rerun against the same output directory to resume. Keep the manifest entries for unfinished records. Unsupported or corrupt originals and evaluation errors are recorded for review. Saved originals and bundles belong in private storage.

If extraction failed or required review, supply the corrected resume under the same posting and application IDs, then rerun the import. A changed file is archived under a new name and retried on the existing record. The previous bytes stay in the archive. Resubmitting the same corrected file is safe. If extraction already succeeded and the incoming bytes differ, the record requires manual review and keeps the existing resume and evaluation. Resubmitting the archived version clears that conflict.

## Run the Flask API

Use `.env.example` as a reference for the environment variables. Set `JOBINJA_API_TOKEN` to a private, randomly generated token through your environment. Use the same `JOBINJA_DATA_DIR` as the bundle import output directory. Set `JOBINJA_MANIFEST` to the authorized local manifest to enable scans. For approved live model use, set `JOBINJA_OPENAI_MODEL` and `OPENAI_API_KEY`; otherwise the scan stops at extraction and still updates the workbook.

```sh
python -m flask --app jobinja.api:create_app run --host 127.0.0.1 --port 3000
```

Open `/` on the running Flask service and enter the configured token. The dashboard reads current stats and applicants, supports search and filters, and shows Persian evaluations and evidence in the detail view. Use the scan action to import the configured bundle and poll progress. The browser keeps the token in memory for the current page. Reloading requires sign-in again. The details view shows an unavailable state if a resume is missing. If the file disappears after opening the details, a download attempt updates the state. Reopen details after restoring the file.

All API endpoints require the `Authorization: Bearer <token>` header.

| Route | Behavior |
| --- | --- |
| `GET /api/dashboard` | Counts and mean score. New counts cover discovered and downloaded records. Pending counts cover unscored records without an issue. |
| `GET /api/applications` | List applications. Optional filters are `q` for name, `job_id`, `job_title`, `status`, and `sort=score_asc` or `sort=score_desc`. |
| `GET /api/applications/<id>` | Job description, evaluation, processing issue, and protected resume URL. |
| `POST /api/scan` | Starts a background scan. HTTP 202 includes the run ID and a `Location` to poll. An overlapping request receives HTTP 409 with the active run ID. |
| `GET /api/scan/status?run_id=<id>` | Returns `running`, `completed`, `completed_with_issues`, `failed`, or `busy` for the specified run. Omit the ID to get the latest run or `idle`. |
| `GET /api/export` | Downloads the workbook as an attachment. |
| `GET /api/resumes/<id>` | Downloads the original resume as an attachment. |

Run Flask as a single process for this milestone. Recent scan IDs are held in memory and expire on restart, while application checkpoints persist. The JSON file lock also prevents another process from writing during a scan. The server command above is for local development. Use private HTTPS access and a production WSGI server for real applicant data.

## Schedule daily scans in n8n

1. Start Flask with an authorized local bundle and a private API token. Import `workflows/jobinja-daily-scan.json` into n8n.
2. Set **Settings → apiBaseUrl** to the Flask URL reachable from n8n. The default loopback URL works when both processes share the host network. In separate containers, use the Flask service address on their private network.
3. Create an n8n **Header Auth** credential. Set the header name to `Authorization` and the value to `Bearer <JOBINJA_API_TOKEN>`. Apply that credential to **Start Scan** and **Read Scan Status**.
4. To email HR, configure **Notify HR via SMTP** with an approved SMTP credential, sender, and recipient, then enable that node. The message includes run status, ID, and issue count.
5. Execute **Manual Test** with a synthetic bundle and inspect **Outcome**. When the run and delivery settings are verified, publish the workflow to schedule it daily at 09:00 in `Asia/Tehran`.

The workflow polls the exact Flask run ID, including an active ID returned with HTTP 409. It checks every five seconds for up to 60 polls and flags failures, timeouts, and runs with issues in n8n. Flask owns application processing and deduplication. Keep the token and SMTP credentials in n8n's credential store.

## Run tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests use synthetic documents and mock provider responses. They require no API key.

### Optional release verification

Install the verification tools in the project virtual environment. Node.js is needed for the JavaScript check. For browser tests, use system Chromium or install the Playwright-managed browser.

```sh
python -m pip install -r requirements-verification.txt
python -m pip check
python -m coverage run --source=jobinja -m pytest -q
python -m coverage report -m
node --check jobinja/static/dashboard.js
python -m playwright install chromium
PYTHONPATH=. python tests/browser_resume_availability.py
PYTHONPATH=. python tests/run_release_acceptance.py
PYTHONPATH=. python tests/browser_employer_fixture.py -v
```

With a system Chromium already installed, omit the Playwright browser download. Pass `--chromium /usr/bin/chromium` to the dashboard and release harnesses. Set `JOBINJA_TEST_CHROMIUM=/usr/bin/chromium` for the employer fixture. The release harness runs the real Flask backend on loopback with synthetic bundles and a deterministic provider. It checks recovery, JSON and Excel, and the dashboard at desktop, tablet, and mobile widths. It removes its temporary data and shuts down its test services.

The audit tested n8n 2.50.7 on loopback with synthetic data. npm reported critical and high-severity dependency findings for that installation. For regular use or deployment, select an approved n8n build and verify its dependencies before publication.

For the isolated n8n replay, use Node.js 24 and a temporary directory, or pass the absolute path to an existing n8n 2.50.7 executable:

```sh
n8n_verify=$(mktemp -d)
npm install --prefix "$n8n_verify" --no-audit --no-fund n8n@2.50.7
PYTHONPATH=. python tests/run_release_acceptance.py --chromium /usr/bin/chromium \
  --n8n "$n8n_verify/node_modules/.bin/n8n"
```

With the Playwright-managed browser, omit the `--chromium` option in that command. The harness imports the workflow with synthetic credentials, tests real local execution, and uses a loopback SMTP sink. Workflow execution and email stay on loopback during this check.

## Milestones

- [M0 discovery](docs/development/M0_PROJECT_DISCOVERY.md)
- [M1 resume processing](docs/development/M1_RESUME_PROCESSING.md)
- [M2 AI evaluation](docs/development/M2_AI_EVALUATION.md)
- [M3 JSON storage](docs/development/M3_JSON_STORAGE.md)
- [M4 Excel reporting](docs/development/M4_EXCEL_REPORTING.md)
- [M5 collection and full verification](docs/development/M5_JOBINJA_INTEGRATION_REPORT.md)
- [M6 Flask API](docs/development/M6_FLASK_BACKEND.md)
- [M7 dashboard](docs/development/M7_FRONTEND_DASHBOARD.md)
- [M8 n8n automation](docs/development/M8_N8N_AUTOMATION.md)
- [M9 final integration](docs/development/M9_FINAL_INTEGRATION.md)
- [M10 full verification report](docs/development/M10_FULL_VERIFICATION.md)
- [M11 recovery and regression report](docs/development/M11_FINDINGS_RESOLUTION_AND_REGRESSION.md)
- [M12 Excel availability and regression report](docs/development/M12_EXCEL_RESUME_AVAILABILITY_AND_REGRESSION.md)
- [Final release readiness audit](docs/FINAL_RELEASE_READINESS_AUDIT.md)
- [Native employer collection and live acceptance status](docs/development/NATIVE_EMPLOYER_COLLECTION.md)
- [Roadmap](docs/ROADMAP.md)
