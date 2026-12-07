"""Synthetic scan-worker state and restart tests."""

import json
from threading import Event
import time

from jobinja.employer_collection import EmployerAuthenticationRequired
from jobinja.scans import ScanOutcome, ScanRuns


def finish(runs, run_id):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        run = runs.get(run_id)
        if run["status"] != "running":
            return run
        time.sleep(0.01)
    raise AssertionError("Synthetic scan did not finish.")


def test_verification_is_persisted_and_next_attempt_resumes(tmp_path):
    path = tmp_path / "scans.json"
    runs = ScanRuns(path)

    def needs_verification():
        raise EmployerAuthenticationRequired("private response")

    first, _ = runs.start(needs_verification)
    blocked = finish(runs, first["run_id"])
    assert blocked["status"] == "verification_required"
    assert "private response" not in repr(blocked)

    restarted = ScanRuns(path)
    assert restarted.get(first["run_id"]) == blocked
    retry, _ = restarted.start(needs_verification, resume=lambda: 0)
    assert retry["resumed_from"] == first["run_id"]
    assert finish(restarted, retry["run_id"])["status"] == "completed"


def test_recover_orphaned_worker_and_preserve_history(tmp_path):
    path = tmp_path / "scans.json"
    path.write_text(json.dumps({"old": {"run_id": "old", "status": "running"}}))
    runs = ScanRuns(path)
    recovered = runs.get("old")
    assert recovered["status"] == "partial"
    assert recovered["reason_code"] == "worker_interrupted"
    assert ScanRuns(path).get("old") == recovered
    retry, _ = runs.start(lambda: ScanOutcome(2, "evaluation_pending"))
    assert retry["resumed_from"] == "old"
    assert finish(runs, retry["run_id"])["applications_with_issues"] == 2


def test_second_worker_observes_running_attempt(tmp_path):
    path = tmp_path / "scans.json"
    first, second = ScanRuns(path), ScanRuns(path)
    release = Event()

    def work():
        assert release.wait(5)
        return 0

    run, started = first.start(work)
    try:
        assert started
        assert second.get()["status"] == "running"
        assert second.start(lambda: 0) == (run, False)
    finally:
        release.set()
    assert finish(second, run["run_id"])["status"] == "completed"
