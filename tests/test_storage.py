import subprocess
import sys

import pytest

from jobinja.evaluation import EvaluationResult
from jobinja.storage import (
    Application,
    Checkpoint,
    InvalidStore,
    JsonApplicationStore,
    ProcessingIssue,
    RunInProgress,
)


@pytest.fixture
def store(tmp_path):
    return JsonApplicationStore(tmp_path / "applications.json")


def application(job_id="reporting"):
    return Application(
        source="fixture", job_id=job_id, application_id="42",
        candidate_name="متقاضی نمونه", job_title="کارشناس گزارش‌گیری",
        job_description="Maintain synthetic reports",
    )


def test_deduplicates_by_source_job_and_application(store):
    first = application()
    second = application("data")

    with store.run() as run:
        assert run.register(first)[1]
        assert run.register(second)[1]

    reopened = JsonApplicationStore(store.path)
    with reopened.run() as run:
        record, created = run.register(first)
        assert not created
        assert record.application == first

    assert [record.application.key for record in reopened.records()] == [first.key, second.key]
    assert first.candidate_name in store.path.read_text()


def test_retry_retains_last_successful_checkpoint(store):
    candidate = application()
    with store.run() as run:
        run.register(candidate)
        run.advance(candidate.key, Checkpoint.DOWNLOADED, resume_path="resumes/sample.pdf")
        run.advance(candidate.key, Checkpoint.EXTRACTED, extracted_text="Synthetic resume text.")
        run.flag(candidate.key, ProcessingIssue(status="failed", reason="Provider timed out."))

    saved, = store.records()
    assert saved.status == "failed"
    assert saved.checkpoint is Checkpoint.EXTRACTED
    assert saved.extracted_text == "Synthetic resume text."

    with store.run() as run:
        record, created = run.register(candidate)
        assert not created
        assert record == saved
        evaluation = EvaluationResult(
            job_id=candidate.job_id, rubric_version="1", provider="fixture", model="fixture",
            summary_fa="خلاصه نمونه.", score_reason_fa="دلیل نمونه.", score=75,
            evidence_coverage=75, missing_criterion_ids=(), criteria=(),
        )
        with pytest.raises(ValueError, match="application's job"):
            run.advance(candidate.key, Checkpoint.EVALUATED,
                        evaluation=evaluation.model_copy(update={"job_id": "wrong"}))
        assert store.records() == (saved,)
        run.advance(candidate.key, Checkpoint.EVALUATED, evaluation=evaluation)
        exported = run.advance(candidate.key, Checkpoint.EXPORTED)

    assert exported.status == "exported"
    assert exported.issue is None
    assert exported.resume_path == "resumes/sample.pdf"
    assert store.records() == (exported,)


def test_review_does_not_advance_checkpoint(store):
    candidate = application()
    with store.run() as run:
        run.register(candidate)
        run.advance(candidate.key, Checkpoint.DOWNLOADED, resume_path="sample.pdf")
        flagged = run.flag(
            candidate.key, ProcessingIssue(status="needs_review", reason="Sparse PDF")
        )

    assert flagged.status == "needs_review"
    assert flagged.checkpoint is Checkpoint.DOWNLOADED


def test_rejects_skipped_stage_and_missing_payload(store):
    candidate = application()
    with store.run() as run:
        initial, _ = run.register(candidate)
        with pytest.raises(ValueError, match="next checkpoint"):
            run.advance(candidate.key, Checkpoint.EXTRACTED, extracted_text="skip")
        with pytest.raises(ValueError, match="Supply the payload"):
            run.advance(candidate.key, Checkpoint.DOWNLOADED)
        assert store.records() == (initial,)

    with pytest.raises(RuntimeError, match="closed"):
        run.register(candidate)


def test_replace_failure_preserves_previous_snapshot(store, monkeypatch):
    candidate = application()
    with store.run() as run:
        initial, _ = run.register(candidate)

        def fail_replace(source, destination):
            raise OSError("simulated failure")

        with monkeypatch.context() as patch:
            patch.setattr("jobinja.storage.os.replace", fail_replace)
            with pytest.raises(OSError, match="simulated failure"):
                run.advance(candidate.key, Checkpoint.DOWNLOADED, resume_path="sample.pdf")

        assert store.records() == (initial,)
        assert not list(store.path.parent.glob(".applications.json.*"))
        run.advance(candidate.key, Checkpoint.DOWNLOADED, resume_path="sample.pdf")


def test_run_blocks_an_overlapping_process(store):
    script = """
import sys
from jobinja.storage import JsonApplicationStore, RunInProgress
try:
    with JsonApplicationStore(sys.argv[1]).run():
        pass
except RunInProgress:
    sys.exit(7)
"""
    command = [sys.executable, "-c", script, str(store.path)]
    with store.run() as run:
        run.register(application())
        assert subprocess.run(command, timeout=10).returncode == 7
        assert len(store.records()) == 1

    subprocess.run(command, timeout=10, check=True)


def test_invalid_store_is_not_overwritten(store):
    store.path.write_text("{}")
    with pytest.raises(InvalidStore):
        with store.run():
            pytest.fail("Invalid storage should prevent a run.")
    assert store.path.read_text() == "{}"
