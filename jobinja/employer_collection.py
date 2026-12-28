"""Feed an authorized employer session into the existing collection pipeline.

A vendor adapter must establish the session and implement the normalized interface
below. This module has no Jobinja URLs, credentials, or authentication protocol.
"""

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import AbstractContextManager, closing
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
from pathlib import Path, PureWindowsPath
import re
import shutil
from tempfile import TemporaryDirectory
from typing import Protocol
from zipfile import BadZipFile, ZipFile

from jobinja.collection import CollectedApplication, collect_and_report
from jobinja.evaluation import EvaluationProvider, JobRubric
from jobinja.intake_errors import (
    EmployerAuthenticationRequired, EmployerCollectionError, IncompleteIntake, ResumeDownloadError,
)
from jobinja.private_directory import private_directory
from jobinja.publication import PublicationError
from jobinja.storage import Application, JsonApplicationStore, RunInProgress


_MIB = 1024 * 1024
_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@dataclass(frozen=True)
class Page[T]:
    items: tuple[T, ...]
    next_cursor: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class EmployerPosting:
    id: str
    title: str
    description: str


@dataclass(frozen=True)
class EmployerResume:
    filename: str
    reference: str = field(repr=False)
    sha256: str | None = None  # Only supply a digest verified by the vendor contract.


@dataclass(frozen=True)
class EmployerApplicant:
    id: str
    name: str
    resume: EmployerResume | None
    applied_at: datetime | None = None


@dataclass(frozen=True)
class ResumeTransfer:
    content_type: str
    chunks: Iterable[bytes] = field(repr=False)


class EmployerSession(Protocol):
    """An authenticated, read-scoped session that owns its cleanup.

    Adapters signal expiry or a human challenge with EmployerAuthenticationRequired
    and retryable transfer failures with OSError. Resume transfers yield bounded
    byte chunks and own their response cleanup.
    """

    def postings(self, cursor: str | None) -> Page[EmployerPosting]: ...
    def applicants(self, posting_id: str, cursor: str | None) -> Page[EmployerApplicant]: ...
    def open_resume(self, reference: str) -> AbstractContextManager[ResumeTransfer]: ...
    def close(self) -> None: ...


def _pages[T](fetch: Callable[[str | None], Page[T]]) -> Iterator[T]:
    seen = set()
    cursor = None
    while True:
        page = fetch(cursor)
        yield from page.items
        cursor = page.next_cursor
        if cursor is None:
            return
        if cursor in seen:
            raise EmployerCollectionError("Employer pagination repeated a cursor.")
        seen.add(cursor)


