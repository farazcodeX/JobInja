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
        ("jobinja:legacy-single-employer", "reporting", "app-1"),
        ("jobinja:legacy-single-employer", "data", "app-1"),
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


def test_corrected_cv_recovers_same_application_and_preserves_original(tmp_path, output):
    original = tmp_path / "original.pdf"
    corrupt = b"corrupt synthetic PDF"
    original.write_bytes(corrupt)
    manifest = _manifest(tmp_path, jobs=("data",))
    bundle = json.loads(manifest.read_text())
    posting = bundle["postings"][0]
    posting["rubric"]["criteria"][0]["weight"] = 75
    posting["rubric"]["criteria"].append(
        {"id": "automation", "requirement": "Show formal automation training", "weight": 25}
    )
    manifest.write_text(json.dumps(bundle))

    class MissingEvidenceProvider(FixtureProvider):
        def assess(self, instructions, input_json):
            response = json.loads(super().assess(instructions, input_json))
            response["criteria"].append({
                "criterion_id": "automation", "status": "insufficient_evidence", "evidence": "",
            })
            return json.dumps(response)

    provider = MissingEvidenceProvider()

    collect_and_report(load_bundle(manifest), **output, provider=provider)
    failed, = output["store"].records()
    assert (failed.checkpoint, failed.status, failed.evaluation) == (
        Checkpoint.DOWNLOADED, "failed", None,
    )
    archived = output["resume_root"] / failed.resume_path
    assert archived.read_bytes() == corrupt

    _pdf(original)
    report = collect_and_report(load_bundle(manifest), **output, provider=provider)
    recovered, = output["store"].records()
    assert recovered.application.key == failed.application.key
    assert recovered.checkpoint == Checkpoint.EXPORTED
    active = output["resume_root"] / recovered.resume_path
    assert active != archived
    assert archived.read_bytes() == corrupt
    assert active.read_bytes() == original.read_bytes()
    assert recovered.evaluation.score == 75
    assert recovered.evaluation.missing_criterion_ids == ("automation",)

    collect_and_report(load_bundle(manifest), **output, provider=provider)
    assert output["store"].records() == (recovered,)
    assert len(provider.rubrics) == 1
    workbook = load_workbook(report)
    try:
        assert workbook.active.max_row == 2
        assert workbook.active["E2"].value == 75
        assert workbook.active["G2"].value == "Show formal automation training"
        assert workbook.active["C2"].hyperlink.target.endswith(active.name)
    finally:
        workbook.close()


def test_completed_application_keeps_its_original_if_source_changes(tmp_path, output):
    original = tmp_path / "original.pdf"
    _pdf(original)
    manifest = _manifest(tmp_path, jobs=("data",))
    provider = FixtureProvider()
    report = collect_and_report(load_bundle(manifest), **output, provider=provider)
    completed, = output["store"].records()
    old_bytes = original.read_bytes()

    original.write_bytes(b"different synthetic bytes")
    for _ in range(2):
        collect_and_report(load_bundle(manifest), **output, provider=provider)
        flagged, = output["store"].records()
        assert flagged.checkpoint == Checkpoint.EXPORTED
        assert flagged.status == "needs_review"
        assert flagged.evaluation == completed.evaluation
        assert flagged.resume_path == completed.resume_path
        assert flagged.review_issue.reason.startswith("The incoming resume differs")

    workbook = load_workbook(report)
    try:
        assert workbook.active.max_row == 2
        assert workbook.active["I2"].value == "نیازمند بازبینی"
    finally:
        workbook.close()
    assert len(provider.rubrics) == 1
    assert {file.read_bytes() for file in output["resume_root"].iterdir()} == {old_bytes}

    original.write_bytes(old_bytes)
    collect_and_report(load_bundle(manifest), **output, provider=provider)
    assert output["store"].records() == (completed,)


def test_second_unreadable_version_still_fails_without_score(tmp_path, output):
    original = tmp_path / "original.pdf"
    manifest = _manifest(tmp_path, jobs=("data",))
    provider = FixtureProvider()
    filenames = set()
    for data in (b"first unreadable version", b"second unreadable version"):
        original.write_bytes(data)
        collect_and_report(load_bundle(manifest), **output, provider=provider)
        failed, = output["store"].records()
        assert (failed.checkpoint, failed.status, failed.evaluation) == (
            Checkpoint.DOWNLOADED, "failed", None,
        )
        archived = output["resume_root"] / failed.resume_path
        filenames.add(archived)
        assert archived.read_bytes() == data

    assert len(filenames) == 2
    assert {file.read_bytes() for file in filenames} == {
        b"first unreadable version", b"second unreadable version",
    }
    assert provider.rubrics == []


