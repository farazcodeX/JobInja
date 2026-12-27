from pathlib import Path
from urllib.parse import unquote

from openpyxl import Workbook, load_workbook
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
        assert sheet.auto_filter.ref == "A1:P2"
        assert tuple(cell.value for cell in sheet[1]) == (
            "نام متقاضی", "عنوان شغل", "فایل رزومه", "خلاصه", "امتیاز",
            "دلیل امتیاز", "اطلاعات نامشخص", "تاریخ درخواست", "وضعیت پردازش",
            "وضعیت ارزیابی", "دلیل وضعیت ارزیابی", "شناسه آگهی", "شناسه درخواست", "کارفرما",
            "نقاط قوت مستند", "موارد نیازمند بهبود",
        )
        assert sheet["A2"].value == "=1+1"
        assert sheet["A2"].data_type == "s"
        assert sheet["B2"].value == "کارشناس داده"
        assert sheet["E2"].value is None
        assert sheet["J2"].value == "در انتظار ارزیابی"
        link = sheet["C2"].hyperlink.target
        assert not Path(link).is_absolute()
        assert "%23" in link
        assert (output.parent / unquote(link)).resolve() == original
    finally:
        workbook.close()


@pytest.mark.parametrize("failure_stage", ["save", "replace"])
def test_failed_export_preserves_previous_workbook_and_can_be_retried(
    tmp_path, monkeypatch, failure_stage
):
    output = tmp_path / "report.xlsx"
    export_report([], output, resume_root=tmp_path)
    previous = output.read_bytes()
    record = _record("sample.pdf")
    (tmp_path / "sample.pdf").touch()

    def fail_save(workbook, path):
        path.write_bytes(b"partial workbook")
        raise OSError("simulated write failure")

    def fail_replace(source, destination):
        assert source.is_file()
        raise OSError("simulated write failure")

    with monkeypatch.context() as patch:
        if failure_stage == "save":
            patch.setattr(Workbook, "save", fail_save)
        else:
            patch.setattr("jobinja.reporting.os.replace", fail_replace)
        with pytest.raises(OSError, match="simulated write failure"):
            export_report([record], output, resume_root=tmp_path)

    assert output.read_bytes() == previous
    assert set(tmp_path.iterdir()) == {output, tmp_path / "sample.pdf"}
    export_report([record], output, resume_root=tmp_path)
    workbook = load_workbook(output)
    try:
        assert workbook.active.max_row == 2
        assert workbook.active["C2"].hyperlink.target == "sample.pdf"
    finally:
        workbook.close()


@pytest.mark.parametrize("path_kind", [
    "absolute-in-root", "absolute-outside", "windows-absolute", "traversal", "external-symlink",
    "symlink-loop", "directory", "invalid-name",
])
def test_export_refuses_unsafe_resume_links_without_dropping_rows(tmp_path, path_kind):
    root = tmp_path / "resumes"
    root.mkdir()
    outside = tmp_path / "outside.pdf"
    inside = root / "inside.pdf"
    outside.touch()
    inside.touch()
    (root / "outside-link.pdf").symlink_to(outside)
    (root / "loop.pdf").symlink_to("loop.pdf")
    (root / "directory.pdf").mkdir()
    resume_path = {
        "absolute-in-root": str(inside),
        "absolute-outside": str(outside),
        "windows-absolute": r"C:\archive\inside.pdf",
        "traversal": "../outside.pdf",
        "external-symlink": "outside-link.pdf",
        "symlink-loop": "loop.pdf",
        "directory": "directory.pdf",
        "invalid-name": "invalid\x00.pdf",
    }[path_kind]

    output = export_report([_record(resume_path)], tmp_path / "report.xlsx", resume_root=root)
    workbook = load_workbook(output)
    try:
        sheet = workbook.active
        assert sheet.max_row == 2 and sheet["B2"].value == "کارشناس داده"
        assert sheet["C2"].value == "فایل رزومه در دسترس نیست"
        assert sheet["C2"].hyperlink is None
        assert str(tmp_path) not in str(list(sheet.values))
    finally:
        workbook.close()


def test_demo_is_repeatable_and_exports_two_original_resumes(tmp_path):
    tmp_path = tmp_path / "private-demo"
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


@pytest.mark.parametrize("suffix", [".pdf", ".docx"])
def test_missing_resume_keeps_row_and_restoring_it_restores_link(tmp_path, suffix):
    record = _record(f"نمونه #1{suffix}")
    original = tmp_path / record.resume_path
    output = tmp_path / "report.xlsx"

    for available in (False, True):
        if available:
            original.touch()
        export_report([record], output, resume_root=tmp_path)
        workbook = load_workbook(output)
        try:
            sheet = workbook.active
            assert sheet.max_row == 2
            assert sheet["A2"].value == record.application.candidate_name
            assert sheet["I2"].value == "دانلودشده"
            cell = sheet["C2"]
            if available:
                assert cell.value == "باز کردن رزومه"
                target = cell.hyperlink.target
                assert "%23" in target and "%20" in target
                assert not Path(target).is_absolute()
                assert output.parent / unquote(target) == original
            else:
                assert cell.value == "فایل رزومه در دسترس نیست"
                assert cell.hyperlink is None
        finally:
            workbook.close()


