from contextlib import contextmanager
from dataclasses import replace
import hashlib
from io import BytesIO
from pathlib import Path
import subprocess
from unittest.mock import Mock
from zipfile import ZipFile

from docx import Document
from openpyxl import load_workbook
import pymupdf
import pytest

from jobinja.employer_collection import (
    EmployerApplicant,
    EmployerAuthenticationRequired,
    EmployerCollectionError,
    EmployerPosting,
    EmployerResume,
    Page,
    ResumeTransfer,
    collect_employer,
)
from jobinja.evaluation import Criterion, JobRubric
from jobinja.storage import Checkpoint, JsonApplicationStore


POSTINGS = (
    EmployerPosting("posting-a", "Reporting", "Build automated Python reports."),
    EmployerPosting("posting-b", "Data", "Review database records."),
)
TEXT = "Prepared weekly Python reports and reviewed synthetic database records."
DUMMY_SECRETS = ("fixture-password", "fixture-cookie", "fixture-access-token")
PDF_TYPE = "application/pdf"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def pdf_bytes(text=TEXT):
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), text)
        return pdf.tobytes()


def docx_bytes():
    docx = Document()
    docx.add_paragraph(TEXT)
    buffer = BytesIO()
    docx.save(buffer)
    return buffer.getvalue()


def approved_rubrics():
    return {
        posting.id: JobRubric(
            job_id=posting.id, version="1", description=posting.description,
            criteria=(Criterion(id="experience", requirement="Relevant experience", weight=100),),
        )
        for posting in POSTINGS
    }


def resume(filename, ref, content=None):
    digest = hashlib.sha256(content).hexdigest() if content is not None else None
    return EmployerResume(filename, ref, digest)


class SyntheticSession:
    def __init__(self):
        self.downloads = []
        self.visited_postings = []
        self.closed = False
        pdf = pdf_bytes()
        docx = docx_bytes()
        self.files = {DUMMY_SECRETS[1]: (PDF_TYPE, pdf), DUMMY_SECRETS[2]: (DOCX_TYPE, docx)}
        self.rows = {
            POSTINGS[0].id: (
                EmployerApplicant("shared", "Synthetic", resume("resume.pdf", DUMMY_SECRETS[1], pdf)),
            ),
            POSTINGS[1].id: (
                EmployerApplicant("shared", "Synthetic", resume("resume.docx", DUMMY_SECRETS[2])),
            ),
        }
        self.failure = None

    def postings(self, cursor):
        if cursor is None:
            return Page((POSTINGS[0], EmployerPosting("out-of-scope", "Other", "Out of scope")), "2")
        assert cursor == "2"
        return Page((POSTINGS[1],))

    def applicants(self, posting_id, cursor):
        self.visited_postings.append(posting_id)
        return Page(self.rows[posting_id], "next" if cursor is None else None)

    @contextmanager
    def open_resume(self, reference):
        self.downloads.append(reference)
        content_type, data = self.files[reference]

        def chunks():
            yield data[:10]
            if self.failure:
                raise self.failure
            yield data[10:]

        yield ResumeTransfer(content_type, chunks())

    def close(self):
        self.closed = True


def test_paginated_employer_pipeline_preserves_ids_and_omits_secrets(tmp_path, caplog, capsys):
    first = SyntheticSession()
    data_dir = tmp_path / "employer"
    report = collect_employer(lambda: first, data_dir=data_dir, rubrics=approved_rubrics())
    store = JsonApplicationStore(data_dir / "applications.json")
    records = store.records()

    assert first.closed
    assert first.visited_postings == ["posting-a", "posting-a", "posting-b", "posting-b"]
    assert first.downloads == list(DUMMY_SECRETS[1:])
    assert {r.application.key for r in records} == {
        ("jobinja:legacy-single-employer", "posting-a", "shared"),
        ("jobinja:legacy-single-employer", "posting-b", "shared"),
    }
    assert all(r.checkpoint == Checkpoint.EXTRACTED and r.evaluation is None for r in records)
    for record, (content_type, original) in zip(records, first.files.values(), strict=True):
        assert record.extracted_text == TEXT
        assert (data_dir / "resumes" / record.resume_path).read_bytes() == original
        if content_type == PDF_TYPE:
            assert record.resume_path.endswith(".pdf")

    repeated = SyntheticSession()
    repeated.rows = first.rows
    repeated.files = first.files
    before = store.path.read_bytes()
    collect_employer(lambda: repeated, data_dir=data_dir, rubrics=approved_rubrics())
    assert repeated.closed
    assert repeated.downloads == [DUMMY_SECRETS[2]]
    assert store.path.read_bytes() == before
    assert not list(data_dir.glob(".employer-*"))
    assert data_dir.stat().st_mode & 0o077 == 0

    workbook = load_workbook(report)
    try:
        assert workbook.active.max_row == 3
        assert all(workbook.active[f"C{i}"].hyperlink for i in (2, 3))
        worksheet = repr(list(workbook.active.values))
    finally:
        workbook.close()
    with ZipFile(report) as archive:
        workbook_parts = b"".join(archive.read(name) for name in archive.namelist())
    output = capsys.readouterr()
    for secret in DUMMY_SECRETS:
        assert secret not in worksheet + caplog.text + output.out + output.err
        assert secret.encode() not in before + workbook_parts