def test_recovery_keeps_checkpoint_when_source_changes_during_copy(tmp_path, output):
    original = tmp_path / "original.pdf"
    original.write_bytes(b"corrupt synthetic PDF")
    manifest = _manifest(tmp_path, jobs=("data",))
    collect_and_report(load_bundle(manifest), **output)
    failed, = output["store"].records()

    _pdf(original)
    item, = load_bundle(manifest)

    def inconsistent_copy(destination):
        destination.write_bytes(b"different bytes than those hashed")

    collect_and_report([replace(item, copy_resume=inconsistent_copy)], **output)
    retained, = output["store"].records()
    assert retained.resume_path == failed.resume_path
    assert retained.checkpoint == Checkpoint.DOWNLOADED
    assert retained.evaluation is None and retained.status == "failed"
    assert len(list(output["resume_root"].iterdir())) == 1

    collect_and_report(load_bundle(manifest), **output, provider=FixtureProvider())
    recovered, = output["store"].records()
    assert recovered.checkpoint == Checkpoint.EXPORTED


def test_interruption_after_publishing_corrected_file_is_retryable(tmp_path, output, monkeypatch):
    from os import replace as replace_file

    original = tmp_path / "original.pdf"
    original.write_bytes(b"corrupt synthetic PDF")
    manifest = _manifest(tmp_path, jobs=("data",))
    report = collect_and_report(load_bundle(manifest), **output)
    before_report = report.read_bytes()
    failed, = output["store"].records()
    _pdf(original)

    def interrupt_snapshot(source, destination):
        if destination == output["store"].path:
            raise OSError("simulated checkpoint interruption")
        return replace_file(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr("jobinja.storage.os.replace", interrupt_snapshot)
        with pytest.raises(OSError, match="checkpoint interruption"):
            collect_and_report(load_bundle(manifest), **output)

    assert output["store"].records() == (failed,)
    assert report.read_bytes() == before_report
    versions = set(output["resume_root"].iterdir())
    assert len(versions) == 2
    item, = load_bundle(manifest)
    duplicate_copy = Mock(side_effect=AssertionError("Already published bytes should be reused"))
    collect_and_report(
        [replace(item, copy_resume=duplicate_copy)], **output, provider=FixtureProvider()
    )
    duplicate_copy.assert_not_called()
    recovered, = output["store"].records()
    assert recovered.checkpoint == Checkpoint.EXPORTED
    assert recovered.resume_path != failed.resume_path
    assert set(output["resume_root"].iterdir()) == versions


@pytest.mark.parametrize("target_kind", ["symlink", "unexpected-bytes"])
def test_collection_refuses_to_replace_untrusted_archive_target(tmp_path, output, target_kind):
    original = tmp_path / "original.pdf"
    _pdf(original)
    items = load_bundle(_manifest(tmp_path, jobs=("data",)))
    store = output["store"]
    resume_root = output["resume_root"]
    report = collect_and_report(items, **output)
    record, = store.records()

    # Start a new store with an existing archive target, as after a write interruption.
    fresh = output | {"store": JsonApplicationStore(tmp_path / "fresh.json")}
    path = resume_root / record.resume_path
    path.unlink()
    replacement = tmp_path / "retained.bin"
    replacement.write_bytes(b"unexpected retained bytes")
    if target_kind == "symlink":
        path.symlink_to(replacement)
    else:
        path.write_bytes(replacement.read_bytes())

    assert collect_and_report(items, **fresh) == report
    blocked, = fresh["store"].records()
    assert blocked.checkpoint == Checkpoint.DISCOVERED and blocked.status == "failed"
    assert path.read_bytes() == replacement.read_bytes() == b"unexpected retained bytes"


def test_recovery_refuses_to_replace_a_successfully_extracted_resume(tmp_path, output):
    _pdf(tmp_path / "original.pdf")
    collect_and_report(load_bundle(_manifest(tmp_path, jobs=("data",))), **output)
    extracted, = output["store"].records()
    with output["store"].run() as run:
        with pytest.raises(ValueError, match="unresolved extraction issue"):
            run.replace_failed_resume(extracted.application.key, "replacement.pdf")
    assert output["store"].records() == (extracted,)


def test_recovery_accepts_existing_legacy_archive_and_distinct_application_ids(tmp_path, output):
    original = tmp_path / "original.pdf"
    corrupt = b"corrupt synthetic PDF"
    original.write_bytes(corrupt)
    manifest = _manifest(tmp_path, jobs=("data",))
    store = output["store"]
    resume_root = output["resume_root"]
    collect_and_report(load_bundle(manifest), **output)
    failed, = store.records()

    legacy_name = failed.resume_path.split("-", 1)[0] + ".pdf"
    (resume_root / failed.resume_path).rename(resume_root / legacy_name)
    old_snapshot = json.loads(store.path.read_text())
    old_snapshot["records"][0]["resume_path"] = legacy_name
    store.path.write_text(json.dumps(old_snapshot))

    bundle = json.loads(manifest.read_text())
    applicants = bundle["postings"][0]["applications"]
    applicants.append(applicants[0] | {"application_id": "app-2"})
    manifest.write_text(json.dumps(bundle))
    _pdf(original)
    collect_and_report(load_bundle(manifest), **output, provider=FixtureProvider())

    records = store.records()
    assert {record.application.application_id for record in records} == {"app-1", "app-2"}
    assert all(record.checkpoint == Checkpoint.EXPORTED for record in records)
    assert (resume_root / legacy_name).read_bytes() == corrupt
    assert len({record.resume_path for record in records}) == 2


def test_missing_downloaded_archive_does_not_change_checkpoint_or_issue(tmp_path, output):
    item, = load_bundle(_manifest(tmp_path, jobs=("data",)))
    store = output["store"]
    with store.run() as run:
        run.register(item.application)
        downloaded = run.advance(item.application.key, Checkpoint.DOWNLOADED,
                                 resume_path="missing.pdf")
    before = store.path.read_bytes()

    report = collect_and_report([item], **output, provider=FixtureProvider())

    assert store.path.read_bytes() == before
    assert store.records() == (downloaded,)
    workbook = load_workbook(report)
    try:
        assert workbook.active.max_row == 2
        assert workbook.active["C2"].value == "فایل رزومه در دسترس نیست"
        assert workbook.active["C2"].hyperlink is None
        assert workbook.active["I2"].value == "دانلودشده"
    finally:
        workbook.close()


def test_bundle_rejects_symlink_loop_with_a_sanitized_validation_error(tmp_path):
    (tmp_path / "loop.pdf").symlink_to("loop.pdf")
    path = _manifest(tmp_path, resume="loop.pdf", jobs=("data",))
    with pytest.raises(ValueError, match="Invalid resume path") as error:
        load_bundle(path)
    assert str(tmp_path) not in str(error.value)


@pytest.mark.parametrize(("invalid_field", "expected"), [
    ("application_id", "Field required"),
    ("description", "String should have at least 1 character"),
    ("weight", "Rubric weights must total 100"),
])
def test_bundle_rejects_invalid_identity_or_rubric(tmp_path, invalid_field, expected):
    path = _manifest(tmp_path, jobs=("data",))
    bundle = json.loads(path.read_text())
    posting, = bundle["postings"]
    if invalid_field == "application_id":
        del posting["applications"][0]["application_id"]
    elif invalid_field == "description":
        posting["rubric"]["description"] = " "
    else:
        posting["rubric"]["criteria"][0]["weight"] = 10
    path.write_text(json.dumps(bundle))
    with pytest.raises(ValueError, match=expected):
        load_bundle(path)


def test_evaluation_bound_to_a_different_application_is_rejected(tmp_path, output, monkeypatch):
    from jobinja.evaluation import evaluate_resume

    original = tmp_path / "original.pdf"
    _pdf(original)
    first, *_ = load_bundle(_manifest(tmp_path))
    provider = FixtureProvider()

    def wrongly_bound(text, rubric, provider, **kwargs):
        return evaluate_resume(text, rubric, provider, **kwargs).model_copy(update={
            "application_key": ("jobinja:synthetic-other-employer", first.application.job_id,
                                first.application.application_id),
        })

    monkeypatch.setattr("jobinja.collection.evaluate_resume", wrongly_bound)
    collect_and_report([first], **output, provider=provider)
    record, = output["store"].records()
    assert record.evaluation_status == "failed"
    assert record.evaluation is None and record.checkpoint == Checkpoint.EXTRACTED


def test_revoked_provider_approval_hides_previously_saved_score():
    from types import SimpleNamespace
    from jobinja.collection import _evaluation_block
    from jobinja.evaluation import Criterion, JobRubric

    rubric = JobRubric(
        job_id="synthetic-posting", version="v1", description="Synthetic description",
        criteria=(Criterion(id="skill", requirement="Synthetic skill", weight=100),),
    )
    record = SimpleNamespace(
        application=SimpleNamespace(job_description=rubric.description),
        evaluation=SimpleNamespace(rubric_version=rubric.version,
                                   rubric_fingerprint=rubric.fingerprint),
    )
    assert _evaluation_block(record, rubric, "The exact HR approval is missing.") == (
        "The exact HR approval is missing."
    )
    assert _evaluation_block(record, rubric, None) is None

    # Legacy results without a stored content fingerprint cannot prove which exact
    # rubric was scored, even if the human-readable version string is unchanged.
    legacy_record = SimpleNamespace(
        application=SimpleNamespace(job_description=rubric.description),
        evaluation=SimpleNamespace(rubric_version=rubric.version, rubric_fingerprint=None),
    )
    assert "rubric changed" in _evaluation_block(legacy_record, rubric, None).lower()


def test_manifest_import_without_hr_approval_records_blocked_without_score(tmp_path, output):
    from jobinja.jobinja_export import manifest_evaluation_block

    _pdf(tmp_path / "original.pdf")
    items = load_bundle(_manifest(tmp_path, jobs=("reporting",)))
    block = manifest_evaluation_block(items, "synthetic-model", None)
    assert block and "approval" in block.lower()

    collect_and_report(items, **output, provider=None, evaluation_block=block)
    record, = output["store"].records()
    assert record.evaluation_status == "blocked"
    assert record.current_evaluation is None
    assert record.evaluation is None
