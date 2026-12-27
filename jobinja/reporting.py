"""Generate the Persian Excel report from a saved application snapshot."""

from collections.abc import Iterable
import os
from io import BytesIO
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import quote

from openpyxl import Workbook
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from jobinja.resume import resolve_archived_resume
from jobinja.storage import ApplicationRecord, Checkpoint


_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

_HEADERS = (
    "نام متقاضی", "عنوان شغل", "فایل رزومه", "خلاصه", "امتیاز",
    "دلیل امتیاز", "اطلاعات نامشخص", "تاریخ درخواست", "وضعیت پردازش",
    "وضعیت ارزیابی", "دلیل وضعیت ارزیابی", "شناسه آگهی", "شناسه درخواست", "کارفرما",
    "نقاط قوت مستند", "موارد نیازمند بهبود",
)
_WIDTHS = (24, 28, 18, 54, 12, 48, 30, 26, 22, 24, 56, 32, 32, 30, 48, 48)
_STATUS_FA = {
    "discovered": "ثبت‌شده",
    "downloaded": "دانلودشده",
    "extracted": "متن استخراج شد",
    "evaluated": "ارزیابی‌شده",
    "exported": "صادرشده",
    "needs_review": "نیازمند بازبینی",
    "failed": "پردازش ناموفق",
}

_EVALUATION_FA = {
    "completed": "ارزیابی کامل",
    "pending": "در انتظار ارزیابی",
    "failed": "ارزیابی ناموفق",
    "blocked": "نیازمند تنظیمات",
}


def _resume_link(resume_path: str | None, resume_root: Path, workbook_dir: Path) -> str | None:
    target = resolve_archived_resume(resume_root, resume_path)
    if target is None:
        return None
    relative = Path(os.path.relpath(target, workbook_dir)).as_posix()
    return quote(relative, safe="/")


def _append_literal_row(sheet: Worksheet, values) -> None:
    sheet.append(_INVALID_XML.sub("", value) if isinstance(value, str) else value for value in values)
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            # Force literal string cell type even for formula-like or multiline text.
            cell.data_type = "s"
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def export_hr_workload(rows, metrics) -> BytesIO:
    """Scope-limited workload workbook: no CV/notes/names, paths or secret material."""
    workbook = Workbook()
    summary = workbook.active
    summary.title = "وضعیت بررسی"
    _append_literal_row(summary, ("شاخص", "مقدار"))
    for key, value in metrics.items():
        if isinstance(value, (int,str)):
            _append_literal_row(summary,(key,value))
    stages = workbook.create_sheet("مراحل")
    _append_literal_row(stages,("مرحله","تعداد"))
    for key,value in metrics["stage_counts"].items():
        _append_literal_row(stages,(key,value))
    activity = workbook.create_sheet("فعالیت")
    _append_literal_row(activity,("روز UTC","تعداد فعالیت"))
    for day,count in metrics["activity_by_day"].items():
        _append_literal_row(activity,(day,count))
    queue = workbook.create_sheet("صف بررسی")
    _append_literal_row(queue,("شناسه درخواست","شناسه موقعیت","عنوان موقعیت","مرحله","تاریخ درخواست",
                               "سابقه انتظار (روز)","وضعیت تأیید","امتیاز معتبر","تعداد یادداشت"))
    for row in rows:
        _append_literal_row(queue,tuple(row.get(key) for key in ("id","posting_id","job_title","review_stage",
            "applied_at","age_days","approval_state","score","note_count")))
    for sheet in workbook:
        sheet.sheet_view.rightToLeft = True
        sheet.freeze_panes = "A2"
        for cell in sheet[1]:
            cell.font = Font(bold=True,color="FFFFFF")
            cell.fill = PatternFill(fill_type="solid",fgColor="40369F")
        for column in range(1,sheet.max_column+1):
            sheet.column_dimensions[get_column_letter(column)].width = 28
        sheet.auto_filter.ref = sheet.dimensions
    stream = BytesIO()
    try:
        workbook.save(stream)
    finally:
        workbook.close()
    stream.seek(0)
    return stream


