"""Persist background scan outcomes and coordinate workers across Flask processes."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import os
from pathlib import Path
from threading import Lock, Thread
from time import monotonic, sleep
from typing import TextIO
from uuid import uuid4

from jobinja.intake_errors import BrowserLaunchError, EmployerAuthenticationRequired, IncompleteIntake, ResumeDownloadError
from jobinja.publication import PublicationError
from jobinja.resume import resolve_archived_resume
from jobinja.storage import Checkpoint, InvalidStore, RunInProgress, _lock_file, _reject_redirected_path, write_json


def scan_lock_path(path: Path) -> Path:
    """Scan workers and backup readers must contend on the same persistent inode."""
    return path.with_suffix(".lock")


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class ScanOutcome:
    applications_with_issues: int = 0
    reason_code: str | None = None
    error: str | None = None
    collection_counts: dict[str, int] | None = None


def summarize_scan(records, resume_root: Path, seen: set) -> ScanOutcome:
    selected = [record for record in records if record.application.key in seen]
    issues = [record for record in selected
              if record.review_issue or record.current_evaluation is None
              or not resolve_archived_resume(resume_root, record.resume_path)]
    downloads = {record.issue.reason for record in issues if record.issue
                 and record.checkpoint == Checkpoint.DISCOVERED and "browser" in record.intake_methods}
    if downloads:
        reason = (next(iter(downloads)) if len(downloads) == 1
                  else "Review the recorded CV download errors on the affected applications.")
        return ScanOutcome(len(issues), "resume_download_failed", reason)
    blocks = {record.evaluation_reason for record in issues if record.evaluation_status == "blocked"}
    if len(blocks) == 1:
        return ScanOutcome(len(issues), "evaluation_blocked", next(iter(blocks)))
    if blocks:
        return ScanOutcome(len(issues), "evaluation_blocked",
                           "Review the evaluation configuration for the affected postings.")
    return ScanOutcome(len(issues))


class ScanRuns:
    """Retain the latest 100 attempts, with one active worker per data directory."""

    def __init__(self, path: Path, *, source: str | None = None) -> None:
        if source not in {None, "real", "demo"}:
            raise ValueError("Scan history source must be real or demo.")
        self._path = path
        self._lock_path = scan_lock_path(path)
        self._source = source
        self._gate = Lock()

    def _read(self) -> dict[str, dict]:
        try:
            # A Windows reader can see EACCES while another worker replaces
            # the snapshot. Never interpret a denied read as an empty history.
            for attempt in range(7):
                path = _reject_redirected_path(self._path)
                try:
                    content = path.read_text(encoding="utf-8")
                    break
                except PermissionError as exc:
                    code = getattr(exc, "winerror", None)
                    if attempt == 6 or not (code in {5, 32} or (os.name == "nt" and code is None)):
                        raise
                    sleep(0.005 * 2**attempt)
            runs = json.loads(content)
            if not isinstance(runs, dict) or any(
                not isinstance(run, dict) or run.get("run_id") != run_id or "status" not in run
                for run_id, run in runs.items()
            ):
                raise ValueError("Invalid run history.")
            if self._source == "demo" and any(run.get("source") != "demo" for run in runs.values()):
                raise InvalidStore("Demo Mode refuses scan history without a synthetic source marker.")
            if self._source == "real" and any(run.get("source") == "demo" for run in runs.values()):
                raise InvalidStore("Real mode refuses synthetic Demo Mode scan history.")
            return runs
        except FileNotFoundError:
            return {}
        except ValueError:
            raise InvalidStore("Scan history has an invalid schema.") from None

    def validate_snapshot(self) -> None:
        """Validate the persisted history without recovery, locks or mutation."""
        self._read()

    def _acquire(self) -> TextIO:
        path = _reject_redirected_path(self._lock_path)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock = _reject_redirected_path(path).open("a")
        try:
            _lock_file(lock)
        except BaseException:
            lock.close()
            raise
        return lock

    def exclusive(self):
        """Hold the same cross-process lock as a scan during HR policy changes."""
        # A terminal scan outcome is atomically saved immediately before the
        # worker closes its lock. Allow that short release window without
        # accepting concurrent operations during an active scan.
        deadline = monotonic() + 0.25
        while True:
            try:
                return self._acquire()
            except RunInProgress:
                if any(row["status"] == "running" for row in self._read().values()) or monotonic() >= deadline:
                    raise
                sleep(0.01)

    def _recover(self, runs: dict[str, dict]) -> None:
        # The caller owns the worker lock. A persisted running row therefore
        # belongs to a worker that exited before recording its outcome.
        for run in runs.values():
            if run["status"] == "running":
                run.update(
                    status="partial", reason_code="worker_interrupted", finished_at=_now(),
                    error="The worker exited before completion. Start a new scan to resume saved work.",
                )

    def start(
        self, process: Callable[[], int | ScanOutcome],
        *, resume: Callable[[], int | ScanOutcome] | None = None,
    ) -> tuple[dict, bool]:
        with self._gate:
            deadline = monotonic() + 0.25
            while True:
                try:
                    lock = self._acquire()
                    break
                except RunInProgress:
                    active = next((run for run in reversed(self._read().values())
                                   if run["status"] == "running"), None)
                    if active is not None:
                        return active, False
                    # A worker may be publishing its ID or releasing its lock after completion.
                    if monotonic() >= deadline:
                        raise
                    sleep(0.01)
            try:
                runs = self._read()
                self._recover(runs)
                previous = next(reversed(runs.values()), None)
                run_id = uuid4().hex
                run = {"run_id": run_id, "status": "running", "started_at": _now()}
                if self._source is not None:
                    run["source"] = self._source
                if previous and (
                    previous["status"] in {"partial", "verification_required"}
                    or previous.get("reason_code") == "publication_failed"
                ):
                    run["resumed_from"] = previous["run_id"]
                    if resume:
                        process = resume
                runs[run_id] = run
                if len(runs) > 100:
                    del runs[next(iter(runs))]
                write_json(self._path, runs)
                try:
                    Thread(target=self._execute, args=(run_id, process, lock), daemon=True).start()
                except RuntimeError:
                    run.update(status="failed", finished_at=_now(), reason_code="worker_start_failed",
                               error="Scan worker could not start.")
                    write_json(self._path, runs)
                    lock.close()
                    return run, False
                return run, True
            except BaseException:
                lock.close()
                raise

    def history(self, *, limit: int = 50) -> list[dict]:
        """Return newest runs and reconcile orphaned workers when the writer lock is free."""
        if not 1 <= limit <= 100:
            raise ValueError("History limit must be between 1 and 100.")
        with self._gate:
            runs = self._read()
            if any(row["status"] == "running" for row in runs.values()):
                try:
                    lock = self._acquire()
                except RunInProgress:
                    pass
                else:
                    with lock:
                        runs = self._read()
                        before = json.dumps(runs, sort_keys=True)
                        self._recover(runs)
                        if json.dumps(runs, sort_keys=True) != before:
                            write_json(self._path, runs)
            return list(reversed(list(runs.values())[-limit:]))

    def get(self, run_id: str | None = None) -> dict | None:
        with self._gate:
            runs = self._read()
            run_id = run_id or next(reversed(runs), None)
            run = runs.get(run_id)
            if run and run["status"] == "running":
                try:
                    lock = self._acquire()
                except RunInProgress:
                    return self._read().get(run_id)
                with lock:
                    runs = self._read()
                    run = runs.get(run_id)
                    if run and run["status"] == "running":
                        self._recover(runs)
                        write_json(self._path, runs)
            return run

    def _execute(self, run_id: str, process: Callable[[], int | ScanOutcome], lock: TextIO) -> None:
        result = {"status": "failed", "error": "Scan ended unexpectedly."}
        try:
            outcome = process()
            if isinstance(outcome, int):
                outcome = ScanOutcome(outcome)
            issues = outcome.applications_with_issues
            result = {"status": "partial" if issues or outcome.reason_code else "completed",
                      "applications_with_issues": issues}
            if outcome.collection_counts is not None:
                result["collection_counts"] = outcome.collection_counts
            if outcome.reason_code or issues:
                result["reason_code"] = outcome.reason_code or "applications_pending"
                result["error"] = outcome.error or "Some applications still need processing or review."
        except EmployerAuthenticationRequired:
            result = {
                "status": "verification_required", "reason_code": "employer_verification",
                "error": "Complete Jobinja sign-in or verification in the authorized browser, then start a new scan.",
            }
        except IncompleteIntake:
            result = {"status": "partial", "reason_code": "posting_scope_incomplete",
                      "error": "Review the configured postings and approved applications. The shared report was not updated."}
        except BrowserLaunchError as error:
            result = {"status": "failed", "reason_code": "browser_runtime_unavailable", "error": str(error)}
        except ResumeDownloadError as error:
            result = {"status": "failed", "reason_code": "resume_download_failed", "error": str(error)}
        except PublicationError:
            result = {"status": "failed", "reason_code": "publication_failed",
                      "error": "Check the configured HR share, permissions and archived originals, then retry."}
        except RunInProgress:
            result = {"status": "busy", "reason_code": "collection_busy",
                      "error": "Another process owns the collection lock."}
        except Exception:
            # Provider and data errors may contain private input and local paths.
            result = {"status": "failed", "reason_code": "scan_failed",
                      "error": "Check the scan source, posting configuration, provider and output directories."}
        finally:
            with lock:
                runs = self._read()
                runs[run_id].update(result, finished_at=_now())
                write_json(self._path, runs)
