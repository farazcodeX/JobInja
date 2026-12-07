"""Collect original resumes and advance the shared application pipeline."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from jobinja.evaluation import EvaluationError, EvaluationProvider, JobRubric, evaluate_resume
from jobinja.reporting import export_cv_csv, export_report
from jobinja.resume import ExtractionStatus, extract_resume, resolve_archived_resume
from jobinja.storage import Application, Checkpoint, JsonApplicationStore, ProcessingIssue


@dataclass(frozen=True)
class CollectedApplication:
    application: Application
    rubric: JobRubric
    original_name: str
    copy_resume: Callable[[Path], None]
    resume_digest: Callable[[], str] | None = None

    def __post_init__(self) -> None:
        if (self.application.job_id != self.rubric.job_id
                or self.application.job_description != self.rubric.description):
            raise ValueError("The rubric must match the posting and job description.")


def file_digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _save_original(item: CollectedApplication, root: Path, digest: str | None) -> str:
    suffix = Path(item.original_name).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise ValueError("Supported originals are PDF and DOCX.")

    identity = hashlib.sha256(json.dumps(item.application.key).encode()).hexdigest()
    filename = f"{identity}-{digest}{suffix}" if digest else f"{identity}{suffix}"
    destination = root / filename
    # Interrupted runs may have published these bytes before saving the checkpoint.
    if destination.is_symlink():
        raise OSError("The archive target is a symbolic link.")
    if destination.is_file() and destination.stat().st_size:
        if digest is not None and file_digest(destination) != digest:
            raise OSError("The archive target contains different bytes.")
        return filename

    with NamedTemporaryFile(dir=root, suffix=suffix, delete=False) as temporary:
        path = Path(temporary.name)
    try:
        item.copy_resume(path)
        with path.open("r+b") as downloaded:
            if not os.fstat(downloaded.fileno()).st_size:
                raise OSError("The downloaded file was empty.")
            if digest is not None and hashlib.file_digest(downloaded, "sha256").hexdigest() != digest:
                raise OSError("The source changed during collection.")
            os.fsync(downloaded.fileno())
        os.replace(path, destination)
    finally:
        path.unlink(missing_ok=True)
    return filename


def collect_and_report(
    items: Iterable[CollectedApplication],
    *,
    store: JsonApplicationStore,
    resume_root: Path,
    report_path: Path,
    provider: EvaluationProvider | None = None,
    write_csv: bool = False,
    require_current_source: bool = False,
    skip_completed_downloads: bool = False,
) -> Path:
    """Process a source under the run lock and export the saved snapshot."""
    resume_root = resume_root.resolve()
    with store.run() as run:
        resume_root.mkdir(parents=True, exist_ok=True)
        for item in items:
            key = item.application.key
            record, _ = run.register(item.application)
            if record.application.job_description != item.rubric.description:
                raise ValueError("The supplied rubric does not match the stored job description.")

            if record.migration_conflict:
                continue
            if (skip_completed_downloads
                    and record.checkpoint in {Checkpoint.EVALUATED, Checkpoint.EXPORTED}
                    and record.review_issue is None
                    and resolve_archived_resume(resume_root, record.resume_path) is not None):
                continue
            if record.checkpoint == Checkpoint.DISCOVERED:
                try:
                    digest = item.resume_digest() if item.resume_digest else None
                    filename = _save_original(item, resume_root, digest)
                except ValueError:
                    run.flag(key, ProcessingIssue(
                        status="needs_review", reason="The original resume format is unsupported.",
                    ))
                    continue
                except OSError:
                    run.flag(key, ProcessingIssue(
                        status="failed", reason="The original resume could not be collected. Retry collection.",
                    ))
                    continue
                record = run.advance(key, Checkpoint.DOWNLOADED, resume_path=filename)
            elif item.resume_digest is not None:
                active = resolve_archived_resume(resume_root, record.resume_path)
                try:
                    digest = item.resume_digest()
                    changed = file_digest(active) != digest if active is not None else None
                except OSError:
                    if require_current_source:
                        raise
                    # An offline source can be removed after the original is archived.
                    changed = None

                if changed and record.checkpoint == Checkpoint.DOWNLOADED and record.issue:
                    try:
                        filename = _save_original(item, resume_root, digest)
                    except (OSError, ValueError):
                        run.flag(key, ProcessingIssue(
                            status="failed", reason="The corrected resume could not be archived. Retry collection.",
                        ))
                        continue
                    record = run.replace_failed_resume(key, filename)
                elif changed is not None:
                    record = run.set_resume_conflict(key, changed)

            if record.resume_conflict:
                continue
            if record.checkpoint == Checkpoint.DOWNLOADED:
                active = resolve_archived_resume(resume_root, record.resume_path)
                if active is None:
                    continue
                extracted = extract_resume(active)
                if extracted.status != ExtractionStatus.EXTRACTED:
                    run.flag(key, ProcessingIssue(
                        status=extracted.status.value, reason=extracted.reason,
                    ))
                    continue
                record = run.advance(key, Checkpoint.EXTRACTED, extracted_text=extracted.text)

            if record.checkpoint == Checkpoint.EXTRACTED and provider is not None:
                try:
                    evaluation = evaluate_resume(record.extracted_text, item.rubric, provider)
                except EvaluationError:
                    run.flag(key, ProcessingIssue(
                        status="failed", reason="Evaluation failed. Review the provider and retry.",
                    ))
                    continue
                run.advance(key, Checkpoint.EVALUATED, evaluation=evaluation)

        records = store.records()
        report = export_report(records, report_path, resume_root=resume_root)
        for record in records:
            if record.checkpoint == Checkpoint.EVALUATED and record.review_issue is None:
                run.advance(record.application.key, Checkpoint.EXPORTED)
        if write_csv:
            export_cv_csv(store.records(), report.parent)
        return report
