from dataclasses import replace
import json
from pathlib import Path
from unittest.mock import Mock

from openpyxl import load_workbook
import pymupdf
import pytest

from jobinja.collection import collect_and_report
from jobinja.evaluation import EvaluationError
from jobinja.jobinja_export import load_bundle
from jobinja.storage import Checkpoint, JsonApplicationStore


TEXT = "Built Python reporting tools and automated checks for synthetic datasets."


def _manifest(root, *, resume="original.pdf", jobs=("reporting", "data")):
    postings = [
        {
            "title": f"عنوان {job_id}",
            "rubric": {
                "job_id": job_id, "version": "1", "description": f"Description for {job_id}",
                "criteria": [{"id": job_id, "requirement": "Reporting", "weight": 100}],
            },
            "applications": [{
                "application_id": "app-1", "candidate_name": "متقاضی نمونه",
                "resume_path": resume,
            }],
        }
        for job_id in jobs
    ]
    path = root / "bundle.json"
    path.write_text(json.dumps({"postings": postings}, ensure_ascii=False))
    return path


def _pdf(path):
    with pymupdf.open() as document:
        document.new_page().insert_text((72, 72), TEXT)
        document.save(path)


class FixtureProvider:
    name = "fixture"
    model = "test"

    def __init__(self):
        self.rubrics = []

    def assess(self, instructions, input_json):
        rubric = json.loads(input_json)["job_rubric"]
        self.rubrics.append(rubric)
        return json.dumps({
            "summary_fa": "متقاضی گزارش تهیه کرده است. رزومه تجربه مرتبط را نشان می‌دهد.",
            "score_reason_fa": "رزومه تجربه گزارش‌گیری را مستند می‌کند.",
            "criteria": [{
                "criterion_id": rubric["criteria"][0]["id"], "status": "met", "evidence": TEXT,
            }],
        })


@pytest.fixture
def output(tmp_path):
    return {
        "store": JsonApplicationStore(tmp_path / "out" / "applications.json"),
        "resume_root": tmp_path / "out" / "resumes",
        "report_path": tmp_path / "out" / "report.xlsx",
    }


def test_bundle_maps_jobs_and_preserves_originals_without_reprocessing(tmp_path, output):
    original = tmp_path / "original.pdf"
    _pdf(original)
    items = load_bundle(_manifest(tmp_path))
    provider = FixtureProvider()

    assert [item.application.key for item in items] == [
        ("jobinja", "reporting", "app-1"), ("jobinja", "data", "app-1"),
    ]
    assert items[0].application.candidate_name == items[1].application.candidate_name
    report = collect_and_report(items, **output, provider=provider)
    collect_and_report(items, **output, provider=provider)

    records = output["store"].records()
    assert len(records) == 2
    assert len({record.resume_path for record in records}) == 2
    assert all(record.checkpoint == Checkpoint.EXPORTED for record in records)
    assert [rubric["description"] for rubric in provider.rubrics] == [
        "Description for reporting", "Description for data",
    ]
    for record in records:
        saved = output["resume_root"] / record.resume_path
        assert saved.suffix == ".pdf"
        assert saved.read_bytes() == original.read_bytes()
    workbook = load_workbook(report)
    try:
        assert workbook.active.max_row == 3
    finally:
        workbook.close()


@pytest.mark.parametrize(("filename", "checkpoint", "status"), [
    ("original.txt", Checkpoint.DISCOVERED, "needs_review"),
    ("original.pdf", Checkpoint.DOWNLOADED, "failed"),
])
def test_unsupported_and_corrupt_originals(tmp_path, output, filename, checkpoint, status):
    (tmp_path / filename).write_text("synthetic malformed file")
    items = load_bundle(_manifest(tmp_path, resume=filename, jobs=("data",)))
    provider = FixtureProvider()
    collect_and_report(items, **output, provider=provider)
    record, = output["store"].records()
    assert (record.checkpoint, record.status) == (checkpoint, status)
    assert not provider.rubrics


def test_partial_download_and_evaluation_failures_are_retryable(tmp_path, output):
    _pdf(tmp_path / "original.pdf")
    item, = load_bundle(_manifest(tmp_path, jobs=("data",)))

    def interrupted(destination: Path):
        destination.write_bytes(b"partial")
        raise TimeoutError("simulated network error")

    download = Mock()

    def copy(destination):
        download()
        item.copy_resume(destination)

    collect_and_report([replace(item, copy_resume=interrupted)], **output)
    record, = output["store"].records()
    assert record.checkpoint == Checkpoint.DISCOVERED
    assert record.status == "failed"
    assert not list(output["resume_root"].iterdir())

    provider = Mock()
    provider.assess.side_effect = EvaluationError("simulated provider outage")
    collect_and_report([replace(item, copy_resume=copy)], **output, provider=provider)
    record, = output["store"].records()
    assert record.checkpoint == Checkpoint.EXTRACTED
    assert record.status == "failed"

    collect_and_report([replace(item, copy_resume=copy)], **output, provider=FixtureProvider())
    record, = output["store"].records()
    assert record.checkpoint == Checkpoint.EXPORTED
    assert record.issue is None
    download.assert_called_once()


def test_interrupted_listing_keeps_completed_checkpoints(tmp_path, output):
    _pdf(tmp_path / "original.pdf")
    items = load_bundle(_manifest(tmp_path))

    def interrupted_listing():
        yield items[0]
        raise ConnectionError("simulated listing interruption")

    provider = FixtureProvider()
    with pytest.raises(ConnectionError):
        collect_and_report(interrupted_listing(), **output, provider=provider)
    record, = output["store"].records()
    assert record.checkpoint == Checkpoint.EVALUATED

    collect_and_report(items, **output, provider=provider)
    assert len(provider.rubrics) == 2
    assert len(output["store"].records()) == 2


def test_manifest_rejects_duplicate_posting_and_escaping_resume_paths(tmp_path):
    with pytest.raises(ValueError, match="single job description"):
        load_bundle(_manifest(tmp_path, jobs=("data", "data")))
    with pytest.raises(ValueError, match="inside"):
        load_bundle(_manifest(tmp_path, resume="../outside.pdf", jobs=("data",)))


def test_local_import_without_provider_prepares_text_for_later_evaluation(tmp_path, output):
    original = tmp_path / "original.pdf"
    _pdf(original)
    items = load_bundle(_manifest(tmp_path, jobs=("data",)))
    collect_and_report(items, **output)
    record, = output["store"].records()
    assert record.checkpoint == Checkpoint.EXTRACTED
    assert record.extracted_text == TEXT
    original.unlink()
    collect_and_report(items, **output, provider=FixtureProvider())
    record, = output["store"].records()
    assert record.checkpoint == Checkpoint.EXPORTED