@pytest.mark.parametrize(("filename", "content_type", "content", "limit"), [
    ("../escape.pdf", PDF_TYPE, b"%PDF-ignored", 100),
    (r"C:\\archive\\escape.pdf", PDF_TYPE, b"%PDF-ignored", 100),
    ("normal.pdf", "text/html", b"<html>Login required", 100),
    ("normal.pdf", PDF_TYPE, b"%PDF-1.7 corrupt", 100),
    ("normal.pdf", PDF_TYPE, b"wrong signature", 100),
    ("normal.pdf", PDF_TYPE, b"%PDF-" + b"0" * 100, 50),
    ("normal.docx", DOCX_TYPE, b"not a zip", 100),
])
def test_unsafe_download_is_recorded_without_archiving_or_scoring(
    tmp_path, filename, content_type, content, limit,
):
    session = SyntheticSession()
    ref = DUMMY_SECRETS[1]
    session.rows["posting-a"] = (EmployerApplicant("one", "Synthetic", resume(filename, ref)),)
    session.files[ref] = (content_type, content)
    data_dir = tmp_path / "employer"
    collect_employer(
        lambda: session, data_dir=data_dir,
        rubrics={"posting-a": approved_rubrics()["posting-a"]}, max_resume_bytes=limit,
    )
    record, = JsonApplicationStore(data_dir / "applications.json").records()
    assert record.checkpoint == Checkpoint.DISCOVERED and record.status == "failed"
    assert record.evaluation is None and record.resume_path is None
    assert list((data_dir / "resumes").iterdir()) == []
    assert not (tmp_path / "escape.pdf").exists()
    assert not list(data_dir.glob(".employer-*"))
    assert session.closed


def test_docx_expansion_is_checked_before_extraction(tmp_path):
    session = SyntheticSession()
    data_dir = tmp_path / "employer"
    collect_employer(
        lambda: session, data_dir=data_dir, rubrics={"posting-b": approved_rubrics()["posting-b"]},
        max_expanded_docx_bytes=1,
    )
    record, = JsonApplicationStore(data_dir / "applications.json").records()
    assert record.status == "failed" and record.resume_path is None


def test_partial_download_is_retryable_and_changed_success_is_flagged(tmp_path):
    session = SyntheticSession()
    session.failure = TimeoutError(" ".join(DUMMY_SECRETS))
    data_dir = tmp_path / "employer"
    rubrics = {"posting-a": approved_rubrics()["posting-a"]}
    collect_employer(lambda: session, data_dir=data_dir, rubrics=rubrics)
    store = JsonApplicationStore(data_dir / "applications.json")
    failed, = store.records()
    assert failed.checkpoint == Checkpoint.DISCOVERED and failed.status == "failed"
    assert not list((data_dir / "resumes").iterdir())
    assert all(secret not in store.path.read_text() for secret in DUMMY_SECRETS)

    session.failure = None
    collect_employer(lambda: session, data_dir=data_dir, rubrics=rubrics)
    completed, = store.records()
    original = data_dir / "resumes" / completed.resume_path
    original_bytes = original.read_bytes()
    assert completed.checkpoint == Checkpoint.EXTRACTED

    changed = pdf_bytes(TEXT + " Updated.")
    ref = DUMMY_SECRETS[1]
    session.rows["posting-a"] = (
        replace(session.rows["posting-a"][0], resume=resume("resume.pdf", ref, changed)),
    )
    session.files[ref] = (PDF_TYPE, changed)
    collect_employer(lambda: session, data_dir=data_dir, rubrics=rubrics)
    conflict, = store.records()
    assert conflict.resume_conflict and conflict.status == "needs_review"
    assert conflict.resume_path == completed.resume_path
    assert conflict.extracted_text == completed.extracted_text and original.read_bytes() == original_bytes
    assert session.downloads == [ref, ref]


def test_expired_session_stops_closes_and_keeps_retryable_record(tmp_path, caplog, capsys):
    session = SyntheticSession()
    session.failure = EmployerAuthenticationRequired(" ".join(DUMMY_SECRETS))
    data_dir = tmp_path / "employer"
    with pytest.raises(EmployerAuthenticationRequired, match="authorized operator") as error:
        collect_employer(lambda: session, data_dir=data_dir, rubrics=approved_rubrics())
    assert session.closed and not list(data_dir.glob(".employer-*"))
    store = JsonApplicationStore(data_dir / "applications.json")
    record, = store.records()
    assert record.checkpoint == Checkpoint.DISCOVERED
    assert record.resume_path is None and record.evaluation is None
    output = capsys.readouterr()
    for secret in DUMMY_SECRETS:
        assert secret not in str(error.value) + caplog.text + output.out + output.err
        assert secret not in store.path.read_text()