def _resume_suffix(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if (
        "/" in filename or "\\" in filename or PureWindowsPath(filename).anchor
        or suffix not in _TYPES or any(ord(char) < 32 for char in filename)
    ):
        raise ValueError("The employer resume filename is unsafe or unsupported.")
    return suffix


def _validate_docx(path: Path, max_expanded_bytes: int) -> None:
    try:
        with ZipFile(path) as archive:
            members = archive.infolist()
            if len(members) > 2048 or sum(member.file_size for member in members) > max_expanded_bytes:
                raise ValueError("DOCX expansion exceeds the allowed limit.")
            names = set(archive.namelist())
            if not {"[Content_Types].xml", "word/document.xml"} <= names:
                raise ValueError("The download is not a DOCX document.")
            if len(names) != len(members) or any(
                member.flag_bits & 1 or PureWindowsPath(member.filename).anchor
                or ".." in PureWindowsPath(member.filename).parts for member in members
            ):
                raise ValueError("DOCX contains unsafe archive entries.")
            if any(name.lower().endswith("/vbaproject.bin") for name in names):
                raise ValueError("Macro-enabled files are unsupported.")
    except BadZipFile:
        raise ValueError("The download is not a DOCX document.") from None


def _download(
    session: EmployerSession, attachment: EmployerResume, path: Path, max_bytes: int,
    max_expanded_bytes: int,
) -> str:
    suffix = _resume_suffix(attachment.filename)
    digest = hashlib.sha256()
    size = 0
    with session.open_resume(attachment.reference) as response:
        content_type = response.content_type.split(";", 1)[0].strip().lower()
        if content_type != _TYPES[suffix]:
            raise ResumeDownloadError("The CV response did not match the expected document type.")
        with path.open("wb") as target:
            for chunk in response.chunks:
                size += len(chunk)
                if size > max_bytes:
                    raise ResumeDownloadError("The CV exceeded the configured size limit.")
                target.write(chunk)
                digest.update(chunk)
        if size == 0:
            raise ResumeDownloadError("The employer download was empty.")
        _validate_original(path, suffix, max_expanded_bytes)
    return digest.hexdigest()


def _validate_original(path: Path, suffix: str, max_expanded_bytes: int) -> None:
    if suffix == ".pdf":
        with path.open("rb") as source:
            if source.read(5) != b"%PDF-":
                raise ResumeDownloadError("The CV response did not contain a PDF signature.")
            source.seek(max(0, path.stat().st_size - 1024))
            if not source.read().rstrip().endswith(b"%%EOF"):
                raise ResumeDownloadError("The CV PDF was incomplete or missing its end marker.")
    else:
        _validate_docx(path, max_expanded_bytes)
    try:
        if suffix == ".pdf":
            import pymupdf
            with pymupdf.open(path, filetype="pdf") as pdf:
                if not pdf.is_pdf or pdf.needs_pass or not pdf.page_count or pdf.is_repaired:
                    raise ValueError("Unreadable PDF")
                for page in pdf:
                    page.get_text()
        else:
            from docx import Document
            Document(path)
    except Exception:
        raise ResumeDownloadError("The original CV failed document validation.") from None


class _StagedResume:
    """Hold at most one transient copy, only while this item is processed."""

    def __init__(
        self, session: EmployerSession, attachment: EmployerResume | None, path: Path,
        max_bytes: int, max_expanded_bytes: int,
    ) -> None:
        self.session = session
        self.attachment = attachment
        self.path = path
        self.max_bytes = max_bytes
        self.max_expanded_bytes = max_expanded_bytes
        self.downloaded_digest: str | None = None

    def _stage(self) -> str:
        if self.downloaded_digest is None:
            if self.attachment is None:
                raise ResumeDownloadError("The applicant has no verified CV download control.")
            self.downloaded_digest = _download(
                self.session, self.attachment, self.path, self.max_bytes, self.max_expanded_bytes,
            )
        return self.downloaded_digest

    def digest(self) -> str:
        try:
            if self.attachment is not None and self.attachment.sha256 is not None:
                _resume_suffix(self.attachment.filename)
                if not re.fullmatch(r"[a-fA-F0-9]{64}", self.attachment.sha256):
                    raise ValueError("Invalid employer resume digest.")
                return self.attachment.sha256.lower()
            return self._stage()
        except ValueError:
            raise ResumeDownloadError("The employer resume failed validation.") from None

    def copy(self, destination: Path) -> None:
        try:
            self._stage()
        except ValueError:
            raise ResumeDownloadError("The employer resume failed validation.") from None
        shutil.copyfile(self.path, destination)


def _items(
    session: EmployerSession, rubrics: Mapping[str, JobRubric | None], stage: Path,
    max_bytes: int, max_expanded_bytes: int, employer_id: str | None,
) -> Iterator[CollectedApplication]:
    seen_postings = set()
    for posting in _pages(session.postings):
        if posting.id not in rubrics or posting.id in seen_postings:
            continue
        seen_postings.add(posting.id)
        rubric = rubrics[posting.id]
        if rubric and (rubric.job_id, rubric.description) != (posting.id, posting.description.strip()):
            raise EmployerCollectionError("Employer posting does not match the approved job rubric.")

        seen_applicants: dict[str, EmployerApplicant] = {}
        for applicant in _pages(lambda cursor: session.applicants(posting.id, cursor)):
            application = Application(
                source="jobinja-employer", employer_id=employer_id,
                job_id=posting.id, application_id=applicant.id,
                candidate_name=applicant.name, job_title=posting.title,
                job_description=posting.description, applied_at=applicant.applied_at,
            )
            previous = seen_applicants.get(application.application_id)
            if previous is not None:
                if previous != applicant:
                    raise EmployerCollectionError("Employer listing contains conflicting application entries.")
                continue
            seen_applicants[application.application_id] = applicant
            staged = _StagedResume(session, applicant.resume, stage, max_bytes, max_expanded_bytes)
            try:
                yield CollectedApplication(
                    application, rubric, applicant.resume.filename if applicant.resume else "unavailable",
                    staged.copy, staged.digest,
                    reuse_verified_original=getattr(session, "reuse_verified_originals", False),
                )
            finally:
                stage.unlink(missing_ok=True)


def collect_employer(
    open_session: Callable[[], EmployerSession],
    *,
    data_dir: Path,
    rubrics: Mapping[str, JobRubric | None],
    provider: EvaluationProvider | None = None,
    employer_id: str | None = None,
    legacy_employer_id: str | None = None,
    skip_completed_downloads: bool = False,
    evaluation_block: str | None = None,
    hr_share: Path | None = None,
    validate_scope: Callable | None = None,
    seen: set | None = None,
    reused: set | None = None,
    report_records: Callable | None = None,
    evaluation_authorizer: Callable | None = None,
    max_resume_bytes: int = 20 * _MIB,
    max_expanded_docx_bytes: int = 100 * _MIB,
) -> Path:
    """Collect and extract approved employer resumes with optional evaluation."""
    if not rubrics or max_resume_bytes < 1 or max_expanded_docx_bytes < 1:
        raise ValueError("Provide approved rubrics and positive resume limits.")

    try:
        data_dir = private_directory(data_dir)
        for name in ("applications.json", "applications.json.lock", "resumes", "report.xlsx"):
            if (data_dir / name).is_symlink() or (data_dir / name).is_junction():
                raise EmployerCollectionError("Employer storage contains an unexpected symbolic link.")

        session = open_session()
        try:
            with TemporaryDirectory(prefix=".employer-", dir=data_dir) as directory:
                items = _items(
                    session, rubrics, Path(directory) / "resume", max_resume_bytes,
                    max_expanded_docx_bytes, employer_id,
                )
                with closing(items):
                    return collect_and_report(
                        items, provider=provider, write_csv=True, require_current_source=True,
                        skip_completed_downloads=skip_completed_downloads, evaluation_block=evaluation_block,
                        hr_share=hr_share, validate_scope=validate_scope, seen=seen, reused=reused,
                        report_records=report_records, evaluation_authorizer=evaluation_authorizer,
                        store=JsonApplicationStore(data_dir / "applications.json",
                                                   legacy_employer_id=legacy_employer_id),
                        resume_root=data_dir / "resumes", report_path=data_dir / "report.xlsx",
                    )
        finally:
            session.close()
    except EmployerAuthenticationRequired:
        raise EmployerAuthenticationRequired("Employer authorization is required. Ask the authorized operator.") from None
    except (RunInProgress, IncompleteIntake, PublicationError, ResumeDownloadError):
        raise
    except Exception:
        # Adapter exceptions may carry request/response data. Keep it out of scan errors.
        raise EmployerCollectionError("Employer collection stopped. Check authorization, source contract, or storage.") from None


def collect_received_resume(
    application: Application, rubric: JobRubric | None, suffix: str, content: bytes, *,
    data_dir: Path, provider: EvaluationProvider | None = None,
    evaluation_block: str | None = None, store: JsonApplicationStore,
    seen: set | None = None, report_records: Callable | None = None,
    evaluation_authorizer: Callable | None = None,
) -> Path:
    """Feed an already completed employer download through the normal checkpoints."""
    if suffix not in _TYPES or not 0 < len(content) <= 20 * _MIB:
        raise ResumeDownloadError("The original CV is empty, unsupported or too large.")
    data_dir = private_directory(data_dir)
    with TemporaryDirectory(prefix=".employer-", dir=data_dir) as directory:
        original = Path(directory) / ("original" + suffix)
        original.touch(mode=0o600, exist_ok=False)
        original.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()

        def validate_digest():
            try:
                _validate_original(original, suffix, 100 * _MIB)
            except ValueError:
                raise ResumeDownloadError("The original CV failed document validation.") from None
            return digest

        item = CollectedApplication(
            application, rubric, original.name, lambda destination: shutil.copyfile(original, destination),
            resume_digest=validate_digest,
        )
        return collect_and_report(
            [item], store=store,
            resume_root=data_dir / "resumes", report_path=data_dir / "report.xlsx",
            provider=provider, evaluation_block=evaluation_block, write_csv=True,
            require_current_source=True, seen=seen, report_records=report_records, evaluation_authorizer=evaluation_authorizer,
        )
