# M6 Flask API

M6 exposes dashboard statistics, applicant listing and detail, scans, and protected downloads for PDF/DOCX resumes and the Excel workbook. The API reads the existing JSON store and runs the M5 bundle pipeline.

## Implementation and decisions

- `jobinja/api.py` provides a Flask app factory. All routes require a configured bearer token. Responses are marked no-store. Resume downloads resolve under the configured resume folder, and the workbook route serves the configured artifact. Applicant responses omit extracted text and filesystem paths.
- `jobinja/scans.py` tracks recent attempts by run ID and rejects overlapping scans in one Flask process. The existing JSON lock handles contention with another writer. Run outcomes distinguish successful scans, application issues, busy storage, and failed scans.
- `requirements.txt` adds Flask. `tests/test_api.py` covers routing, authorization, downloads, scan behavior, and error responses. README documents local startup and the endpoint contract. Architecture and roadmap records were updated.

## Verification

Ran `python -m pip check` and `python -m pytest -q`. Dependency checks passed and all 60 tests passed, including 15 API cases. API tests covered authentication on every route, dashboard and detail results, overlapping scans, retry and repeat behavior, worker failure, a competing store writer, workbook and PDF/DOCX downloads, and resume path containment.

Started Flask on loopback with a synthetic bundle and verified HTTP 401 for anonymous access, HTTP 202 for a scan, successful polling by run ID, applicant detail, and PDF and XLSX downloads. Stopped the server after verification.

## Limitations and handoff

The API uses one configured token and keeps up to 100 run records in process memory. Application checkpoints persist across restarts. Scan inputs are local manifests. Direct Jobinja access and live provider calls remain unverified. The dashboard is M7 scope.

Branch `feat/m6-flask-backend` starts from `f22a24f`, the merge of M5 into main. The closure report records the final SHA and remote verification.