def test_authentication_failure_error_is_sanitized(tmp_path):
    opener = Mock(side_effect=RuntimeError(" ".join(DUMMY_SECRETS)))
    data_dir = tmp_path / "employer"
    with pytest.raises(EmployerCollectionError, match="collection stopped") as error:
        collect_employer(opener, data_dir=data_dir, rubrics=approved_rubrics())
    assert all(secret not in str(error.value) for secret in DUMMY_SECRETS)
    assert not (data_dir / "applications.json").exists()


def test_repeated_cursor_stops_session_and_releases_storage(tmp_path):
    session = SyntheticSession()
    session.postings = Mock(return_value=Page((), DUMMY_SECRETS[2]))
    data_dir = tmp_path / "employer"
    with pytest.raises(EmployerCollectionError, match="collection stopped") as error:
        collect_employer(lambda: session, data_dir=data_dir, rubrics=approved_rubrics())
    assert DUMMY_SECRETS[2] not in str(error.value)
    assert session.closed and session.postings.call_count == 2
    assert not list(data_dir.glob(".employer-*"))
    with JsonApplicationStore(data_dir / "applications.json").run():
        pass


def test_existing_symlink_archive_is_rejected_before_authorization(tmp_path):
    data_dir = tmp_path / "employer"
    data_dir.mkdir(mode=0o700)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (data_dir / "resumes").symlink_to(elsewhere, target_is_directory=True)
    opener = Mock()
    with pytest.raises(EmployerCollectionError):
        collect_employer(opener, data_dir=data_dir, rubrics=approved_rubrics())
    opener.assert_not_called()
    assert not list(elsewhere.iterdir())


def test_secret_files_are_excluded_from_git(tmp_path):
    root = Path(__file__).resolve().parents[1]
    # The recovered source ZIP intentionally has no .git metadata. Validate the
    # actual ignore rules in an isolated temporary repository rather than
    # requiring or creating Git history in the delivered project.
    (tmp_path / ".gitignore").write_text((root / ".gitignore").read_text(encoding="utf-8"), encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for name in (".env", ".env.employer", "data/employer/secrets.json"):
        result = subprocess.run(
            ["git", "check-ignore", "--no-index", name], cwd=tmp_path, capture_output=True, check=True,
        )
        assert name in result.stdout.decode()


def test_hash_mismatch_never_publishes_an_archive(tmp_path):
    session = SyntheticSession()
    row, = session.rows["posting-a"]
    session.rows["posting-a"] = (replace(row, resume=replace(row.resume, sha256="0" * 64)),)
    data_dir = tmp_path / "employer"
    collect_employer(
        lambda: session, data_dir=data_dir, rubrics={"posting-a": approved_rubrics()["posting-a"]},
    )
    record, = JsonApplicationStore(data_dir / "applications.json").records()
    assert record.checkpoint == Checkpoint.DISCOVERED and record.status == "failed"
    assert record.evaluation is None and record.resume_path is None
    assert not list((data_dir / "resumes").iterdir())


def test_existing_api_denies_unauthorized_scan_and_real_archived_file(tmp_path):
    from jobinja.api import create_app

    session = SyntheticSession()
    data_dir = tmp_path / "employer"
    collect_employer(lambda: session, data_dir=data_dir, rubrics=approved_rubrics())
    callback = Mock(return_value=0)
    app = create_app(
        {"API_TOKEN": "fixture-local-api-token", "DATA_DIR": data_dir,
         "MANIFEST": None, "OPENAI_MODEL": None},
        scan=callback,
    )
    with app.test_client() as client:
        auth = {"Authorization": "Bearer fixture-local-api-token"}
        first = client.get("/api/applications", headers=auth).json["applications"][0]
        resume_path = f"/api/resumes/{first['id']}"
        assert client.get(resume_path, headers=auth).status_code == 200
        for headers in ({}, {"Authorization": "Bearer invalid-fixture-token"}):
            assert client.get(resume_path, headers=headers).status_code == 401
            assert client.post("/api/scan", headers=headers).status_code == 401
    callback.assert_not_called()


def test_repeat_invalid_download_cannot_report_success(tmp_path):
    session = SyntheticSession()
    data = tmp_path / "private"
    collect_employer(lambda: session, data_dir=data, rubrics=approved_rubrics())
    before = (data / "report.xlsx").read_bytes()
    session.files[DUMMY_SECRETS[2]] = (DOCX_TYPE, b"invalid")
    with pytest.raises(EmployerCollectionError):
        collect_employer(lambda: session, data_dir=data, rubrics=approved_rubrics())
    assert (data / "report.xlsx").read_bytes() == before
