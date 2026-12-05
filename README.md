# JobInja

Bontech's resume review assistant will collect applications, prepare Persian evaluations, and generate an Excel workbook for HR. The current milestone, M1, provides local text extraction for PDF and DOCX resumes.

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

## Run tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests generate synthetic documents in temporary directories.

## Milestones

- [M0 discovery](docs/development/M0_PROJECT_DISCOVERY.md)
- [M1 resume processing](docs/development/M1_RESUME_PROCESSING.md)
- [Roadmap](docs/ROADMAP.md)
