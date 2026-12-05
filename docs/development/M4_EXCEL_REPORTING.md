# M4 Excel reporting

M4 generates a Persian Excel workbook from saved application records and provides a repeatable offline demo.

## Implementation and decisions

- `jobinja/reporting.py` generates a right-to-left workbook with one row per record, Persian headings and statuses, filters, a frozen header, score formatting, and relative links to original resumes. It displays the stored rubric criterion IDs when evidence is missing. External text is written as literal Excel text.
- The exporter checks that resume files exist within the configured resume folder. It builds the workbook before replacing the output. Regenerate a report from stored records independently of extraction and scoring.
- `jobinja/demo.py` generates a PDF and DOCX for two synthetic postings, processes them through extraction and deterministic evaluation, persists their checkpoints, and exports the report. Evaluated records advance to the exported checkpoint after the report is written.
- `requirements.txt` adds openpyxl. `tests/test_reporting.py` verifies the workbook and demo. The README documents both commands and the roadmap records M4.

## Acceptance checks

Ran `python -m pip check` and `python -m pytest -q`. Dependency checks passed and all 38 tests passed, including four M4 tests. The tests verified Persian text and layout, literal spreadsheet values, resume link targets, out-of-root path rejection, and regeneration after a failed export.

Ran `python -m jobinja.demo --output-dir <temporary directory>` twice. Reopened the workbook and confirmed it still had exactly two data rows and both resume links resolved to the generated originals.

## Limitations and handoff

The offline demo uses deterministic fixture responses and requires no Jobinja or model access. Hyperlinks were checked programmatically on local storage. Clicking through from the HR workbook client and its shared folder remains a deployment check.

Branch `feat/m4-excel-reporting` starts from `246b427`, the merge of M3 into main. The closure report records the final SHA and remote verification. M5 can connect an authorized source to this pipeline.
