"""Local JSON application storage with a single writer per data file."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from enum import StrEnum
import errno
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated, Literal, TextIO

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from jobinja.evaluation import EvaluationResult

if os.name == "nt":
    import msvcrt
else:
    import fcntl


class _StorageModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)


NonEmpty = Annotated[str, Field(min_length=1)]


class Checkpoint(StrEnum):
    DISCOVERED = "discovered"
    DOWNLOADED = "downloaded"
    EXTRACTED = "extracted"
    EVALUATED = "evaluated"
    EXPORTED = "exported"


_NEXT = dict(zip(Checkpoint, list(Checkpoint)[1:]))


class RunInProgress(RuntimeError):
    """Another writer holds the application store's run lock."""


def _lock_file(lock: TextIO) -> None:
    try:
        if os.name == "nt":
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        if error.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
            raise RunInProgress("An application processing run is already active.") from None
        raise


class InvalidStore(RuntimeError):
    """The persisted data could not be validated."""


class Application(_StorageModel):
    source: NonEmpty
    job_id: NonEmpty
    application_id: NonEmpty
    candidate_name: NonEmpty
    job_title: NonEmpty
    job_description: NonEmpty
    applied_at: datetime | None = None

    @property
    def key(self) -> tuple[str, str, str]:
        return self.source, self.job_id, self.application_id


class ProcessingIssue(_StorageModel):
    status: Literal["failed", "needs_review"]
    reason: NonEmpty


class ApplicationRecord(_StorageModel):
    application: Application
    checkpoint: Checkpoint = Checkpoint.DISCOVERED
    resume_path: NonEmpty | None = None
    extracted_text: NonEmpty | None = None
    evaluation: EvaluationResult | None = None
    issue: ProcessingIssue | None = None
    resume_conflict: bool = Field(default=False, exclude_if=lambda value: not value)

    @property
    def review_issue(self) -> ProcessingIssue | None:
        if self.resume_conflict:
            return ProcessingIssue(
                status="needs_review",
                reason="The incoming resume differs from the archived resume. Review the conflict.",
            )
        return self.issue

    @property
    def status(self) -> str:
        issue = self.review_issue
        return issue.status if issue else self.checkpoint.value

    @model_validator(mode="after")
    def check_checkpoint(self) -> "ApplicationRecord":
        stages = list(Checkpoint)
        current = stages.index(self.checkpoint)
        for stage, payload in (
            (Checkpoint.DOWNLOADED, self.resume_path),
            (Checkpoint.EXTRACTED, self.extracted_text),
            (Checkpoint.EVALUATED, self.evaluation),
        ):
            if (payload is not None) != (current >= stages.index(stage)):
                raise ValueError(f"Payload does not match checkpoint {stage}.")
        if self.evaluation and self.evaluation.job_id != self.application.job_id:
            raise ValueError("Evaluation must belong to the application's job.")
        if self.issue and self.checkpoint == Checkpoint.EXPORTED:
            raise ValueError("An exported application has no remaining processing stage.")
        return self


class _Snapshot(_StorageModel):
    version: Literal[1]
    records: tuple[ApplicationRecord, ...]


class JsonApplicationStore:
    """Read snapshots or acquire the exclusive lock for a processing run."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).resolve()

    def records(self) -> tuple[ApplicationRecord, ...]:
        """Read a complete snapshot while a run may be publishing updates."""
        try:
            content = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ()
        except UnicodeDecodeError:
            raise InvalidStore("Application store is not valid UTF-8.") from None

        try:
            records = _Snapshot.model_validate_json(content).records
        except ValidationError:
            raise InvalidStore("Application store has an invalid schema.") from None
        if len({record.application.key for record in records}) != len(records):
            raise InvalidStore("Application store contains duplicate keys.")
        return records

    @contextmanager
    def run(self) -> Iterator["_ApplicationRun"]:
        """Hold a process lock for the lifetime of a single synchronous run."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(f"{self.path.name}.lock")
        with lock_path.open("a") as lock:
            _lock_file(lock)

            run = _ApplicationRun(self.path, self.records())
            try:
                yield run
            finally:
                run._active = False