def _add_row(
    sheet: Worksheet, row_number: int, record: ApplicationRecord, resume_root: Path, workbook_dir: Path
) -> None:
    application = record.application
    evaluation = record.current_evaluation
    missing_info = None
    if evaluation and evaluation.missing_criterion_ids:
        labels = {c.criterion_id: c.requirement for c in evaluation.criteria}
        missing_info = "، ".join(labels.get(k) or k for k in evaluation.missing_criterion_ids)
    status = record.status
    if status == Checkpoint.EVALUATED.value:
        status = Checkpoint.EXPORTED.value
    link = _resume_link(record.resume_path, resume_root, workbook_dir)
    def evidence_text(items):
        return "\n".join(f"{item.requirement or item.criterion_id}: {item.evidence}" for item in items) or None

    values = (
        application.candidate_name,
        application.job_title,
        "باز کردن رزومه" if link else "فایل رزومه در دسترس نیست",
        evaluation.summary_fa if evaluation else None,
        evaluation.score if evaluation else None,
        evaluation.score_reason_fa if evaluation else None,
        missing_info,
        application.applied_at.isoformat() if application.applied_at else None,
        _STATUS_FA[status],
        _EVALUATION_FA[record.evaluation_status],
        record.evaluation_reason, application.job_id, application.application_id, application.employer_id,
        evidence_text(evaluation.strengths) if evaluation else None,
        evidence_text(evaluation.weaknesses) if evaluation else None,
    )
    _append_literal_row(sheet, values)

    if link:
        cell = sheet.cell(row_number, 3)
        cell.hyperlink = link
        cell.style = "Hyperlink"


def export_report(
    records: Iterable[ApplicationRecord], output_path: str | Path, *, resume_root: str | Path
) -> Path:
    """Replace an XLSX report after all rows and resume links are ready."""
    output = Path(os.path.abspath(os.fspath(output_path)))
    cursor = Path(output.anchor)
    for part in output.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink() or cursor.is_junction():
            raise ValueError("The report destination must not contain redirected path components.")
    if output.suffix.lower() != ".xlsx":
        raise ValueError("The report path must use the .xlsx extension.")
    root = Path(resume_root)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "درخواست‌ها"
    sheet.sheet_view.rightToLeft = True
    sheet.append(_HEADERS)
    sheet.freeze_panes = "A2"
    for column, width in enumerate(_WIDTHS, start=1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(fill_type="solid", fgColor="25445F")
        cell.alignment = Alignment(horizontal="center")

    for row_number, record in enumerate(records, start=2):
        _add_row(sheet, row_number, record, root, output.parent)
    sheet.auto_filter.ref = sheet.dimensions
    if sheet.max_row > 1:
        sheet.conditional_formatting.add(
            f"E2:E{sheet.max_row}",
            ColorScaleRule(start_type="num", start_value=0, start_color="F8D7DA",
                           end_type="num", end_value=100, end_color="CDEBD6"),
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    cursor = Path(output.anchor)
    for part in output.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink() or cursor.is_junction():
            raise ValueError("The report destination changed to a redirected path.")
    with NamedTemporaryFile(dir=output.parent, suffix=".xlsx", delete=False) as temp:
        temp_path = Path(temp.name)
    try:
        workbook.save(temp_path)
        os.replace(temp_path, output)
    finally:
        workbook.close()
        temp_path.unlink(missing_ok=True)
    return output


def export_cv_csv(records: Iterable[ApplicationRecord], directory: Path) -> Path:
    """Replace the private snapshot atomically, including multiline CV text."""
    import csv

    def safe(value):
        text = _INVALID_XML.sub("", str(value or ""))
        # Formula prefixes remain unsafe after leading whitespace/control characters.
        significant = re.sub(r"^[\s\ufeff]+", "", text)
        return "'" + text if significant.startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")) else text

    output = directory / "applications.csv"
    with NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="",
                            dir=directory, delete=False) as stream:
        temp = Path(stream.name)
    try:
        with temp.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
            writer.writerow(["job_id", "application_id", "candidate", "job_title",
                             "original_file", "status", "resume_text"])
            for record in records:
                app = record.application
                path = resolve_archived_resume(directory / "resumes", record.resume_path)
                writer.writerow(map(safe, [
                    app.job_id, app.application_id, app.candidate_name, app.job_title,
                    os.path.relpath(path, directory) if path else "",
                    record.status if path else "missing_file", record.extracted_text,
                ]))
        os.replace(temp, output)
    finally:
        temp.unlink(missing_ok=True)
    return output