@pytest.mark.parametrize("resume_path", [None, ""])
def test_unset_resume_path_keeps_application_without_link(tmp_path, resume_path):
    record = ApplicationRecord(application=_record("sample.pdf").application)
    record = record.model_copy(update={"resume_path": resume_path})
    output = export_report([record], tmp_path / "report.xlsx", resume_root=tmp_path)
    workbook = load_workbook(output)
    try:
        assert workbook.active.max_row == 2
        assert workbook.active["C2"].value == "فایل رزومه در دسترس نیست"
        assert workbook.active["C2"].hyperlink is None
    finally:
        workbook.close()


def test_unreadable_archived_file_is_not_linked(tmp_path, monkeypatch):
    original = tmp_path / "unreadable.pdf"
    original.touch()
    monkeypatch.setattr("jobinja.resume.os.access", lambda filename, mode: False)
    output = export_report([_record(original.name)], tmp_path / "report.xlsx", resume_root=tmp_path)
    workbook = load_workbook(output)
    try:
        assert workbook.active["C2"].value == "فایل رزومه در دسترس نیست"
        assert workbook.active["C2"].hyperlink is None
    finally:
        workbook.close()


@pytest.mark.parametrize("missing_count", [1, 2])
def test_collection_report_preserves_evaluations_with_unavailable_archives(tmp_path, missing_count):
    tmp_path = tmp_path / "private-demo"
    report = run_demo(tmp_path)
    store = JsonApplicationStore(tmp_path / "demo-applications.json")
    records = store.records()
    before = store.path.read_bytes()
    originals = [tmp_path / "resumes" / record.resume_path for record in records]
    saved = {path: path.read_bytes() for path in originals[:missing_count]}
    baseline = load_workbook(report)
    try:
        baseline_rows = list(baseline.active.values)
    finally:
        baseline.close()

    for path in saved:
        path.unlink()
    for restored in (False, True):
        if restored:
            for path, content in saved.items():
                path.write_bytes(content)
        run_demo(tmp_path)
        assert store.path.read_bytes() == before
        assert store.records() == records
        workbook = load_workbook(report)
        try:
            sheet = workbook.active
            current_rows = list(sheet.values)
            assert len(current_rows) == 3 and current_rows[0] == baseline_rows[0]
            assert sheet.sheet_view.rightToLeft and sheet.freeze_panes == "A2"
            assert sheet.auto_filter.ref == "A1:P3"
            rules, = sheet.conditional_formatting
            assert str(rules.sqref) == "E2:E3"
            for index, original in enumerate(originals, start=2):
                previous_row = baseline_rows[index - 1]
                row = current_rows[index - 1]
                assert row[:2] == previous_row[:2] and row[3:] == previous_row[3:]
                cell = sheet[f"C{index}"]
                if not restored and original in saved:
                    assert cell.value == "فایل رزومه در دسترس نیست"
                    assert cell.hyperlink is None
                else:
                    assert cell.value == "باز کردن رزومه"
                    assert report.parent / unquote(cell.hyperlink.target) == original
        finally:
            workbook.close()


def test_report_keeps_candidate_row_with_xml_control_characters(tmp_path):
    record = _record("missing.pdf")
    record = record.model_copy(update={
        "application": record.application.model_copy(update={"candidate_name": "=نام\x0b نمونه"}),
    })
    path = export_report([record], tmp_path / "report.xlsx", resume_root=tmp_path)
    workbook = load_workbook(path)
    try:
        assert workbook.active.max_row == 2
        cell = workbook.active["A2"]
        assert cell.value == "=نام نمونه"
        assert cell.data_type == "s"
    finally:
        workbook.close()


def test_report_export_refuses_symlinked_destination_and_parent(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "private.xlsx"
    target.write_bytes(b"synthetic existing file")
    output_link = tmp_path / "report.xlsx"
    parent_link = tmp_path / "reports"
    try:
        output_link.symlink_to(target)
        parent_link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation is unavailable on this platform.")

    record = _record("missing.pdf")
    with pytest.raises(ValueError, match="redirected path components"):
        export_report([record], output_link, resume_root=tmp_path)
    with pytest.raises(ValueError, match="redirected path components"):
        export_report([record], parent_link / "report.xlsx", resume_root=tmp_path)
    assert target.read_bytes() == b"synthetic existing file"


@pytest.mark.parametrize("value", ["=1+1", "+1+1", "-1+1", "@SUM(1,2)", "\ufeff =1+1",
                                   "\x01=1+1", "\n=1+1", "\tordinary"])
def test_csv_export_escapes_formula_and_control_prefixes(tmp_path, value):
    import csv
    from jobinja.reporting import export_cv_csv
    record = _record("sample.pdf")
    record = record.model_copy(update={"application": record.application.model_copy(update={"candidate_name": value})})
    path = export_cv_csv([record], tmp_path)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        row, = csv.DictReader(stream)
    assert row["candidate"].startswith("'")
    assert "\x01" not in row["candidate"]


def test_many_report_rows_preserve_literal_text_and_links(tmp_path):
    root = tmp_path / "resumes"
    root.mkdir()
    (root / "sample.pdf").touch()
    report = export_report([_record("sample.pdf")] * 101, tmp_path / "report.xlsx", resume_root=root)
    book = load_workbook(report)
    try:
        sheet = book.active
        assert sheet.max_row == 102
        for row in (2, 51, 102):
            assert sheet.cell(row, 1).data_type == "s"
            assert sheet.cell(row, 3).hyperlink.target == "resumes/sample.pdf"
        assert sheet.auto_filter.ref == "A1:P102"
    finally:
        book.close()
