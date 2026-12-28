"""Collect original resumes and advance the shared application pipeline."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from jobinja.evaluation import AuthorizationChanged, evaluation_scope, EvaluationError, ProviderRequestError, EvaluationProvider, JobRubric, evaluate_resume
from jobinja.intake_errors import EmployerAuthenticationRequired, ResumeDownloadError
from jobinja.publication import PublicationError, file_digest, publish
from jobinja.reporting import export_cv_csv, export_report
from jobinja.resume import MAX_RESUME_BYTES, ExtractionStatus, extract_resume, resolve_archived_resume
from jobinja.storage import Application, ApplicationRecord, Checkpoint, JsonApplicationStore, ProcessingIssue, _reject_redirected_path


@dataclass(frozen=True)
class CollectedApplication:
    application: Application
    rubric: JobRubric | None
    original_name: str
    copy_resume: Callable[[Path], None]
    resume_digest: Callable[[], str] | None = None
    reuse_verified_original: bool = False

    def __post_init__(self) -> None:
        if self.rubric and (
            self.application.job_id, self.application.job_description
        ) != (self.rubric.job_id, self.rubric.description):
            raise ValueError("The rubric must match the posting and job description.")



def _archive_name(item: CollectedApplication, digest: str | None) -> str:
    suffix = Path(item.original_name).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise ValueError("Supported originals are PDF and DOCX.")

    identity = hashlib.sha256(json.dumps(item.application.key).encode()).hexdigest()
    return f"{identity}-{digest}{suffix}" if digest else f"{identity}{suffix}"


def _save_original(item: CollectedApplication, root: Path, digest: str | None, *,
                   repair_existing: bool = False) -> str:
    filename = _archive_name(item, digest)
    destination = root / filename
    suffix = destination.suffix
    # Interrupted runs may have published these bytes before saving the checkpoint.
    if destination.is_symlink() or destination.is_junction():
        raise OSError("The archive target is a symbolic link.")
    if destination.is_file() and destination.stat().st_size:
        if digest is None or file_digest(destination) == digest:
            return filename
        if not repair_existing:
            raise OSError("The archive target contains different bytes.")

    with NamedTemporaryFile(dir=root, suffix=suffix, delete=False) as temporary:
        path = Path(temporary.name)
    try:
        item.copy_resume(path)
        with path.open("r+b") as downloaded:
            size = os.fstat(downloaded.fileno()).st_size
            if not size or size > MAX_RESUME_BYTES:
                raise OSError("The downloaded file is empty or exceeds the 20 MiB size limit.")
            if digest is not None and hashlib.file_digest(downloaded, "sha256").hexdigest() != digest:
                raise OSError("The source changed during collection.")
            os.fsync(downloaded.fileno())
        os.replace(path, destination)
        if os.name == "posix":
            directory_fd = os.open(root, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        path.unlink(missing_ok=True)
    return filename


def _evaluation_block(record, rubric: JobRubric | None, provider_block: str | None, provider: EvaluationProvider | None = None) -> str | None:
    if rubric is None:
        return "Configure the HR-approved rubric and job description for this posting."
    if record.application.job_description != rubric.description:
        return "The configured job description differs from the saved one. Review the posting."
    # Approval revocation or a provider/model change must also hide a previously
    # stored score; otherwise a stale result could remain visible as current.
    if provider_block is not None:
        return provider_block
    existing = record.evaluation
    if existing is not None:
        if (existing.rubric_version != rubric.version
                or existing.rubric_fingerprint != rubric.fingerprint):
            return "The rubric changed. Review the previous evaluation against the new rubric."
        if provider is not None and (existing.provider != provider.name or existing.model != provider.model):
            return "The evaluation provider or model changed. Review the previous evaluation."
        return None
    return provider_block


def _process_items(items, run, resume_root, provider, require_current_source,
                   skip_completed_downloads, evaluation_block, seen, reused, evaluation_authorizer):
    for item in items:
        key = item.application.key
        record, _ = run.register(item.application)
        seen.add(key)
        record = run.set_evaluation_block(key, _evaluation_block(record, item.rubric, evaluation_block, provider))
        if record.migration_conflict:
            continue
        active = resolve_archived_resume(resume_root, record.resume_path)
        reuse = False
        if item.reuse_verified_original and active and record.review_issue is None:
            archived_digest = active.stem.rpartition("-")[2]
            reuse = bool(re.fullmatch(r"[a-f0-9]{64}", archived_digest)
                         and file_digest(active) == archived_digest)
            if reuse and reused is not None:
                reused.add(key)
        if (skip_completed_downloads and not item.reuse_verified_original
                and record.checkpoint in {Checkpoint.EVALUATED, Checkpoint.EXPORTED}
                and record.current_evaluation is not None
                and record.review_issue is None and active):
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
            except OSError as error:
                reason = (str(error) if isinstance(error, ResumeDownloadError)
                          else "The original resume could not be collected. Retry collection.")
                run.flag(key, ProcessingIssue(status="failed", reason=reason))
                continue
            record = run.advance(key, Checkpoint.DOWNLOADED, resume_path=filename)
        elif item.resume_digest is not None and not reuse:
            digest = None
            try:
                digest = item.resume_digest()
                changed = file_digest(active) != digest if active is not None else None
            except OSError:
                if require_current_source:
                    raise
                # An offline source can be removed after the original is archived.
                changed = None

            if ((active is None or changed is True)
                    and digest and record.resume_path
                    and record.resume_path == _archive_name(item, digest)):
                # The recorded name binds the application and original digest.
                _save_original(item, resume_root, digest, repair_existing=True)
                changed = False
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

        if (record.checkpoint == Checkpoint.EXTRACTED
                and provider is not None and record.evaluation_blocked_reason is None):
            rubric = item.rubric
            # Recheck the archive and authorization immediately before sending CV
            # text, not just at scan start (downloads/extraction can take minutes).
            active = resolve_archived_resume(resume_root, record.resume_path)
            if active is None:
                run.flag(key, ProcessingIssue(status="failed", reason="The original resume is unavailable. Restore it before evaluation."))
                continue
            _, separator, archived_digest = active.stem.rpartition("-")
            try:
                if separator and re.fullmatch(r"[a-f0-9]{64}", archived_digest) and file_digest(active) != archived_digest:
                    run.set_resume_conflict(key, True)
                    continue
            except OSError:
                run.flag(key, ProcessingIssue(status="failed", reason="The original resume could not be verified. Restore it before evaluation."))
                continue
            def check():
                return evaluation_authorizer(record, rubric, provider) if evaluation_authorizer else None

            if (reason := check()) is not None:
                run.set_evaluation_block(key, reason)
                continue
            try:
                scope = (f"manual:{record.application.employer_id}"
                         if key[0] == "manual" and record.application.employer_id else key[0])
                with evaluation_scope(check):
                    evaluation = evaluate_resume(record.extracted_text, rubric, provider, cache_scope=scope)
                if (evaluation.job_id != rubric.job_id or evaluation.rubric_version != rubric.version
                        or evaluation.application_key not in (None, key)):
                    raise EvaluationError("Evaluation does not match the application and approved rubric.")
            except AuthorizationChanged as error:
                run.set_evaluation_block(key, str(error))
                continue
            except EvaluationError as error:
                reason = (str(error) if isinstance(error, ProviderRequestError)
                          else "Evaluation failed. Review the provider and retry.")
                run.flag(key, ProcessingIssue(
                    status="failed", reason=reason,
                ))
                continue
            # A revocation or expiry during the request must not publish the
            # resulting assessment as an authorized persisted score.
            if (reason := check()) is not None:
                run.set_evaluation_block(key, reason)
                continue
            run.advance(key, Checkpoint.EVALUATED, evaluation=evaluation.model_copy(update={
                "application_key": key, "rubric_fingerprint": rubric.fingerprint,
            }))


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
    evaluation_block: str | None = None,
    hr_share: Path | None = None,
    validate_scope: Callable[[tuple], None] | None = None,
    seen: set | None = None,
    reused: set | None = None,
    report_records: Callable[[], tuple] | None = None,
    evaluation_authorizer: Callable[[ApplicationRecord, JobRubric, EvaluationProvider], str | None] | None = None,
) -> Path:
    """Process, export and optionally publish one consistent saved snapshot."""
    resume_root = _reject_redirected_path(resume_root)
    seen = set() if seen is None else seen

    def export_records():
        if report_records is not None:
            return report_records()
        rows = store.records()
        if evaluation_block is not None:
            return tuple(row.model_copy(update={"evaluation_blocked_reason": evaluation_block})
                         if row.evaluation is not None and row.evaluation.provider != "fixture" else row
                         for row in rows)
        return rows

    with store.run() as run:
        resume_root.mkdir(parents=True, exist_ok=True)
        try:
            _process_items(items, run, resume_root, provider, require_current_source,
                           skip_completed_downloads, evaluation_block, seen, reused, evaluation_authorizer)
        except EmployerAuthenticationRequired:
            if seen:
                try:
                    export_report(export_records(), report_path, resume_root=resume_root)
                except (OSError, ValueError):
                    # Keep verification as the run outcome. The saved checkpoints
                    # are sufficient to rebuild the workbook on the next attempt.
                    pass
            raise
        records = export_records()
        report = export_report(records, report_path, resume_root=resume_root)
        if validate_scope is not None:
            validate_scope(records)
        if hr_share is not None:
            try:
                publish(report.parent, hr_share, records)
            except (OSError, ValueError) as error:
                raise PublicationError("Check the configured HR share and archived originals.") from error
        for record in records:
            if (record.checkpoint == Checkpoint.EVALUATED and record.review_issue is None
                    and record.current_evaluation is not None):
                run.advance(record.application.key, Checkpoint.EXPORTED)
        if write_csv:
            export_cv_csv(export_records(), report.parent)
        return report
