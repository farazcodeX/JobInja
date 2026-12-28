"""Synthetic scan-worker state and restart tests."""

import json
from threading import Event
import time

import pytest

from jobinja import scans
from jobinja.employer_collection import EmployerAuthenticationRequired
from jobinja.intake_errors import BrowserLaunchError
from jobinja.scans import ScanOutcome, ScanRuns
from jobinja.storage import RunInProgress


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


def test_browser_launch_failure_is_persisted_and_allows_retry(tmp_path):
    runs = ScanRuns(tmp_path / "scans.json")

    def cannot_launch():
        raise BrowserLaunchError()

    run, started = runs.start(cannot_launch)
    assert started
    result = finish(runs, run["run_id"])
    assert result["status"] == "failed"
    assert result["reason_code"] == "browser_runtime_unavailable"
    assert "Chromium could not start" in result["error"]
    restarted = ScanRuns(tmp_path / "scans.json")
    assert restarted.get(run["run_id"]) == result
    retry, started = restarted.start(lambda: 0)
    assert started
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


def test_retry_waits_for_terminal_workers_lock_release(tmp_path, monkeypatch):
    path = tmp_path / "scans.json"
    first, second = ScanRuns(path), ScanRuns(path)
    terminal_written, release = Event(), Event()
    write_json = scans.write_json

    def hold_terminal_write(path, runs):
        write_json(path, runs)
        if not terminal_written.is_set() and any(
            row["status"] == "verification_required" for row in runs.values()
        ):
            terminal_written.set()
            assert release.wait(5)

    def needs_verification():
        raise EmployerAuthenticationRequired("private response")

    def allow_worker_to_release_lock(seconds):
        release.set()
        time.sleep(seconds)

    monkeypatch.setattr(scans, "write_json", hold_terminal_write)
    monkeypatch.setattr(scans, "sleep", allow_worker_to_release_lock)

    run, _ = first.start(needs_verification)
    try:
        assert terminal_written.wait(5)
        assert second.get(run["run_id"])["status"] == "verification_required"
        retry, started = second.start(needs_verification, resume=lambda: 0)
        assert started
        assert retry["resumed_from"] == run["run_id"]
        assert finish(second, retry["run_id"])["status"] == "completed"
    finally:
        release.set()


def test_history_returns_newest_runs_first_and_bounds_limit(tmp_path):
    runs = ScanRuns(tmp_path / "scans.json")
    first, _ = runs.start(lambda: 0)
    assert finish(runs, first["run_id"])["status"] == "completed"
    second, _ = runs.start(lambda: ScanOutcome(1, "synthetic_issue"))
    assert finish(runs, second["run_id"])["status"] == "partial"
    history = runs.history(limit=2)
    assert [row["run_id"] for row in history] == [second["run_id"], first["run_id"]]
    assert runs.history(limit=1)[0]["run_id"] == second["run_id"]


def test_history_recovers_orphaned_running_attempt_when_lock_is_free(tmp_path):
    path = tmp_path / "scans.json"
    path.write_text(json.dumps({
        "orphan": {"run_id": "orphan", "status": "running", "started_at": "2026-12-01T10:00:00Z"}
    }))
    history = ScanRuns(path).history()
    assert history[0]["status"] == "partial"
    assert history[0]["reason_code"] == "worker_interrupted"


def test_demo_scan_history_is_source_marked_and_mode_isolated(tmp_path):
    from jobinja.storage import InvalidStore

    path = tmp_path / "demo-scans.json"
    demo_runs = ScanRuns(path, source="demo")
    run, started = demo_runs.start(lambda: 0)
    assert started
    completed = finish(demo_runs, run["run_id"])
    assert completed["source"] == "demo"
    assert ScanRuns(path, source="demo").history(limit=1)[0]["source"] == "demo"
    with pytest.raises(InvalidStore, match="synthetic Demo Mode"):
        ScanRuns(path, source="real").history(limit=1)


def test_demo_scan_history_rejects_unmarked_or_real_records(tmp_path):
    from jobinja.storage import InvalidStore

    path = tmp_path / "scans.json"
    path.write_text(json.dumps({
        "real-run": {"run_id": "real-run", "status": "completed", "source": "real"},
    }), encoding="utf-8")
    with pytest.raises(InvalidStore, match="synthetic source marker"):
        ScanRuns(path, source="demo").history(limit=1)

    path.write_text(json.dumps({
        "legacy-run": {"run_id": "legacy-run", "status": "completed"},
    }), encoding="utf-8")
    with pytest.raises(InvalidStore, match="synthetic source marker"):
        ScanRuns(path, source="demo").history(limit=1)


def test_export_exclusive_waits_for_terminal_lock_but_refuses_active_scan(tmp_path, monkeypatch):
    path = tmp_path / "scans.json"
    first, second = ScanRuns(path), ScanRuns(path)
    finish_work, terminal_written, release_lock = Event(), Event(), Event()
    original_write = scans.write_json

    def hold_terminal_write(path, runs):
        original_write(path, runs)
        if any(row["status"] == "completed" for row in runs.values()):
            terminal_written.set()
            assert release_lock.wait(5)

    def work():
        assert finish_work.wait(5)
        return 0

    def allow_release(seconds):
        release_lock.set()
        time.sleep(seconds)

    monkeypatch.setattr(scans, "write_json", hold_terminal_write)
    monkeypatch.setattr(scans, "sleep", allow_release)
    run, _ = first.start(work)
    try:
        with pytest.raises(RunInProgress):
            second.exclusive()
        assert not release_lock.is_set()
        finish_work.set()
        assert terminal_written.wait(5)
        assert second.get(run["run_id"])["status"] == "completed"
        with second.exclusive():
            assert release_lock.is_set()
    finally:
        finish_work.set()
        release_lock.set()


def test_scan_store_rejects_redirected_ancestor(tmp_path):
    from jobinja.storage import InvalidStore
    outside = tmp_path / "outside"
    outside.mkdir()
    link = tmp_path / "redirect"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation unavailable.")
    runs = ScanRuns(link / "scans.json")
    with pytest.raises(InvalidStore, match="redirected"):
        runs.history()
    with pytest.raises(InvalidStore, match="redirected"):
        runs.start(lambda: 0)
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("failures", [2, 20])
def test_windows_scan_read_during_replace(tmp_path, monkeypatch, failures):
    path = tmp_path / "scans.json"
    record = {"run_id": "one", "status": "completed"}
    path.write_text(json.dumps({"one": record}), encoding="utf-8")
    original = scans.Path.read_text
    attempts = []

    def contested(self, *args, **kwargs):
        if self == path:
            attempts.append(self)
            if len(attempts) <= failures:
                error = PermissionError(13, "reader denied during replacement")
                error.winerror = 5
                raise error
        return original(self, *args, **kwargs)

    monkeypatch.setattr(scans.Path, "read_text", contested)
    runs = ScanRuns(path)
    if failures == 2:
        assert runs.get("one") == record
        assert len(attempts) == 3
    else:
        with pytest.raises(PermissionError):
            runs.get("one")
        assert len(attempts) == 7
    assert json.loads(original(path, encoding="utf-8")) == {"one": record}
