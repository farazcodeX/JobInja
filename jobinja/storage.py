"""Local JSON application storage with a single writer per data file."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from enum import StrEnum
import errno
import json
import os
from pathlib import Path
import re
import time
from tempfile import NamedTemporaryFile
from typing import Annotated, Literal, TextIO
from uuid import uuid4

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


def _reject_redirected_path(path: Path) -> Path:
    """Return an absolute path only when none of its existing components is redirected."""
    absolute = Path(os.path.abspath(os.fspath(path)))
    cursor = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink() or cursor.is_junction():
            raise InvalidStore("A persistent-data path is redirected.")
    return absolute



LEGACY_EMPLOYER_ID = "legacy-single-employer"
JOBINJA_SOURCES = {"jobinja": "manifest", "jobinja-employer": "browser"}


def jobinja_key(employer_id: str | None, job_id: str, application_id: str) -> tuple[str, str, str]:
    return f"jobinja:{employer_id or LEGACY_EMPLOYER_ID}", job_id, application_id


class Application(_StorageModel):
    source: NonEmpty
    employer_id: NonEmpty | None = None
    job_id: NonEmpty
    application_id: NonEmpty
    candidate_name: NonEmpty
    job_title: NonEmpty
    job_description: NonEmpty | None
    applied_at: datetime | None = None

    @property
    def key(self) -> tuple[str, str, str]:
        if self.source != "manual" and (self.employer_id is not None or self.source in JOBINJA_SOURCES):
            return jobinja_key(self.employer_id, self.job_id, self.application_id)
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

    intake_sources: tuple[str, ...] = ()
    migration_conflict: bool = False
    evaluation_blocked_reason: NonEmpty | None = None

    @property
    def current_evaluation(self) -> EvaluationResult | None:
        return self.evaluation if not (self.evaluation_blocked_reason or self.migration_conflict or self.resume_conflict) else None

    @property
    def evaluation_status(self) -> str:
        if self.evaluation_blocked_reason or self.migration_conflict or self.resume_conflict:
            return "blocked"
        if self.evaluation is not None:
            return "completed"
        if self.checkpoint == Checkpoint.EXTRACTED and self.issue:
            return "failed"
        return "pending"

    @property
    def evaluation_reason(self) -> str | None:
        if self.migration_conflict or self.resume_conflict:
            return self.review_issue.reason
        return self.evaluation_blocked_reason or (
            self.issue.reason if self.evaluation is None and self.issue else None
        )

    @property
    def sources(self) -> tuple[str, ...]:
        return self.intake_sources or (self.application.source,)

    @property
    def requires_external_authorization(self) -> bool:
        # A later import cannot erase the original intake restrictions.
        return any(source in {"manual", "jobinja-employer"}
                   for source in (self.application.source, *self.sources))

    @property
    def intake_methods(self) -> tuple[str, ...]:
        return tuple(sorted({JOBINJA_SOURCES.get(source, source) for source in self.sources}))

    @property
    def review_issue(self) -> ProcessingIssue | None:
        if self.migration_conflict:
            return ProcessingIssue(
                status="needs_review",
                reason="Legacy copies disagree. Compare the originals and the private v1 backup.",
            )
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
        if self.evaluation and self.evaluation.application_key not in (None, self.application.key):
            raise ValueError("Evaluation must belong to the same application.")
        if self.issue and self.checkpoint == Checkpoint.EXPORTED:
            raise ValueError("An exported application has no remaining processing stage.")
        return self


class ReviewStage(StrEnum):
    """Human-owned recruitment stage, deliberately separate from CV processing."""

    NEW = "new"
    REVIEWING = "reviewing"
    SHORTLISTED = "shortlisted"
    REJECTED = "rejected"
    HIRED = "hired"
    ON_HOLD = "on_hold"
    NEEDS_HR_REVIEW = "needs_hr_review"


class WorkflowChange(_StorageModel):
    stage: ReviewStage = ReviewStage.NEW
    updated_at: datetime | None = None
    note: Annotated[str, Field(max_length=500)] | None = None


# Terminal decisions can be reopened only by an explicit review action.
FINAL_STAGES = frozenset({ReviewStage.HIRED, ReviewStage.REJECTED})
PENDING_STAGES = frozenset(set(ReviewStage) - FINAL_STAGES)
ActorScope = Literal["workspace", "demo", "local"]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
EventId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class NoteAccessDenied(PermissionError):
    """The authenticated scope does not own this note."""


class WorkflowConflict(RuntimeError):
    """The expected persisted review revision is stale."""


class ReviewNote(_StorageModel):
    id: EventId
    text: Annotated[str, Field(min_length=1, max_length=1000)]
    created_at: datetime
    modified_at: datetime
    actor_scope: ActorScope


class ReviewEvent(_StorageModel):
    schema_version: Literal[1] = 1
    id: EventId
    revision: Annotated[int, Field(ge=1)]
    timestamp: datetime
    kind: Literal["stage_changed", "decision_recorded", "reopened", "decision_corrected",
                  "legacy_note_changed", "note_created", "note_edited", "note_removed"]
    application_id: Digest
    posting_id: Digest | None
    actor_scope: ActorScope
    previous_stage: ReviewStage
    resulting_stage: ReviewStage
    note_id: EventId | None = None
    legacy_note_changed: bool = False
    evaluation_state: Literal["completed", "blocked", "failed", "pending", "demo", "unknown"] = "unknown"
    approval_state: Literal["available", "unavailable", "demo", "unknown"] = "unknown"


class WorkflowEntry(WorkflowChange):
    history: tuple[WorkflowChange, ...] = ()
    # Existing version-1 snapshots need no migration or fabricated audit rows.
    revision: Annotated[int, Field(ge=0)] = 0
    notes: tuple[ReviewNote, ...] = ()
    activity: tuple[ReviewEvent, ...] = ()
    legacy_history_count: Annotated[int, Field(ge=0)] = 0

    @model_validator(mode="after")
    def validate_activity(self):
        if self.revision != len(self.activity):
            raise ValueError("Incomplete review activity.")
        identifiers = set()
        note_states = {}
        seen_notes = set()
        last_stage = self.activity[0].previous_stage if self.activity else self.stage
        for revision, event in enumerate(self.activity, 1):
            if (event.revision != revision or event.id in identifiers
                    or event.previous_stage != last_stage or event.timestamp.utcoffset() != timedelta(0)):
                raise ValueError("Invalid review event sequence.")
            identifiers.add(event.id)
            last_stage = event.resulting_stage
            if event.kind.startswith("note_"):
                if not event.note_id or event.previous_stage != event.resulting_stage or event.legacy_note_changed:
                    raise ValueError("Invalid note activity.")
                if event.kind == "note_created":
                    if event.note_id in seen_notes:
                        raise ValueError("Duplicate note identity.")
                    note_states[event.note_id] = (event.timestamp,event.timestamp,event.actor_scope)
                    seen_notes.add(event.note_id)
                elif event.note_id not in note_states or note_states[event.note_id][2] != event.actor_scope:
                    raise ValueError("Unknown note identity or actor scope.")
                elif event.kind == "note_removed":
                    del note_states[event.note_id]
                else:
                    created, _, actor = note_states[event.note_id]
                    note_states[event.note_id] = (created,event.timestamp,actor)
            else:
                if event.note_id is not None:
                    raise ValueError("Unexpected note reference.")
                previous, following = event.previous_stage, event.resulting_stage
                expected = ("legacy_note_changed" if previous == following else
                            "decision_corrected" if previous in FINAL_STAGES and following in FINAL_STAGES else
                            "reopened" if previous in FINAL_STAGES else
                            "decision_recorded" if following in FINAL_STAGES else "stage_changed")
                if event.kind != expected or (expected == "legacy_note_changed" and not event.legacy_note_changed):
                    raise ValueError("Invalid stage activity.")
        current_notes = {n.id:(n.created_at,n.modified_at,n.actor_scope) for n in self.notes}
        if (last_stage != self.stage or note_states != current_notes or len(self.notes) != len(current_notes)):
            raise ValueError("Review and event state disagree.")
        return self


class _WorkflowSnapshot(_StorageModel):
    version: Literal[1]
    entries: dict[str, WorkflowEntry] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_application_ids(self) -> "_WorkflowSnapshot":
        if any(not re.fullmatch(r"[a-f0-9]{64}", key) or any(event.application_id != key for event in entry.activity)
               for key, entry in self.entries.items()):
            raise ValueError("Workflow entries must use canonical application identifiers.")
        return self


class JsonWorkflowStore:
    """Persistent HR-owned applicant stages, isolated from imported source records.

    The sidecar store prevents an employer re-import from overwriting recruiter
    decisions and keeps the existing application snapshot schema backward
    compatible. Writes use the same path checks, atomic replacement and
    cross-process lock strategy as the application store.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(os.path.abspath(os.fspath(path)))

    def _read(self) -> _WorkflowSnapshot:
        try:
            _reject_redirected_path(self.path)
            content = self.path.read_bytes()
        except FileNotFoundError:
            return _WorkflowSnapshot(version=1)
        try:
            return _WorkflowSnapshot.model_validate_json(content)
        except ValidationError:
            raise InvalidStore("Applicant workflow store has an invalid schema.") from None

    def entries(self) -> dict[str, WorkflowEntry]:
        return dict(self._read().entries)

    def get(self, application_id: str) -> WorkflowEntry:
        return self._read().entries.get(application_id, WorkflowEntry())

    def _mutate(self, application_id, expected_revision, posting_id, actor_scope, evaluation_state, approval_state, change):
        if not re.fullmatch(r"[a-f0-9]{64}", application_id):
            raise ValueError("Invalid canonical application identifier.")
        if expected_revision is not None and (type(expected_revision) is not int or expected_revision < 0):
            raise ValueError("Invalid review revision.")
        _reject_redirected_path(self.path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock_path = self.path.with_name(f"{self.path.name}.lock")
        _reject_redirected_path(lock_path)
        with lock_path.open("a") as lock:
            _lock_file(lock)
            snapshot = self._read()
            existed = application_id in snapshot.entries
            previous = snapshot.entries.get(application_id, WorkflowEntry())
            # Unversioned legacy clients may initiate a review, but cannot overwrite
            # any versioned action (including a note). Internal local callers retain
            # historical compatibility; every HTTP mutation supplies its actor scope.
            if expected_revision is None:
                if actor_scope != "local" and existed:
                    raise WorkflowConflict("Review changed; refresh before saving.")
            elif previous.revision != expected_revision:
                raise WorkflowConflict("Review changed; refresh before saving.")
            if any(e.posting_id not in (None, posting_id) for e in previous.activity) and posting_id is not None:
                raise InvalidStore("Review posting identity has changed.")
            now = datetime.now(UTC)
            changes, kind, note_id, legacy_note_changed = change(previous, now)
            if kind is None:
                return previous
            revision = previous.revision + 1
            event = ReviewEvent(id=uuid4().hex, revision=revision, timestamp=now, kind=kind,
                                application_id=application_id, posting_id=posting_id, actor_scope=actor_scope,
                                previous_stage=previous.stage, resulting_stage=changes.get("stage", previous.stage),
                                note_id=note_id, legacy_note_changed=legacy_note_changed,
                                evaluation_state=evaluation_state, approval_state=approval_state)
            legacy_count = previous.legacy_history_count if previous.revision else len(previous.history) + int(previous.updated_at is not None)
            entry = WorkflowEntry.model_validate(previous.model_dump() | changes | {
                "revision": revision, "activity": previous.activity + (event,), "legacy_history_count":legacy_count})
            entries = dict(snapshot.entries)
            entries[application_id] = entry
            updated = _WorkflowSnapshot(version=1, entries=entries)
            # One atomic replace under the canonical workflow lock: never a separate
            # audit write or out-of-sync transaction. Read-time schema validation
            # fails closed instead of silently reconstructing missing events.
            write_json(self.path, updated.model_dump(mode="json"))
            return entry

    def update(self, application_id: str, stage: ReviewStage | str, note: str | None = None,
               *, expected_revision=None, posting_id=None, actor_scope="local",
               evaluation_state="unknown", approval_state="unknown", reopen=False, preserve_note=False) -> WorkflowEntry:
        try:
            selected_stage = stage if isinstance(stage, ReviewStage) else ReviewStage(stage)
        except (TypeError, ValueError):
            raise ValueError("Unsupported recruitment stage.") from None
        if note is not None and not isinstance(note, str):
            raise ValueError("Workflow note must be text.")
        if note is not None:
            note = note.strip() or None
            if note is not None and len(note) > 500:
                raise ValueError("Workflow note must be 500 characters or fewer.")
        if type(reopen) is not bool:
            raise ValueError("Invalid correction confirmation.")

        def change(previous, now):
            selected_note = previous.note if preserve_note else note
            changed_note = selected_note != previous.note
            if selected_stage == previous.stage and not changed_note:
                return {}, None, None, False
            if previous.stage in FINAL_STAGES and selected_stage != previous.stage:
                if not reopen or selected_stage not in {ReviewStage.REVIEWING, ReviewStage.NEEDS_HR_REVIEW, *FINAL_STAGES}:
                    raise ValueError("Final decision requires explicit authorized reopening or correction.")
                kind = "decision_corrected" if selected_stage in FINAL_STAGES else "reopened"
            elif selected_stage == previous.stage:
                kind = "legacy_note_changed"
            elif selected_stage in FINAL_STAGES:
                kind = "decision_recorded"
            else:
                kind = "stage_changed"
            history = previous.history + ((WorkflowChange(stage=previous.stage,
                updated_at=previous.updated_at, note=previous.note),) if previous.updated_at is not None else ())
            return {"stage":selected_stage, "updated_at":now, "note":selected_note,
                    "history":history}, kind, None, changed_note
        return self._mutate(application_id, expected_revision, posting_id, actor_scope, evaluation_state, approval_state, change)

    def update_note(self, application_id, action, *, expected_revision, posting_id, actor_scope,
                    evaluation_state, approval_state="unknown", note_id=None, text=None):
        if action not in {"create", "edit", "remove"}:
            raise ValueError("Unsupported note action.")
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("Review revision is required.")
        if action != "remove":
            if not isinstance(text, str) or not 1 <= len(text.strip()) <= 1000:
                raise ValueError("Provide a note of 1–1000 characters.")
            text = text.strip()
        if action == "create":
            if note_id is not None:
                raise ValueError("Note identity is generated by the server.")
            note_id = uuid4().hex
        elif not isinstance(note_id, str) or not re.fullmatch(r"[a-f0-9]{32}", note_id):
            raise ValueError("Invalid note identifier.")

        def change(previous, now):
            notes = list(previous.notes)
            existing = next((n for n in notes if n.id == note_id), None)
            if action == "create":
                notes.append(ReviewNote(id=note_id, text=text, created_at=now, modified_at=now, actor_scope=actor_scope))
            else:
                if existing is None:
                    raise KeyError("Note not found.")
                # The existing token is shared, so the only honest actor identity
                # is its authenticated scope, never an invented user name.
                if existing.actor_scope != actor_scope:
                    raise NoteAccessDenied("Note belongs to another actor scope.")
                index = notes.index(existing)
                if action == "edit":
                    if existing.text == text:
                        return {}, None, None, False
                    notes[index] = ReviewNote(id=note_id, text=text, created_at=existing.created_at,
                                              modified_at=now, actor_scope=actor_scope)
                else:
                    notes.pop(index)
            kind = {"create":"note_created", "edit":"note_edited", "remove":"note_removed"}[action]
            return {"notes":tuple(notes)}, kind, note_id, False

        return self._mutate(application_id, expected_revision, posting_id, actor_scope, evaluation_state, approval_state, change)


class _Snapshot(_StorageModel):
    version: Literal[1, 2]
    records: tuple[ApplicationRecord, ...]


def write_json(path: Path, value) -> None:
    content = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    _write_bytes(path, content.encode("utf-8"))


def _write_bytes(path: Path, content: bytes) -> None:
    _reject_redirected_path(path)
    temp_path = None
    try:
        with NamedTemporaryFile(
            mode="wb", dir=path.parent,
            prefix=f".{path.name}.", delete=False,
        ) as output:
            temp_path = Path(output.name)
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        # Windows readers can briefly deny delete sharing while polling scan history.
        # Keep the original in place and surface persistent access failures.
        for attempt in range(7):
            try:
                os.replace(temp_path, path)
                break
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in {5, 32} or attempt == 6:
                    raise
                time.sleep(0.005 * 2**attempt)
                _reject_redirected_path(path)
        if os.name == "posix":
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


class JsonApplicationStore:
    """Read snapshots or acquire the exclusive lock for a processing run."""

    def __init__(self, path: str | Path, *, legacy_employer_id: str | None = None) -> None:
        # Keep the final path component unresolved so a pre-existing symlink
        # can be rejected instead of silently following it to another file.
        self.path = Path(os.path.abspath(os.fspath(path)))
        self.legacy_employer_id = legacy_employer_id or LEGACY_EMPLOYER_ID

    def _read(self) -> tuple[bytes, _Snapshot]:
        try:
            _reject_redirected_path(self.path)
            content = self.path.read_bytes()
        except FileNotFoundError:
            return b"", _Snapshot(version=2, records=())
        try:
            return content, _Snapshot.model_validate_json(content)
        except ValidationError:
            raise InvalidStore("Application store has an invalid schema.") from None

    def _canonical(self, snapshot: _Snapshot) -> tuple[ApplicationRecord, ...]:
        records: dict[tuple[str, str, str], ApplicationRecord] = {}
        original_keys = set()
        for record in snapshot.records:
            app = record.application
            original_key = (app.source, app.job_id, app.application_id) if snapshot.version == 1 else app.key
            if original_key in original_keys:
                raise InvalidStore("Application store contains duplicate keys.")
            original_keys.add(original_key)
            if snapshot.version == 1 and app.source in JOBINJA_SOURCES and app.employer_id is None:
                app = app.model_copy(update={"employer_id": self.legacy_employer_id})
                record = record.model_copy(update={"application": app})
            key = app.key
            if key in records:
                record = self._reconcile_legacy(records[key], record)
            records[key] = record
        return tuple(records.values())

    def _reconcile_legacy(self, first: ApplicationRecord, second: ApplicationRecord) -> ApplicationRecord:
        stages = tuple(Checkpoint)
        primary, alternate = sorted(
            (first, second),
            key=lambda row: (stages.index(row.checkpoint), row.review_issue is None),
            reverse=True,
        )
        app = primary.application
        other = alternate.application
        conflict = primary.migration_conflict or alternate.migration_conflict or any(
            left is not None and right is not None and left != right
            for left, right in (
                (app.job_description, other.job_description),
                (app.candidate_name, other.candidate_name),
                (app.job_title, other.job_title),
                (app.applied_at, other.applied_at),
                (primary.extracted_text, alternate.extracted_text),
                (primary.evaluation, alternate.evaluation),
            )
        )
        if primary.resume_path and alternate.resume_path and primary.resume_path != alternate.resume_path:
            # Old archives used source-specific prefixes. A matching verified digest suffix
            # identifies the same bytes across those names.
            digests = [Path(path).stem.rpartition("-")[2] for path in
                       (primary.resume_path, alternate.resume_path)]
            conflict |= len(digests[0]) != 64 or digests[0] != digests[1]
        return primary.model_copy(update={
            "application": app.model_copy(update={
                "applied_at": app.applied_at or other.applied_at,
                "job_description": app.job_description or other.job_description,
            }),
            "intake_sources": tuple(sorted(set(primary.sources + alternate.sources))),
            "migration_conflict": bool(conflict),
        })

    def records(self) -> tuple[ApplicationRecord, ...]:
        """Read a canonical view while a run may be publishing updates."""
        return self._canonical(self._read()[1])

    @contextmanager
    def run(self) -> Iterator["_ApplicationRun"]:
        """Hold a process lock for the lifetime of a single synchronous run."""
        _reject_redirected_path(self.path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock_path = self.path.with_name(f"{self.path.name}.lock")
        _reject_redirected_path(lock_path)
        with lock_path.open("a") as lock:
            _lock_file(lock)
            _reject_redirected_path(self.path)
            content, snapshot = self._read()
            records = self._canonical(snapshot)
            if snapshot.version == 1:
                backup = self.path.with_suffix(self.path.suffix + ".v1.bak")
                if backup.is_symlink() or backup.is_junction():
                    raise InvalidStore("Legacy backup path is redirected.")
                if backup.exists():
                    if backup.read_bytes() != content:
                        raise InvalidStore("The existing v1 backup differs from the original snapshot.")
                else:
                    _write_bytes(backup, content)
                write_json(self.path, _Snapshot(version=2, records=records).model_dump(mode="json"))
            run = _ApplicationRun(self.path, records)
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
            sources = tuple(sorted(set(existing.sources + (application.source,))))
            details = existing.application.model_copy(update={
                "applied_at": existing.application.applied_at or application.applied_at,
                "job_description": existing.application.job_description or application.job_description,
            })
            if sources != existing.sources or details != existing.application:
                existing = self._save(existing.model_copy(update={
                    "application": details, "intake_sources": sources,
                }))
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

    def set_evaluation_block(
        self, key: tuple[str, str, str], reason: str | None
    ) -> ApplicationRecord:
        self._require_active()
        record = self._records[key]
        if record.evaluation_blocked_reason == reason:
            return record
        return self._save(record.model_copy(update={"evaluation_blocked_reason": reason}))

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
        snapshot = _Snapshot(version=2, records=tuple(updated.values()))
        write_json(self._path, snapshot.model_dump(mode="json"))
        self._records = updated
        return record
