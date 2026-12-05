from pathlib import Path
from urllib.parse import unquote

from openpyxl import load_workbook
import pytest

from jobinja.demo import run_demo
from jobinja.reporting import export_report
from jobinja.storage import Application, ApplicationRecord, Checkpoint, JsonApplicationStore


def _record(path: str) -> ApplicationRecord:
    return ApplicationRecord(
        application=Application(
            source="fixture", job_id="sample", application_id="one",
            candidate_name="=1+1", job_title="کارشناس داده", job_description="Synthetic",
        ),
        checkpoint=Checkpoint.DOWNLOADED,
        resume_path=path,
    )


def test_export_preserves_persian_and_literal_excel_text(tmp_path):
    root = tmp_path / "resumes"
    root.mkdir()
    original = root / "نمونه #1.pdf"
    original.touch()
    output = export_report([_record(original.name)], tmp_path / "report.xlsx", resume_root=root)

    workbook = load_workbook(output)
    try:
        sheet = workbook.active
        assert sheet.sheet_view.rightToLeft
        assert sheet.freeze_panes == "A2"
        assert sheet.auto_filter.ref == "A1:I2"
        assert sheet["A1"].value == "نام متقاضی"
        assert sheet["A2"].value == "=1+1"
        assert sheet["A2"].data_type == "s"
        assert sheet["B2"].value == "کارشناس داده"
        assert sheet["E2"].value is None
        link = sheet["C2"].hyperlink.target
        assert not Path(link).is_absolute()
        assert "%23" in link
        assert (output.parent / unquote(link)).resolve() == original
    finally:
        workbook.close()


def test_failed_export_preserves_previous_workbook_and_can_be_retried(tmp_path):
    output = tmp_path / "report.xlsx"
    export_report([], output, resume_root=tmp_path)
    previous = output.read_bytes()
    record = _record("missing.pdf")

    with pytest.raises(FileNotFoundError):
        export_report([record], output, resume_root=tmp_path)

    assert output.read_bytes() == previous
    (tmp_path / "missing.pdf").touch()
    export_report([record], output, resume_root=tmp_path)

    workbook = load_workbook(output)
    try:
        assert workbook.active.max_row == 2
    finally:
        workbook.close()


def test_export_refuses_resume_paths_outside_root(tmp_path):
    root = tmp_path / "resumes"
    root.mkdir()
    (tmp_path / "outside.pdf").touch()

    with pytest.raises(ValueError, match="inside"):
        export_report([_record("../outside.pdf")], tmp_path / "report.xlsx", resume_root=root)


def test_demo_is_repeatable_and_exports_two_original_resumes(tmp_path):
    store = JsonApplicationStore(tmp_path / "demo-applications.json")

    for _ in range(2):
        report = run_demo(tmp_path)
        records = store.records()
        assert len(records) == 2
        assert all(record.checkpoint == Checkpoint.EXPORTED for record in records)
        workbook = load_workbook(report)
        try:
            sheet = workbook.active
            assert sheet.max_row == 3
            assert sheet["D2"].value.startswith("متقاضی")
            assert sheet["E2"].value == 100
            assert sheet["I2"].value == "صادرشده"
            assert len(sheet.conditional_formatting) == 1
            targets = [
                report.parent / unquote(sheet[f"C{row}"].hyperlink.target)
                for row in (2, 3)
            ]
            assert {target.suffix for target in targets} == {".pdf", ".docx"}
            assert all(target.is_file() for target in targets)
        finally:
            workbook.close()
