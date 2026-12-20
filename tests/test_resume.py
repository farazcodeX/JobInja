from docx import Document
import pymupdf
import pytest

from jobinja.resume import ExtractionStatus, extract_resume


def test_pdf_extracts_all_pages(tmp_path):
    path = tmp_path / "synthetic.PDF"
    experiences = [
        "Built automated Python reports for a synthetic project.",
        "Tested data pipelines and documented the release process.",
    ]
    with pymupdf.open() as document:
        for experience in experiences:
            document.new_page().insert_text((72, 72), experience)
        document.save(path)

    result = extract_resume(path)

    assert result.status == ExtractionStatus.EXTRACTED
    assert result.text == "\n\n".join(experiences)


def test_docx_preserves_persian_and_reads_tables_in_order(tmp_path):
    path = tmp_path / "synthetic.docx"
    document = Document()
    document.add_paragraph("  تجربه\tتوسعه‌دهنده پایتون  ")
    table = document.add_table(rows=1, cols=2)
    cell = table.cell(0, 0).merge(table.cell(0, 1))
    cell.text = "طراحی و پیاده‌سازی گزارش‌های خودکار"
    document.add_paragraph("مهارت‌ها و سوابق کاری")
    document.save(path)

    result = extract_resume(path)

    assert result.status == ExtractionStatus.EXTRACTED
    assert result.text == (
        "تجربه توسعه‌دهنده پایتون\n"
        "طراحی و پیاده‌سازی گزارش‌های خودکار\n"
        "مهارت‌ها و سوابق کاری"
    )


@pytest.mark.parametrize("filename", ["broken.pdf", "broken.docx", "unsupported.txt"])
def test_unreadable_documents_fail(tmp_path, filename):
    path = tmp_path / filename
    path.write_text("invalid document")

    result = extract_resume(path)

    assert result.status == ExtractionStatus.FAILED
    assert not result.text
    assert result.reason


def test_missing_document_fails(tmp_path):
    result = extract_resume(tmp_path / "missing.pdf")

    assert result.status == ExtractionStatus.FAILED
    assert result.reason == "The file does not exist."


def test_zero_byte_document_fails(tmp_path):
    path = tmp_path / "empty.docx"
    path.touch()

    result = extract_resume(path)

    assert result.status == ExtractionStatus.FAILED
    assert result.reason == "The file is empty."


def test_password_protected_pdf_fails(tmp_path):
    path = tmp_path / "protected.pdf"
    with pymupdf.open() as document:
        document.new_page()
        document.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="synthetic")

    result = extract_resume(path)

    assert result.status == ExtractionStatus.FAILED
    assert result.reason == "The PDF requires a password."


def test_blank_docx_needs_review(tmp_path):
    path = tmp_path / "blank.docx"
    Document().save(path)

    result = extract_resume(path)

    assert result.status == ExtractionStatus.NEEDS_REVIEW
    assert not result.text
    assert result.reason


@pytest.mark.parametrize("text", ["", "CV"])
def test_low_text_pdf_needs_review_and_preserves_partial_text(tmp_path, text):
    path = tmp_path / "sparse.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
        document.save(path)

    result = extract_resume(path)

    assert result.status == ExtractionStatus.NEEDS_REVIEW
    assert result.text == text
    assert result.reason


def test_unreadable_file_has_generic_error(monkeypatch, tmp_path):
    path = tmp_path / "synthetic.pdf"
    path.touch()

    original_stat = type(path).stat

    def denied(self, *args, **kwargs):
        if self == path:
            raise PermissionError("synthetic private path")
        return original_stat(self, *args, **kwargs)

    monkeypatch.setattr(type(path), "stat", denied)
    result = extract_resume(path)
    assert result.status == ExtractionStatus.FAILED
    assert result.reason == "Could not read the document."


def test_archived_resume_resolver_rejects_root_and_nested_symlinks(tmp_path):
    from jobinja.resume import resolve_archived_resume

    archive = tmp_path / "archive"
    archive.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "private.pdf"
    secret.write_bytes(b"synthetic private file")
    try:
        (archive / "redirect").symlink_to(outside, target_is_directory=True)
        (tmp_path / "archive-link").symlink_to(archive, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation is unavailable on this platform.")

    assert resolve_archived_resume(archive, "redirect/private.pdf") is None
    assert resolve_archived_resume(tmp_path / "archive-link", "private.pdf") is None


def test_archived_resume_resolver_accepts_only_regular_archive_files(tmp_path):
    from jobinja.resume import resolve_archived_resume

    archive = tmp_path / "archive"
    archive.mkdir()
    resume = archive / "candidate.pdf"
    resume.write_bytes(b"synthetic resume")
    assert resolve_archived_resume(archive, "candidate.pdf") == resume.resolve()
    for unsafe in ("../outside.pdf", "/etc/passwd", r"C:\\private.pdf", "folder//resume.pdf"):
        assert resolve_archived_resume(archive, unsafe) is None
