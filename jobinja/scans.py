"""Track background collection attempts for one Flask process."""

from collections.abc import Callable
from datetime import UTC, datetime
from threading import Lock, Thread
from uuid import uuid4

from jobinja.storage import RunInProgress


def _now() -> str:
    return datetime.now(UTC).isoformat()


class ScanRuns:
    """Retain the most recent 100 runs in this process."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._runs: dict[str, dict] = {}
        self._active: str | None = None

    def start(self, process: Callable[[], int]) -> tuple[dict, bool]:
        with self._lock:
            if self._active is not None:
                return self._runs[self._active].copy(), False

            run_id = uuid4().hex
            run = {"run_id": run_id, "status": "running", "started_at": _now()}
            self._active = run_id
            self._runs[run_id] = run
            if len(self._runs) > 100:
                del self._runs[next(iter(self._runs))]

            try:
                Thread(target=self._execute, args=(run_id, process), daemon=True).start()
            except RuntimeError:
                self._active = None
                run.update(status="failed", finished_at=_now(), error="Scan worker could not start.")
                return run.copy(), False
            return run.copy(), True

    def get(self, run_id: str | None) -> dict | None:
        with self._lock:
            if run_id is None:
                run_id = next(reversed(self._runs), None)
            run = self._runs.get(run_id)
            return run.copy() if run else None

    def _execute(self, run_id: str, process: Callable[[], int]) -> None:
        result = {"status": "failed", "error": "Scan ended unexpectedly."}
        try:
            issues = process()
            result = {"status": "completed_with_issues" if issues else "completed",
                      "applications_with_issues": issues}
        except RunInProgress:
            result = {"status": "busy", "error": "Another process owns the collection lock."}
        except Exception:
            # Provider and data errors may contain private input and local paths.
            result = {"status": "failed", "error": "Scan failed. Check the scan source, sign-in, posting configuration and output directories."}
        finally:
            with self._lock:
                self._runs[run_id].update(result, finished_at=_now())
                self._active = None
