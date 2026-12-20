"""One operator-initiated CV download through the normal employer collector."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError, Page as BrowserPage, TimeoutError as PlaywrightTimeout
from pydantic import Field

from jobinja.browser_agent import BrowserAccessError, MEDIA_TYPES, PANEL, _ContractModel, _origin
from jobinja.collection import file_digest
from jobinja.employer_collection import (
    EmployerApplicant, EmployerPosting, EmployerResume, Page, ResumeTransfer, collect_employer,
)
from jobinja.evaluation import JobRubric, NO_PROVIDER_EVALUATION_BLOCK
from jobinja.resume import resolve_archived_resume
from jobinja.storage import JsonApplicationStore, jobinja_key


_MAX_BYTES = 20 * 1024 * 1024


class PilotInput(_ContractModel):
    employer_id: str | None = Field(default=None, min_length=1)
    rubric: JobRubric
    job_title: str = Field(min_length=1)
    application_id: str = Field(min_length=1)
    candidate_label: str = Field(default="Authorized pilot applicant", min_length=1)


class _PilotSession:
    """Expose the single operator-selected attachment to the shared collector."""

    def __init__(self, selection: PilotInput, path: Path, suffix: str) -> None:
        self.selection = selection
        self.path = path
        self.suffix = suffix

    def postings(self, cursor: str | None) -> Page[EmployerPosting]:
        rubric = self.selection.rubric
        return Page((EmployerPosting(rubric.job_id, self.selection.job_title, rubric.description),))

    def applicants(self, posting_id: str, cursor: str | None) -> Page[EmployerApplicant]:
        attachment = EmployerResume("resume" + self.suffix, "operator-selected-attachment")
        return Page((EmployerApplicant(
            self.selection.application_id, self.selection.candidate_label, attachment,
        ),))

    @contextmanager
    def open_resume(self, reference: str) -> Iterator[ResumeTransfer]:
        with self.path.open("rb") as source:
            yield ResumeTransfer(MEDIA_TYPES[self.suffix], iter(lambda: source.read(64 * 1024), b""))

    def close(self) -> None:
        # The surrounding Chromium context owns the browser and its temporary download.
        return None


def collect_clicked_resume(
    page: BrowserPage,
    *,
    selection: PilotInput,
    data_dir: Path,
    arm: Callable[[], None],
    panel: str = PANEL,
) -> Path:
    """Capture one normal browser download without guessing vendor DOM controls."""
    if _origin(page.url) != _origin(panel):
        raise BrowserAccessError("Open the authorized test application on the employer panel first.")

    download = None
    try:
        with page.expect_download(timeout=120_000) as pending:
            arm()
        download = pending.value
        url = download.url
        # An on-page Blob may carry the panel's own origin. Keep other origins out.
        target = url.removeprefix("blob:") if urlsplit(url).scheme == "blob" else url
        parsed = urlsplit(target)
        if _origin(target) != _origin(panel) or parsed.username is not None or parsed.password is not None:
            raise BrowserAccessError("The download came from an unverified origin.")
        suffix = PureWindowsPath(download.suggested_filename).suffix.lower()
        if suffix not in MEDIA_TYPES:
            raise BrowserAccessError("Select an available PDF or DOCX resume.")
        path = download.path()
        if not 0 < path.stat().st_size <= _MAX_BYTES:
            raise BrowserAccessError("The download was empty or larger than the 20 MiB intake limit.")
        clicked_digest = file_digest(path)
        session = _PilotSession(selection, path, suffix)
        report = collect_employer(
            lambda: session, data_dir=data_dir, rubrics={selection.rubric.job_id: selection.rubric},
            employer_id=selection.employer_id,
            evaluation_block=NO_PROVIDER_EVALUATION_BLOCK,
        )
        records = JsonApplicationStore(data_dir / "applications.json").records()
        record = next(
            row for row in records
            if row.application.key == jobinja_key(
                selection.employer_id, selection.rubric.job_id, selection.application_id,
            )
        )
        archived = resolve_archived_resume(data_dir / "resumes", record.resume_path)
        if (
            record.extracted_text is None or record.review_issue is not None
            or archived is None or file_digest(archived) != clicked_digest
        ):
            raise BrowserAccessError("The clicked CV was not successfully processed. Check the private pilot report.")
        return report
    except PlaywrightTimeout:
        raise BrowserAccessError("No CV download was captured within two minutes.") from None
    except (OSError, PlaywrightError, ValueError):
        raise BrowserAccessError("The browser could not capture a usable CV download.") from None
    finally:
        if download is not None:
            download.delete()
