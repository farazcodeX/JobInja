import json

import pytest
from openpyxl import load_workbook

from jobinja.demo import _check_demo_directory, run_demo
from jobinja.storage import Application, JsonApplicationStore, JsonWorkflowStore, ReviewStage


def test_demo_runner_creates_only_synthetic_records_and_report(tmp_path):
    report = run_demo(tmp_path / "demo")
    assert report.is_file()
    workbook = load_workbook(report, read_only=True, data_only=True)
    try:
        assert workbook.active.max_row == 3
        assert workbook.active["A2"].value == "نمونه یک"
        assert workbook.active["A3"].value == "نمونه دو"
        assert workbook.active["E2"].value is not None
    finally:
        workbook.close()
    # A controlled repeat must reuse the isolated fixture store and remain idempotent.
    run_demo(tmp_path / "demo")
    records = JsonApplicationStore(tmp_path / "demo" / "demo-applications.json").records()
    assert len(records) == 2
    assert all(record.application.source == "fixture" for record in records)
    assert not (tmp_path / "demo" / "applications.json").exists()


def test_demo_refuses_directory_with_real_mode_store(tmp_path):
    target = tmp_path / "unsafe-demo"
    target.mkdir()
    (target / "applications.json").write_text('{"records":[]}', encoding="utf-8")
    with pytest.raises(ValueError, match="isolated demo directory"):
        _check_demo_directory(target)


def test_demo_refuses_non_fixture_records(tmp_path):
    target = tmp_path / "unsafe-demo"
    target.mkdir()
    store = JsonApplicationStore(target / "demo-applications.json")
    with store.run() as run:
        run.register(Application(
            source="jobinja", employer_id="private-employer", job_id="private-job",
            application_id="private-app", candidate_name="Private Candidate",
            job_title="Private Role", job_description=None,
        ))
    with pytest.raises(ValueError, match="non-fixture"):
        _check_demo_directory(target)



def test_demo_refuses_redirected_resume_archive(tmp_path):
    target = tmp_path / "demo"
    target.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (target / "resumes").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation is unavailable on this platform.")
    with pytest.raises(ValueError, match="redirected storage"):
        _check_demo_directory(target)


def test_demo_allows_its_own_persisted_scan_history(tmp_path):
    target = tmp_path / "demo"
    run_demo(target)
    (target / "demo-scans.json").write_text("{}", encoding="utf-8")
    (target / "demo-scans.lock").write_text("", encoding="utf-8")
    _check_demo_directory(target)


def test_demo_allows_its_own_persisted_workflow_but_rejects_real_workflow(tmp_path):
    target = tmp_path / "demo"
    run_demo(target)
    JsonWorkflowStore(target / "demo-workflow.json").update(
        "a" * 64, ReviewStage.SHORTLISTED, "synthetic note",
    )
    _check_demo_directory(target)

    (target / "workflow.json").write_text('{"version":1,"entries":{}}', encoding="utf-8")
    with pytest.raises(ValueError, match="isolated demo directory"):
        _check_demo_directory(target)
