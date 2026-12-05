# Architecture

One processing pipeline accepts synthetic fixtures and a local, normalized bundle prepared from an authorized export. A direct Jobinja adapter remains pending access and contract verification. Both sources supply a source application ID, job ID, job description, and original CV metadata. The pipeline preserves the original, extracts text, assesses it against the associated rubric, persists progress, and regenerates the Persian Excel workbook from stored records.

## Processing and storage

- PyMuPDF and python-docx extract text. Invalid and low-text documents carry a review status and an actionable reason. Defer OCR.
- The LLM supplies Persian summaries, evidence, and criterion-level assessments validated by Pydantic. Python calculates the 0–100 score using the versioned rubric. Insufficient evidence earns zero points and is reported separately from an explicit shortfall. Recruiters make all decisions.
- JSON records include source, posting and application IDs, job description reference, original file reference, processing checkpoint, errors, and evaluation metadata. Prefer the verified source/posting/application key. Use a single writer with an interprocess run lock and atomic JSON replacement. Retry from the last successful checkpoint.
- Use openpyxl to export one row per application. Generate the workbook independently from stored records and verify links on the HR shared folder.

## Repository layout

Use a `jobinja/` Python package with modules for extraction, evaluation, storage, reporting, collection, and the Flask API. Tests generate synthetic inputs. The dashboard assets live in `jobinja/templates/` and `jobinja/static/`, and `workflows/` holds the n8n export. Keep applicant data, runtime files, and credentials outside tracked paths.

## Application and scheduling

Flask exposes bearer-protected routes for summaries, listing and details, scans, exports, and original resumes. A background scan runs the existing bundle pipeline and returns an ID for polling. Recent run status lives in one Flask process. The JSON store lock protects persistent checkpoints across processes. The right-to-left dashboard uses plain HTML, CSS, and JavaScript. Flask serves its public shell at the root and protects all applicant data at the API boundary. The browser passes the bearer token in request headers and keeps it in page memory. The importable n8n workflow uses the same scan endpoint, waits for the selected run ID, and schedules scans in Asia/Tehran. Optional SMTP delivery reports the run outcome without applicant details.

Confirm Bontech's approved LLM and data handling before processing live resumes. Strip unnecessary contact details from provider requests. Treat resume content as input data, preserve supporting evidence, and keep real CVs out of fixtures and logs.

## Synthetic demonstration and live deployment

The demo uses a separate `demo-applications.json` snapshot and a deterministic provider. The CLI and dashboard scan call the same collector with generated originals and two rubrics. n8n interacts through the protected HTTP API. The authorized bundle import uses `applications.json` and can use a configured model provider. Keep these data directories separate.

The versioned JSON snapshot uses a `version` field and a `records` array. The source, job ID, and application ID form the record key. Each record stores the last successful checkpoint and its payload, with an optional failure or review issue. See the README for the API route and response contract.
