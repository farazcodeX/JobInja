# Architecture

One processing pipeline accepts synthetic fixtures, local bundles prepared from authorized exports, and applications collected by the optional employer browser runner. Each source supplies an application ID, job ID, job description, and original CV metadata. The pipeline preserves the original, extracts text, persists progress, and regenerates the Persian Excel workbook. Sources with an approved evaluation provider can also assess the resume against the associated rubric.

## Processing and storage

- PyMuPDF and python-docx extract text. Invalid and low-text documents carry a review status and an actionable reason. Defer OCR.
- The LLM supplies Persian summaries, evidence, and criterion-level assessments validated by Pydantic. Python calculates the 0–100 score using the versioned rubric. Insufficient evidence earns zero points and is reported separately from an explicit shortfall. Recruiters make all decisions.
- JSON records include source, posting and application IDs, job description reference, original file reference, processing checkpoint, errors, and evaluation metadata. Key Jobinja applications by verified employer account, posting ID and application ID. Keep intake method as provenance. Use a single writer with an interprocess run lock and atomic JSON replacement. Retry from the last successful checkpoint.
- Use openpyxl to export one row per application. Generate the workbook independently from stored records and verify links on the HR shared folder.

## Repository layout

Use a `jobinja/` Python package with modules for extraction, evaluation, storage, reporting, collection, and the Flask API. Tests generate synthetic inputs. The dashboard assets live in `jobinja/templates/` and `jobinja/static/`, and `workflows/` holds the n8n export. Keep applicant data, runtime files, and credentials outside tracked paths.

## Employer browser collection

The [optional runner](development/JOBINJA_BROWSER_RUNNER.md) opens a dedicated local Chromium profile for an authorized operator. A supervised pilot captures one operator-selected download. Automated collection uses approved posting rubrics and an observed UI contract to verify a protected page, traverse listings, and download supported originals. The runner stores the browser session and applicant artifacts in private directories outside the repository. It uses local extraction and writes JSON and Excel without a model provider. The browser flow has been tested on loopback with synthetic data. Live Jobinja access and the vendor's UI contract still need verification.

## Application and scheduling

Flask exposes bearer-protected routes for summaries, listing and details, scans, exports, and original resumes. A background scan runs the existing bundle pipeline and returns an ID for polling. A separate JSON history persists recent run IDs, outcomes, and operator actions. Interprocess locks protect both the background worker and application checkpoints. After an interrupted worker exits, a new attempt resumes the same saved application records. The right-to-left dashboard uses plain HTML, CSS, and JavaScript. Flask serves its public shell at the root and protects all applicant data at the API boundary. The browser passes the bearer token in request headers and keeps it in page memory. The importable n8n workflow uses the same scan endpoint, waits for the selected run ID, and schedules scans in Asia/Tehran. Optional SMTP delivery reports the run outcome without applicant details.

Confirm Bontech's approved LLM and data handling before processing live resumes. Strip unnecessary contact details from provider requests. Treat resume content as input data, preserve supporting evidence, and keep real CVs out of fixtures and logs.

## Synthetic demonstration and live deployment

The demo uses a separate `demo-applications.json` snapshot and a deterministic provider. The CLI and dashboard scan call the same collector with generated originals and two rubrics. n8n interacts through the protected HTTP API. The authorized bundle import uses `applications.json` and can use a configured model provider. Keep synthetic demo and supervised pilot data separate from operational records. For one authorized employer, browser and manifest intake can share a store and reconcile via the same stable employer, posting and application IDs.

The versioned JSON snapshot uses a `version` field and a `records` array. The source, job ID, and application ID form the record key. Each record stores the last successful checkpoint and its payload, with an optional failure or review issue. See the README for the API route and response contract.
