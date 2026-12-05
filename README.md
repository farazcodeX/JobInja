# JobInja

Bontech's resume review assistant will collect applications, prepare Persian evaluations, and generate an Excel workbook for HR. M5 adds local collection from a normalized Jobinja bundle. Live employer-panel collection is pending access verification.

## Install

Use Python 3.12 and run these commands from the repository root.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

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

Regenerate just the workbook from a saved snapshot without rerunning extraction or evaluation:

```python
from jobinja.reporting import export_report
from jobinja.storage import JsonApplicationStore

records = JsonApplicationStore("data/demo/demo-applications.json").records()
export_report(records, "data/demo/report.xlsx", resume_root="data/demo/resumes")
```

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

## Run tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests use synthetic documents and mock provider responses. They require no API key.

## Milestones

- [M0 discovery](docs/development/M0_PROJECT_DISCOVERY.md)
- [M1 resume processing](docs/development/M1_RESUME_PROCESSING.md)
- [M2 AI evaluation](docs/development/M2_AI_EVALUATION.md)
- [M3 JSON storage](docs/development/M3_JSON_STORAGE.md)
- [M4 Excel reporting](docs/development/M4_EXCEL_REPORTING.md)
- [M5 collection and full verification](docs/development/M5_JOBINJA_INTEGRATION_REPORT.md)
- [Roadmap](docs/ROADMAP.md)
