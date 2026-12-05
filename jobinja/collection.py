"""Collect original resumes and advance the shared application pipeline."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from jobinja.evaluation import EvaluationError, EvaluationProvider, JobRubric, evaluate_resume
from jobinja.reporting import export_report
from jobinja.resume import ExtractionStatus, extract_resume
from jobinja.storage import Application, Checkpoint, JsonApplicationStore, ProcessingIssue


@dataclass(frozen=True)
class CollectedApplication:
    application: Application
    rubric: JobRubric
    original_name: str
    copy_resume: Callable[[Path], None]

    def __post_init__(self) -> None:
        if (self.application.job_id != self.rubric.job_id
                or self.application.job_description != self.rubric.description):
            raise ValueError("The rubric must match the posting and job description.")


def _save_original(item: CollectedApplication, root: Path) -> str:
    suffix = Path(item.original_name).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise ValueError("Supported originals are PDF and DOCX.")

    digest = hashlib.sha256(json.dumps(item.application.key).encode()).hexdigest()
    filename = f"{digest}{suffix}"
    destination = root / filename
    # A previous run may have published the file before saving its checkpoint.
    if destination.is_file() and not destination.is_symlink() and destination.stat().st_size:
        return filename

    with NamedTemporaryFile(dir=root, suffix=suffix, delete=False) as temporary:
        path = Path(temporary.name)
    try:
        item.copy_resume(path)
        with path.open("rb") as downloaded:
            if not os.fstat(downloaded.fileno()).st_size:
                raise OSError("The downloaded file was empty.")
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

            if record.checkpoint == Checkpoint.DISCOVERED:
                try:
                    filename = _save_original(item, resume_root)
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

            if record.checkpoint == Checkpoint.DOWNLOADED:
                extracted = extract_resume(resume_root / record.resume_path)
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
            if record.checkpoint == Checkpoint.EVALUATED and record.issue is None:
                run.advance(record.application.key, Checkpoint.EXPORTED)
        return report
