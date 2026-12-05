# M1 Resume processing

M1 provides a reusable Python extractor for local PDF and DOCX resumes. The extractor reads PDF pages in order and DOCX body paragraphs and tables in document order. It normalizes whitespace and preserves Persian text and zero-width non-joiners.

## Implementation and decisions

- `jobinja/resume.py` returns text, an extraction status, and a reason when review or recovery is needed. The default cutoff is 40 alphanumeric characters and callers can override it. This is a text-volume check. Recruiters should review files flagged for sparse extraction.
- `requirements.txt` pins PyMuPDF and python-docx. `requirements-dev.txt` adds pytest.
- `tests/test_resume.py` generates synthetic sample documents in temporary directories. The README documents installation, extraction, test commands, and milestone status. The roadmap now requires a README update at every milestone.

## Acceptance checks

Ran `python -m pip install -r requirements-dev.txt` in a fresh Python 3.12 virtual environment, then `python -m pip check` and `python -m pytest -q`. Dependency checks passed and all 11 tests passed.

| Acceptance criterion | Result |
| --- | --- |
| Read supported documents | Passed for a multipage PDF and a Persian DOCX with a merged table cell. |
| Detect invalid files | Passed for malformed PDF and DOCX files, an unsupported format, a missing path, a zero-byte file, and a password-protected PDF. |
| Flag insufficient text | Passed for blank DOCX, blank PDF, and sparse PDF. The sparse PDF retains its partial text. |

## Limitations and handoff

OCR is deferred. PDF extraction depends on the text layer and PDF reading order. DOCX extraction covers body paragraphs and tables. Tests used generated data, so extraction quality on live Jobinja CVs remains unverified.

The branch is `feat/m1-resume-processing`, based on the merged M0 commit on `main` (`1f674b4`). The closure report records the final SHA and remote verification. After review, M2 can use the extraction result to build job-specific assessment against synthetic rubrics.
