# JobInja

JobInja turns authorized employer CVs into a reviewable hiring worklist. It archives the original files, extracts text, evaluates evidence against a job rubric, and exposes the results in a protected Persian dashboard and an Excel workbook.

![JobInja dashboard with synthetic applications](docs/evidence/live-dashboard.png)

## Run the demo

Use Python 3.12 or later. These shell commands start the local dashboard with synthetic applications and no external model calls.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export JOBINJA_API_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
python -m jobinja.demo --serve --output-dir data/demo
```

Open [the dashboard](http://127.0.0.1:3000), enter the value of `JOBINJA_API_TOKEN` from your shell, and select the scan button. The dashboard shows the latest processing status, application counts, job and status filters, evaluation evidence, and downloads for the workbook and original CVs.

## Use real inputs

| Mode | Setup |
| --- | --- |
| Authorized files | Set `JOBINJA_MANIFEST` to a [manifest](docs/IMPORT_MANIFEST.md) with stable posting and application IDs, the approved rubric, and relative résumé paths. |
| Employer portal | Install `requirements-browser.txt`, then follow the [browser runner guide](docs/development/JOBINJA_BROWSER_RUNNER.md) for Chromium, an authorized browser profile, and a verified employer navigation contract. |

Set `JOBINJA_DATA_DIR` to a private output directory and keep the API token out of Git. The [environment template](.env.example) lists provider and storage settings. Enable a model only after approval for candidate data. Without a configured provider or approved rubric, the scan preserves the CV and extracted text, leaves its score blank, and reports a partial outcome with the reason. An optional `JOBINJA_HR_SHARE` must point to an existing authorized folder and applies to either intake method. Without it, the workbook and originals stay private.

```bash
python -m flask --app jobinja.api:create_app run --host 127.0.0.1 --port 3000
```

### JobInja CAPTCHA and verification

JobInja can challenge an automated employer session or require sign-in again. A challenge can appear while opening a posting, applicant page, or original CV. When the agent recognizes a verification page, the scan reports `verification_required` and preserves saved checkpoints. An ordinary download denial is reported separately. An authorized operator must complete verification in the normal browser associated with the configured employer profile, then start a new scan. For a run that cannot proceed through the portal, use the authorized manifest input. The [browser runner guide](docs/development/JOBINJA_BROWSER_RUNNER.md) covers the profile and navigation contract.

## n8n

Import [the workflow](workflows/jobinja-daily-scan.json), set its blank API base URL to the authorized Flask origin reachable by n8n, and assign the same Header Auth credential to both HTTP nodes. Use the header `Authorization` with the value `Bearer <JOBINJA_API_TOKEN>`. The workflow polls the persisted run ID through completion, partial processing, verification, or failure. If a request times out, check the execution's run ID or the dashboard for the latest status. Run the manual trigger against a controlled sample before publishing the 09:00 Asia/Tehran schedule.

## Verified pilot

The employer-browser pilot collected 15 real PDFs from one posting. Two local n8n executions finished with zero reported issues, the same 15 application keys, and 15 valid workbook links. Scores came from temporary local keyword rules. Production scheduling and live Gemini scoring still require sign-off.

- [Engineering report and dashboard evidence](docs/evidence/README.md)
- [Deployment handoff](docs/PRODUCTION_HANDOFF.md)
- [Architecture](docs/ARCHITECTURE.md)

## Tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Run the scheduled acceptance rehearsal with the verification requirements, Chromium, and an isolated n8n 2.50.7 installation.

```bash
python -m pip install -r requirements-verification.txt
PYTHONPATH=. python tests/run_scheduled_acceptance.py --chromium /path/to/chromium --n8n /path/to/n8n
```

The rehearsal checks the configured 09:00 Asia/Tehran cron, then fires a near-term schedule on a temporary workflow copy. It exercises the real Gemini adapter with a fixture response, compares evidence and weighted scores with synthetic original CVs, and verifies authorized browser downloads of the workbook and both CVs. It requires no live credentials.

For a separate live Gemini probe, inject `GEMINI_API_KEY` and `JOBINJA_GEMINI_MODEL` through the test environment and run:

```bash
JOBINJA_TEST_LIVE_GEMINI=1 python -m pytest -q tests/test_gemini.py -k test_live
```

The probe sends one generated Persian CV to Gemini. Production sign-off requires a review against HR-approved rubrics and the associated authorized originals, followed by observation of the first **09:00 Asia/Tehran** run on the production n8n instance. Match its workflow execution to the Flask run ID and verify authorized reviewer access to the private dashboard, Excel workbook, and original CVs. Record IDs and outcomes without including applicant data. [Deployment handoff and release checks](docs/PRODUCTION_HANDOFF.md#reproduction)