class _ApplicationRun:
    """Write checkpoints while the enclosing store run owns the lock."""

    def __init__(self, path: Path, records: tuple[ApplicationRecord, ...]) -> None:
        self._path = path
        self._records = {record.application.key: record for record in records}
        self._active = True

    def _require_active(self) -> None:
        if not self._active:
            raise RuntimeError("The application run has closed.")

    def register(self, application: Application) -> tuple[ApplicationRecord, bool]:
        """Return the record and whether it was newly registered."""
        self._require_active()
        existing = self._records.get(application.key)
        if existing is not None:
            return existing, False
        return self._save(ApplicationRecord(application=application)), True

    def advance(
        self,
        key: tuple[str, str, str],
        checkpoint: Checkpoint,
        *,
        resume_path: str | None = None,
        extracted_text: str | None = None,
        evaluation: EvaluationResult | None = None,
    ) -> ApplicationRecord:
        """Save exactly the next completed checkpoint and clear any issue."""
        self._require_active()
        record = self._records[key]
        if _NEXT.get(record.checkpoint) != checkpoint:
            raise ValueError("Only the next checkpoint can be completed.")

        expected_fields = {
            Checkpoint.DOWNLOADED: {"resume_path"},
            Checkpoint.EXTRACTED: {"extracted_text"},
            Checkpoint.EVALUATED: {"evaluation"},
            Checkpoint.EXPORTED: set(),
        }
        changes = {
            field: value
            for field, value in (
                ("resume_path", resume_path),
                ("extracted_text", extracted_text),
                ("evaluation", evaluation),
            )
            if value is not None
        }
        if changes.keys() != expected_fields[checkpoint]:
            raise ValueError("Supply the payload for the requested checkpoint.")
        updated = ApplicationRecord.model_validate(
            record.model_dump() | changes | {"checkpoint": checkpoint, "issue": None}
        )
        return self._save(updated)

    def flag(self, key: tuple[str, str, str], issue: ProcessingIssue) -> ApplicationRecord:
        """Record a failure or review outcome while preserving the last good stage."""
        self._require_active()
        updated = ApplicationRecord.model_validate(
            self._records[key].model_dump() | {"issue": issue}
        )
        return self._save(updated)

    def replace_failed_resume(
        self, key: tuple[str, str, str], resume_path: str
    ) -> ApplicationRecord:
        """Switch the active archive after extraction failed or required review."""
        self._require_active()
        record = self._records[key]
        if record.checkpoint != Checkpoint.DOWNLOADED or record.issue is None:
            raise ValueError("Only a resume with an unresolved extraction issue can be replaced.")
        updated = ApplicationRecord.model_validate(
            record.model_dump() | {"resume_path": resume_path, "issue": None, "resume_conflict": False}
        )
        return self._save(updated)

    def set_resume_conflict(
        self, key: tuple[str, str, str], conflict: bool
    ) -> ApplicationRecord:
        self._require_active()
        record = self._records[key]
        if record.resume_conflict == conflict:
            return record
        return self._save(record.model_copy(update={"resume_conflict": conflict}))

    def _save(self, record: ApplicationRecord) -> ApplicationRecord:
        updated = self._records | {record.application.key: record}
        snapshot = _Snapshot(version=1, records=tuple(updated.values()))
        temp_path = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self._path.parent,
                prefix=f".{self._path.name}.", delete=False,
            ) as output:
                temp_path = Path(output.name)
                json.dump(snapshot.model_dump(mode="json"), output, ensure_ascii=False, indent=2)
                output.write("\n")
                output.flush()
                os.fsync(output.fileno())
            os.replace(temp_path, self._path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        self._records = updated
        return record
