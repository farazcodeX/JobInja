from datetime import datetime
from io import BytesIO
import json
from jobinja.evaluation import JobRubric

from threading import Event
import time

from openpyxl import load_workbook
import pymupdf
import pytest

from jobinja.api import create_app
from jobinja.demo import run_demo
from jobinja.storage import Application, Checkpoint, JsonApplicationStore


AUTH = {"Authorization": "Bearer synthetic-test-token"}


def approved(path, rubrics, model, provider="openai"):
    path.write_text(json.dumps({"schema_version": 2, "approvals": [
        dict(employer_id="synthetic-employer", job_id=r.job_id, version=r.version,
             fingerprint=r.fingerprint, provider=provider, model=model,
             approved_by="Synthetic HR", approved_at="2026-01-01T10:00:00Z")
        for r in rubrics]}))
    path.chmod(0o600)
    return path


@pytest.fixture
def settings(tmp_path):
    return {"API_TOKEN": "synthetic-test-token", "DATA_DIR": tmp_path / "out",
            "MANIFEST": None, "OPENAI_MODEL": None, "GEMINI_MODEL": None, "HR_SHARE": None}


def _manifest(root, *, original_exists=True):
    path = root / "resume.pdf"
    if original_exists:
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), "A synthetic resume describing automated reporting experience.")
            pdf.save(path)
    manifest = root / "bundle.json"
    manifest.write_text(json.dumps({"postings": [{
        "title": "Synthetic reporting",
        "rubric": {"job_id": "reporting", "version": "1", "description": "Build reports.",
                   "criteria": [{"id": "reports", "requirement": "Reporting", "weight": 100}]},
        "applications": [{"application_id": "one", "candidate_name": "Synthetic applicant",
                          "resume_path": path.name}],
    }]}))
    return manifest


def _wait(client, location):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get(location, headers=AUTH)
        assert response.status_code == 200
        run = response.get_json()
        if run["status"] != "running":
            return run
        time.sleep(0.01)
    pytest.fail("Background scan did not finish.")


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/api/dashboard"),
    ("GET", "/api/applications"),
    ("GET", "/api/applications/any"),
    ("PATCH", "/api/applications/any/workflow"),
    ("GET", "/api/jobs"),
    ("GET", "/api/pipeline"),
    ("POST", "/api/scan"),
    ("GET", "/api/scan/status"),
    ("GET", "/api/export"),
    ("GET", "/api/resumes/any"),
    ("GET", "/api/scans"),
    ("GET", "/api/scans/synthetic-run"),
    ("GET", "/api/evaluations"),
    ("GET", "/api/rubric"),
    ("GET", "/api/reports"),
    ("GET", "/api/system/health"),
    ("GET", "/api/operations"),
    ("GET", "/api/operations/support"),
    ("POST", "/api/operations/probe/demo"),
    ("POST", "/api/operations/probe/browser"),
])
def test_routes_require_authorization(settings, method, path):
    with create_app(settings).test_client() as client:
        for headers in ({}, {"Authorization": "Bearer"},
                        {"Authorization": "Basic synthetic-test-token"},
                        {"Authorization": "Bearer incorrect"}):
            response = client.open(path, method=method, headers=headers)
            assert response.status_code == 401
            assert response.headers["WWW-Authenticate"] == "Bearer"
            assert response.headers["Cache-Control"] == "no-store"


def test_api_refuses_to_start_without_token(settings):
    with pytest.raises(RuntimeError, match="JOBINJA_API_TOKEN"):
        create_app(settings | {"API_TOKEN": None})


def test_dashboard_listing_details_and_downloads(settings):
    path = settings["DATA_DIR"]
    run_demo(path)
    (path / "demo-applications.json").rename(path / "applications.json")

    with create_app(settings | {"DEMO_MODE": True}).test_client() as client:
        stats = client.get("/api/dashboard", headers=AUTH).json
        assert stats == {"posting_count": 2, "total_applications": 2, "analyzed_applications": 2,
                         "new_applications": 0, "pending_applications": 0,
                         "average_score": 100, "statuses": {"exported": 2},
                         "review_stages": {"new": 2, "reviewing": 0, "shortlisted": 0,
                                           "rejected": 0, "hired": 0, "on_hold": 0,
                                           "needs_hr_review": 0}}
        response = client.get("/api/applications", headers=AUTH, query_string={
            "q": "نمونه", "job_id": "data", "job_title": "داده",
            "status": "exported", "sort": "score_desc",
        })
        assert response.json["total"] == 1
        item = response.json["applications"][0]
        details = client.get(f"/api/applications/{item['id']}", headers=AUTH).json
        assert details["job_id"] == "data"
        assert details["evaluation"]["summary_fa"].startswith("متقاضی")
        assert "extracted_text" not in details
        assert "resume_path" not in details
        assert details["resume_metadata"]["file_type"] == "DOCX"
        assert details["resume_metadata"]["size_bytes"] > 0
        assert details["resume_metadata"]["archived_at"].endswith("+00:00")
        assert client.get(details["resume_url"], environ_base={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403
        with create_app(settings).test_client() as protected:
            assert protected.get(details["resume_url"]).status_code == 401

        with client.get(details["resume_url"], headers=AUTH) as resume:
            assert resume.status_code == 200
            assert resume.data.startswith(b"PK")
            assert "attachment" in resume.headers["Content-Disposition"]
            assert resume.headers["Cache-Control"] == "no-store"
        with client.get("/api/export", headers=AUTH) as report:
            assert report.status_code == 200
            workbook = load_workbook(BytesIO(report.data))
            try:
                assert workbook.active.max_row == 3
            finally:
                workbook.close()


def test_application_listing_paginates_and_validates_bounds(settings):
    path = settings["DATA_DIR"]
    run_demo(path)
    (path / "demo-applications.json").rename(path / "applications.json")
    with create_app(settings).test_client() as client:
        first = client.get("/api/applications", headers=AUTH, query_string={"limit": 1, "offset": 0})
        second = client.get("/api/applications", headers=AUTH, query_string={"limit": 1, "offset": 1})
        assert first.status_code == second.status_code == 200
        assert first.json["total"] == second.json["total"] == 2
        assert first.json["limit"] == second.json["limit"] == 1
        assert first.json["offset"] == 0 and second.json["offset"] == 1
        assert first.json["has_more"] is True and second.json["has_more"] is False
        assert first.json["applications"][0]["id"] != second.json["applications"][0]["id"]
        assert set(first.json["job_titles"]) == {"کارشناس گزارش‌گیری", "کارشناس داده"}
        assert client.get("/api/applications?limit=101", headers=AUTH).status_code == 400
        assert client.get("/api/applications?offset=-1", headers=AUTH).status_code == 400
        assert client.get("/api/applications?limit=bad", headers=AUTH).status_code == 400


def test_job_postings_and_persistent_hr_pipeline(settings):
    path = settings["DATA_DIR"]
    run_demo(path)
    (path / "demo-applications.json").rename(path / "applications.json")
    app_config = settings | {"DEMO_MODE": True}

    with create_app(app_config).test_client() as client:
        applications = client.get("/api/applications", headers=AUTH).json["applications"]
        assert len(applications) == 2
        application_id = applications[0]["id"]
        assert applications[0]["review_stage"] == "new"

        jobs = client.get("/api/jobs", headers=AUTH).json
        assert jobs["total"] == 2
        assert {row["job_title"] for row in jobs["jobs"]} == {
            "کارشناس گزارش‌گیری", "کارشناس داده",
        }
        assert all(row["posting_status"] == "not_reported" for row in jobs["jobs"])

        pipeline = client.get("/api/pipeline", headers=AUTH).json
        assert pipeline["total"] == 2
        assert next(row for row in pipeline["stages"] if row["stage"] == "new")["count"] == 2

        changed = client.patch(
            f"/api/applications/{application_id}/workflow", headers=AUTH,
            json={"stage": "shortlisted", "note": "برای مصاحبه فنی"},
        )
        assert changed.status_code == 200
        assert changed.json["stage"] == "shortlisted"

        details = client.get(f"/api/applications/{application_id}", headers=AUTH).json
        assert details["review_stage"] == "shortlisted"
        assert details["workflow_note"] == "برای مصاحبه فنی"
        filtered = client.get(
            "/api/applications", headers=AUTH, query_string={"review_stage": "shortlisted"},
        ).json
        assert filtered["total"] == 1
        assert filtered["applications"][0]["id"] == application_id
        assert client.get("/api/applications?review_stage=unknown", headers=AUTH).status_code == 400
        assert client.patch(
            f"/api/applications/{application_id}/workflow", headers=AUTH,
            json={"stage": "not-a-stage"},
        ).status_code == 400

    # The HR-owned state survives application recreation and remains separate
    # from the source processing checkpoint.
    with create_app(app_config).test_client() as client:
        details = client.get(f"/api/applications/{application_id}", headers=AUTH).json
        assert details["review_stage"] == "shortlisted"
        assert details["status"] in {"exported", "evaluated"}




def test_application_listing_sorts_by_applied_date_and_keeps_undated_last(settings):
    store = JsonApplicationStore(settings["DATA_DIR"] / "applications.json")
    with store.run() as run:
        for application_id, candidate_name, applied_at in (
            ("older", "Older applicant", "2026-01-01T10:00:00+00:00"),
            ("newer", "Newer applicant", "2026-02-01T10:00:00+00:00"),
            ("undated", "Undated applicant", None),
        ):
            run.register(Application(
                source="fixture", job_id="synthetic-job", application_id=application_id,
                candidate_name=candidate_name, job_title="Synthetic role",
                job_description="Synthetic description",
                applied_at=datetime.fromisoformat(applied_at) if applied_at else None,
            ))
    with create_app(settings, store=store).test_client() as client:
        newest = client.get("/api/applications", headers=AUTH)
        oldest = client.get("/api/applications", headers=AUTH, query_string={"sort":"date_asc"})
        assert [row["candidate_name"] for row in newest.json["applications"]] == [
            "Newer applicant", "Older applicant", "Undated applicant"
        ]
        assert [row["candidate_name"] for row in oldest.json["applications"]] == [
            "Older applicant", "Newer applicant", "Undated applicant"
        ]

def test_browser_intake_does_not_initialize_external_ai_by_default(settings, monkeypatch):
    from jobinja.scans import ScanOutcome

    def forbidden(*args, **kwargs):
        pytest.fail("A browser scan must not initialize an external provider by default.")

    def collect(*args, **kwargs):
        assert args[3] is None
        assert "explicit HR authorization" in kwargs["evaluation_block"]
        return ScanOutcome(1, "evaluation_blocked", collection_counts={"discovered": 1})

    monkeypatch.delenv("JOBINJA_BROWSER_AI_AUTHORIZED", raising=False)
    monkeypatch.setattr("jobinja.api.GeminiProvider", forbidden)
    monkeypatch.setattr("jobinja.daily.run_daily", collect)
    config = settings | {"EMPLOYER_CONTRACT": "private.json", "BROWSER_STATE": "profile",
                         "GEMINI_MODEL": "synthetic"}
    with create_app(config).test_client() as client:
        start = client.post("/api/scan", headers=AUTH)
        run = _wait(client, start.headers["Location"])
        assert run["status"] == "partial"
        assert run["collection_counts"] == {"discovered": 1}



def test_browser_intake_initializes_gemini_only_after_explicit_authorization(settings, monkeypatch, tmp_path):
    from jobinja.scans import ScanOutcome

    provider = object()
    initialized = []

    def make_provider(model):
        initialized.append(model)
        return provider

    def collect(*args, **kwargs):
        assert args[3] is provider
        assert kwargs["evaluation_block"] is None
        return ScanOutcome()

    monkeypatch.setenv("JOBINJA_BROWSER_AI_AUTHORIZED", "1")
    monkeypatch.setattr("jobinja.api.GeminiProvider", make_provider)
    monkeypatch.setattr("jobinja.daily.run_daily", collect)
    from jobinja.evaluation import Criterion, JobRubric

    rubric = JobRubric(
        job_id="synthetic-posting", version="hr-approved-1",
        description="Build synthetic Python reporting tools.",
        criteria=(Criterion(id="python", requirement="Python reporting", weight=100),),
    )
    contract = tmp_path / "private-contract.json"
    contract.write_text(json.dumps({"employer_id": "synthetic-employer", "navigation": {"rubrics": {
        rubric.job_id: rubric.model_dump(mode="json")
    }}}), encoding="utf-8")
    approvals = tmp_path / "rubric-approvals.json"
    approvals.write_text(json.dumps({"schema_version": 2, "approvals": [{
        "employer_id": "synthetic-employer", "job_id": rubric.job_id, "version": rubric.version,
        "fingerprint": rubric.fingerprint, "provider": "gemini",
        "model": "hr-approved-fixture-model", "approved_by": "Synthetic HR approver",
        "approved_at": "2026-12-01T10:00:00Z",
    }]}), encoding="utf-8")
    approvals.chmod(0o600)
    config = settings | {
        "EMPLOYER_CONTRACT": str(contract),
        "RUBRIC_APPROVALS": str(approvals),
        "BROWSER_STATE": "private-profile",
        "GEMINI_MODEL": "hr-approved-fixture-model",
    }
    with create_app(config).test_client() as client:
        start = client.post("/api/scan", headers=AUTH)
        run = _wait(client, start.headers["Location"])
        assert run["status"] == "completed"
    assert initialized == ["hr-approved-fixture-model"]


def test_scan_runs_bundle_and_reuses_saved_records(settings, tmp_path):
    manifest = _manifest(tmp_path)
    with create_app(settings | {"MANIFEST": manifest}).test_client() as client:
        ids = []
        for _ in range(2):
            started = client.post("/api/scan", headers=AUTH)
            assert started.status_code == 202
            run = _wait(client, started.headers["Location"])
            assert run["status"] == "partial"
            assert run["applications_with_issues"] == 1
            ids.append(run["run_id"])
        assert len(set(ids)) == 2
        assert client.get("/api/scan/status", headers=AUTH, query_string={"run_id": ids[0]}).json[
            "status"] == "partial"
        assert client.get("/api/applications", headers=AUTH).json["total"] == 1




def test_scan_detail_endpoint_returns_persisted_run_and_404(settings, tmp_path):
    manifest = _manifest(tmp_path, original_exists=False)
    with create_app(settings | {"MANIFEST": manifest}).test_client() as client:
        started = client.post("/api/scan", headers=AUTH)
        assert started.status_code == 202
        completed = _wait(client, started.headers["Location"])
        run_id = completed["run_id"]

        detail = client.get(f"/api/scans/{run_id}", headers=AUTH)
        assert detail.status_code == 200
        assert detail.json["run_id"] == run_id
        assert detail.json["status"] == "partial"
        assert detail.json["source"] == "real"
        assert detail.json["started_at"]
        assert detail.json["finished_at"]
        assert client.get("/api/scans/missing", headers=AUTH).status_code == 404

def test_scan_rejects_an_overlapping_request(settings, tmp_path, monkeypatch):
    manifest = _manifest(tmp_path)
    entered, release = Event(), Event()

    def hold_scan(*args, **kwargs):
        entered.set()
        assert release.wait(5)

    monkeypatch.setattr("jobinja.api.collect_and_report", hold_scan)
    with create_app(settings | {"MANIFEST": manifest}).test_client() as client:
        started = client.post("/api/scan", headers=AUTH)
        try:
            assert entered.wait(5)
            busy = client.post("/api/scan", headers=AUTH)
            assert busy.status_code == 409
            assert busy.json["run_id"] == started.json["run_id"]
        finally:
            release.set()
        assert _wait(client, started.headers["Location"])["status"] == "completed"


def test_scan_reports_review_and_failed_runs(settings, tmp_path):
    manifest = _manifest(tmp_path, original_exists=False)
    with create_app(settings | {"MANIFEST": manifest}).test_client() as client:
        started = client.post("/api/scan", headers=AUTH)
        issues = _wait(client, started.headers["Location"])
        assert (issues["status"], issues["applications_with_issues"]) == ("partial", 1)

        manifest.write_text("invalid payload with private data")
        started = client.post("/api/scan", headers=AUTH)
        failure = _wait(client, started.headers["Location"])
        assert failure["status"] == "failed"
        assert "private data" not in str(failure)


def test_scan_reports_busy_when_another_writer_holds_store(settings, tmp_path):
    manifest = _manifest(tmp_path)
    store = JsonApplicationStore(settings["DATA_DIR"] / "applications.json")
    with create_app(settings | {"MANIFEST": manifest}).test_client() as client, store.run():
        started = client.post("/api/scan", headers=AUTH)
        assert _wait(client, started.headers["Location"])["status"] == "busy"


def test_empty_api_and_missing_resources(settings):
    with create_app(settings).test_client() as client:
        assert client.get("/api/dashboard", headers=AUTH).json["average_score"] is None
        assert client.get("/api/scan/status", headers=AUTH).json == {"status": "idle"}
        assert client.post("/api/scan", headers=AUTH).status_code == 503
        assert client.get("/api/scan/status?run_id=missing", headers=AUTH).status_code == 404
        assert client.get("/api/applications/missing", headers=AUTH).status_code == 404
        assert client.get("/api/export", headers=AUTH).status_code == 404
        assert client.get("/api/applications?sort=wrong", headers=AUTH).status_code == 400


def test_resume_cannot_escape_storage_directory(settings):
    store = JsonApplicationStore(settings["DATA_DIR"] / "applications.json")
    application = Application(source="fixture", job_id="sample", application_id="one",
                              candidate_name="Synthetic", job_title="Sample", job_description="Role")
    with store.run() as run:
        run.register(application)
        run.advance(application.key, Checkpoint.DOWNLOADED, resume_path="../outside.pdf")
    (settings["DATA_DIR"] / "outside.pdf").write_bytes(b"synthetic outside file")
    with create_app(settings).test_client() as client:
        items = client.get("/api/applications", headers=AUTH).json["applications"]
        assert items[0]["resume_available"] is False
        detail = client.get(f"/api/applications/{items[0]['id']}", headers=AUTH).json
        assert detail["resume_available"] is False and detail["resume_url"] is None
        assert client.get(f"/api/resumes/{items[0]['id']}", headers=AUTH).status_code == 404


def test_dashboard_shell_is_public_without_exposing_credentials_or_records(settings):
    with create_app(settings).test_client() as client:
        page = client.get("/")
        assert page.status_code == 200
        assert 'lang="fa" dir="rtl"' in page.get_data(as_text=True)
        assert settings["API_TOKEN"] not in page.get_data(as_text=True)
        assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
        assert client.get("/static/dashboard.js").status_code == 200
        assert client.get("/static/dashboard.css").status_code == 200
        assert client.get("/api/applications").status_code == 401


def test_demo_app_runs_the_scored_pipeline_twice(tmp_path, monkeypatch):
    from jobinja.demo import create_demo_app

    monkeypatch.setenv("JOBINJA_API_TOKEN", "synthetic-test-token")
    output = tmp_path / "demo"
    store = JsonApplicationStore(output / "demo-applications.json")

    assert not store.records()
    with create_demo_app(output).test_client() as client:
        assert client.get("/api/dashboard", headers=AUTH).json["total_applications"] == 2
        for _ in range(2):
            started = client.post("/api/scan", headers=AUTH)
            assert started.status_code == 202
            assert _wait(client, started.headers["Location"])["status"] == "completed"

        stats = client.get("/api/dashboard", headers=AUTH).json
        assert stats["total_applications"] == stats["analyzed_applications"] == 2
        records = store.records()
        assert {record.application.job_id for record in records} == {"reporting", "data"}
        assert all(record.checkpoint == Checkpoint.EXPORTED for record in records)
        assert all(record.evaluation.provider == "fixture" for record in records)
        assert {str(record.resume_path).rsplit(".", 1)[-1] for record in records} == {"pdf", "docx"}


def test_demo_refuses_to_use_bundle_import_directory(tmp_path):
    imported = tmp_path / "applications.json"
    imported.write_text("existing data")

    with pytest.raises(ValueError, match="isolated demo directory"):
        run_demo(tmp_path)

    assert imported.read_text() == "existing data"
    assert not (tmp_path / "report.xlsx").exists()


def test_resume_availability_tracks_removal_and_restoration(settings):
    output = settings["DATA_DIR"]
    run_demo(output)
    (output / "demo-applications.json").rename(output / "applications.json")

    with create_app(settings).test_client() as client:
        records = client.get("/api/applications", headers=AUTH).json["applications"]
        selected = next(record for record in records if record["job_id"] == "reporting")
        detail_url = f"/api/applications/{selected['id']}"
        detail = client.get(detail_url, headers=AUTH).json
        resume_url = detail["resume_url"]
        assert selected["resume_available"] and detail["resume_available"]
        with client.get(resume_url, headers=AUTH) as response:
            original = response.data
            assert response.status_code == 200 and original.startswith(b"%PDF")
        path, = (output / "resumes").glob("*.pdf")
        path.unlink()

        unavailable = client.get(detail_url, headers=AUTH).json
        assert unavailable["resume_available"] is False
        assert unavailable["resume_url"] is None
        listing = client.get("/api/applications?job_id=reporting", headers=AUTH).json
        assert listing["applications"][0]["resume_available"] is False
        missing = client.get(resume_url, headers=AUTH)
        assert missing.status_code == 404
        assert str(output) not in missing.get_data(as_text=True)

        path.write_bytes(original)
        restored = client.get(detail_url, headers=AUTH).json
        assert restored["resume_available"] is True and restored["resume_url"] == resume_url
        assert client.get("/api/resumes/not-an-application", headers=AUTH).status_code == 404


def test_download_returns_404_if_file_disappears_during_response(settings, monkeypatch):
    output = settings["DATA_DIR"]
    run_demo(output)
    (output / "demo-applications.json").rename(output / "applications.json")

    def vanished(*args, **kwargs):
        raise FileNotFoundError("synthetic private path")

    with create_app(settings).test_client() as client:
        records = client.get("/api/applications", headers=AUTH).json["applications"]
        detail = client.get(f"/api/applications/{records[0]['id']}", headers=AUTH).json
        monkeypatch.setattr("jobinja.api.send_file", vanished)
        response = client.get(detail["resume_url"], headers=AUTH)
        assert response.status_code == 404
        assert response.json == {"error": "Resume not available."}


def test_scan_surfaces_conflict_after_successful_extraction(settings, tmp_path):
    manifest = _manifest(tmp_path)
    with create_app(settings | {"MANIFEST": manifest}).test_client() as client:
        started = client.post("/api/scan", headers=AUTH)
        assert _wait(client, started.headers["Location"])["status"] == "partial"

        (tmp_path / "resume.pdf").write_bytes(b"synthetic conflicting replacement")
        started = client.post("/api/scan", headers=AUTH)
        run = _wait(client, started.headers["Location"])
        assert (run["status"], run["applications_with_issues"]) == ("partial", 1)
        item, = client.get("/api/applications", headers=AUTH).json["applications"]
        detail = client.get(f"/api/applications/{item['id']}", headers=AUTH).json
        assert item["status"] == "needs_review"
        assert detail["issue"]["reason"].startswith("The incoming resume differs")
        with client.get(detail["resume_url"], headers=AUTH) as response:
            assert response.data.startswith(b"%PDF")


def test_scan_refreshes_mixed_resume_links_and_keeps_saved_applications(tmp_path, monkeypatch):
    from jobinja.demo import create_demo_app

    monkeypatch.setenv("JOBINJA_API_TOKEN", "synthetic-test-token")
    output = tmp_path / "demo"
    run_demo(output)
    store = JsonApplicationStore(output / "demo-applications.json")
    original, = (output / "resumes").glob("*.pdf")
    saved_pdf = original.read_bytes()
    snapshot = store.path.read_bytes()

    with create_demo_app(output).test_client() as client:
        for missing in (True, False):
            if missing:
                original.unlink()
            else:
                original.write_bytes(saved_pdf)
            scan = client.post("/api/scan", headers=AUTH)
            assert scan.status_code == 202
            assert _wait(client, scan.headers["Location"])["status"] == "completed"
            with client.get("/api/export", headers=AUTH) as response:
                assert response.status_code == 200
                workbook = load_workbook(BytesIO(response.data))
                try:
                    sheet = workbook.active
                    assert sheet.max_row == 3
                    assert [sheet["E2"].value, sheet["E3"].value] == [100, 100]
                    assert sheet["C3"].hyperlink.target.endswith(".docx")
                    if missing:
                        assert sheet["C2"].value == "فایل رزومه در دسترس نیست"
                        assert sheet["C2"].hyperlink is None
                    else:
                        assert sheet["C2"].hyperlink.target.endswith(".pdf")
                finally:
                    workbook.close()
            assert store.path.read_bytes() == snapshot
            assert client.get("/api/applications", headers=AUTH).json["total"] == 2


def test_dashboard_icon_probe_is_handled(settings):
    with create_app(settings).test_client() as client:
        assert client.get("/favicon.ico").status_code == 204


def test_workbook_disappearing_during_download_returns_404(settings, monkeypatch):
    output = settings["DATA_DIR"]
    run_demo(output)
    (output / "demo-applications.json").rename(output / "applications.json")

    def removed(*args, **kwargs):
        raise FileNotFoundError("synthetic private path")

    monkeypatch.setattr("jobinja.api.send_file", removed)
    with create_app(settings).test_client() as client:
        response = client.get("/api/export", headers=AUTH)
        assert response.status_code == 404
        assert response.json == {"error": "Report not available."}


def test_malformed_snapshot_returns_generic_storage_error(settings):
    output = settings["DATA_DIR"]
    output.mkdir(mode=0o700)
    (output / "applications.json").write_text("synthetic private input")
    with create_app(settings).test_client() as client:
        response = client.get("/api/applications", headers=AUTH)
        assert response.status_code == 503
        assert response.json == {"error": "Application data is temporarily unavailable."}


def approved_settings(settings, manifest, provider="openai"):
    rubric = JobRubric.model_validate(json.loads(manifest.read_text())["postings"][0]["rubric"])
    return settings | {"EMPLOYER_ID": "synthetic-employer", "RUBRIC_APPROVALS":
        approved(manifest.parent / "registry.json", [rubric], "synthetic", provider)}

class SyntheticManifestProvider:
    name, model = "openai", "synthetic"

    def __init__(self, fails=False):
        self.fails = fails
        self.calls = 0

    def assess(self, instructions, input_json):
        from jobinja.evaluation import EvaluationError

        self.calls += 1
        if self.fails:
            raise EvaluationError("private provider response")
        payload = json.loads(input_json)
        assert payload["job_rubric"]["job_id"] == "reporting"
        assert payload["job_rubric"]["description"] == "Build reports."
        return json.dumps({
            "summary_fa": "متقاضی گزارش آماده کرده است. تجربه مرتبط در متن آمده است.",
            "score_reason_fa": "سابقه گزارش‌گیری مستند است.",
            "criteria": [{"criterion_id": "reports", "status": "met",
                          "evidence": "automated reporting experience"}],
        })


@pytest.mark.parametrize("configured_share", [False, True])
def test_manifest_evaluation_and_authorized_publication(settings, tmp_path, monkeypatch, configured_share):
    from urllib.parse import unquote

    manifest = _manifest(tmp_path)
    share = tmp_path / "authorized-hr"
    if configured_share:
        share.mkdir()
    settings = approved_settings(settings, manifest)
    provider = SyntheticManifestProvider()
    monkeypatch.setattr("jobinja.openai_provider.OpenAIEvaluationProvider", lambda _: provider)
    app = create_app(settings | {"MANIFEST": manifest, "OPENAI_MODEL": "synthetic",
                                 "HR_SHARE": share if configured_share else None})
    with app.test_client() as client:
        for _ in range(2):
            run = _wait(client, client.post("/api/scan", headers=AUTH).headers["Location"])
            assert run["status"] == "completed"
        summary, = client.get("/api/applications", headers=AUTH).json["applications"]
        assert summary["score"] == 100
        assert summary["evaluation_status"] == "completed"
    assert provider.calls == 1
    output = share if configured_share else settings["DATA_DIR"]
    workbook = load_workbook(output / "report.xlsx")
    try:
        assert workbook.active.max_row == 2
        link = workbook.active["C2"].hyperlink.target
        assert (output / unquote(link)).read_bytes() == (tmp_path / "resume.pdf").read_bytes()
    finally:
        workbook.close()
    assert share.exists() == configured_share


@pytest.mark.parametrize("condition,expected_status,reason", [
    ("gemini_key", "blocked", "GEMINI_API_KEY"),
    ("rubric", "blocked", "HR-approved rubric"),
    ("failure", "failed", "Review the provider"),
])
def test_manifest_incomplete_evaluations_are_visible_and_never_complete(
    settings, tmp_path, monkeypatch, condition, expected_status, reason,
):
    manifest = _manifest(tmp_path)
    config = approved_settings(settings, manifest, "gemini" if condition=="gemini_key" else "openai") | {"MANIFEST": manifest}
    if condition == "gemini_key":
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        config["GEMINI_MODEL"] = "synthetic"
    if condition == "rubric":
        payload = json.loads(manifest.read_text())
        posting, = payload["postings"]
        posting.update(job_id="reporting", description=posting.pop("rubric")["description"])
        manifest.write_text(json.dumps(payload))
    if condition == "failure":
        monkeypatch.setattr("jobinja.openai_provider.OpenAIEvaluationProvider",
                            lambda _: SyntheticManifestProvider(fails=True))
        config["OPENAI_MODEL"] = "synthetic"

    with create_app(config).test_client() as client:
        run = _wait(client, client.post("/api/scan", headers=AUTH).headers["Location"])
        assert (run["status"], run["applications_with_issues"]) == ("partial", 1)
        if expected_status == "blocked":
            assert reason in run["error"]
        item, = client.get("/api/applications", headers=AUTH).json["applications"]
        assert (item["score"], item["evaluation_status"]) == (None, expected_status)
        detail = client.get(f"/api/applications/{item['id']}", headers=AUTH).json
        assert detail["evaluation"] is None and reason in detail["evaluation_reason"]
        assert client.get("/api/dashboard", headers=AUTH).json["pending_applications"] == 1
        workbook = load_workbook(BytesIO(client.get("/api/export", headers=AUTH).data))
        try:
            assert workbook.active["E2"].value is None
            assert workbook.active["J2"].value == {
                "blocked": "نیازمند تنظیمات", "failed": "ارزیابی ناموفق",
            }[expected_status]
            assert reason in workbook.active["K2"].value
        finally:
            workbook.close()


def test_publication_failure_keeps_private_results_for_retry(settings, tmp_path, monkeypatch):
    manifest = _manifest(tmp_path)
    share = tmp_path / "authorized-later"
    settings = approved_settings(settings, manifest)
    provider = SyntheticManifestProvider()
    monkeypatch.setattr("jobinja.openai_provider.OpenAIEvaluationProvider", lambda _: provider)
    app = create_app(settings | {"MANIFEST": manifest, "OPENAI_MODEL": "synthetic", "HR_SHARE": share})
    with app.test_client() as client:
        failed = _wait(client, client.post("/api/scan", headers=AUTH).headers["Location"])
        assert (failed["status"], failed["reason_code"]) == ("failed", "publication_failed")
        assert not share.exists()
        assert (settings["DATA_DIR"] / "report.xlsx").is_file()
        share.mkdir()
        completed = _wait(client, client.post("/api/scan", headers=AUTH).headers["Location"])
        assert completed["status"] == "completed" and completed["resumed_from"] == failed["run_id"]
        assert provider.calls == 1
        assert (share / "report.xlsx").is_file()


def test_manifest_api_blocks_unapproved_provider_before_initialization(settings, tmp_path, monkeypatch):
    manifest = _manifest(tmp_path)

    def forbidden(*args, **kwargs):
        pytest.fail("The external provider must not initialize without an exact HR approval.")

    monkeypatch.setattr("jobinja.api.GeminiProvider", forbidden)
    config = settings | {"MANIFEST": manifest, "GEMINI_MODEL": "synthetic-model"}
    with create_app(config).test_client() as client:
        started = client.post("/api/scan", headers=AUTH)
        assert started.status_code == 202
        run = _wait(client, started.headers["Location"])
        assert run["status"] == "partial"
        assert run["reason_code"] == "evaluation_blocked"
        listing = client.get("/api/applications", headers=AUTH).json
        assert listing["applications"][0]["score"] is None
        assert listing["applications"][0]["evaluation_status"] == "blocked"


def _seed_approved_evaluation(tmp_path, *, provider="openai", model="hr-approved-model",
                              approval_overrides=None, evaluation_overrides=None):
    from jobinja.evaluation import Criterion, CriterionResult, EvaluationResult, JobRubric

    rubric = JobRubric(
        job_id="approved-posting", version="rubric-v1",
        description="Build and maintain data reports.",
        criteria=(Criterion(id="python", requirement="Python reporting", weight=100),),
    )
    manifest_resume = tmp_path / "synthetic.pdf"
    manifest_resume.write_bytes(b"synthetic fixture only")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "employer_id": "synthetic-employer",
        "postings": [{
            "title": "Synthetic reporting role", "rubric": rubric.model_dump(mode="json"),
            "applications": [{
                "application_id": "synthetic-application",
                "candidate_name": "Synthetic Candidate",
                "resume_path": manifest_resume.name,
            }],
        }],
    }), encoding="utf-8")
    approval = {
        "employer_id": "synthetic-employer", "job_id": rubric.job_id, "version": rubric.version,
        "fingerprint": rubric.fingerprint, "provider": provider, "model": model,
        "approved_by": "Synthetic HR", "approved_at": "2026-01-01T10:00:00Z",
    }
    approval.update(approval_overrides or {})
    approvals = tmp_path / "approvals.json"
    approvals.write_text(json.dumps({"schema_version": 2, "approvals": [approval]}), encoding="utf-8")
    approvals.chmod(0o600)

    application = Application(
        source="jobinja", employer_id="synthetic-employer", job_id=rubric.job_id,
        application_id="synthetic-application", candidate_name="Synthetic Candidate",
        job_title="Synthetic reporting role", job_description=rubric.description,
    )
    evaluation_data = {
        "job_id": rubric.job_id, "rubric_version": rubric.version,
        "rubric_fingerprint": rubric.fingerprint, "application_key": application.key,
        "provider": provider, "model": model, "summary_fa": "خلاصه ساختگی رزومه است. این متن فقط برای آزمون است.",
        "score_reason_fa": "شواهد ساختگی با معیار شغلی مطابقت دارد.",
        "score": 85, "evidence_coverage": 100, "missing_criterion_ids": [],
        "criteria": [{
            "criterion_id": "python", "status": "met",
            "evidence": "Python reporting", "requirement": "Python reporting", "points": 85,
        }],
    }
    evaluation_data.update(evaluation_overrides or {})
    evaluation = EvaluationResult.model_validate(evaluation_data)
    data_dir = tmp_path / "data"
    store = JsonApplicationStore(data_dir / "applications.json")
    with store.run() as run:
        run.register(application)
        run.advance(application.key, Checkpoint.DOWNLOADED, resume_path="synthetic-resume.pdf")
        run.advance(application.key, Checkpoint.EXTRACTED, extracted_text="Python reporting")
        run.advance(application.key, Checkpoint.EVALUATED, evaluation=evaluation)
    config = {
        "API_TOKEN": "synthetic-test-token", "DATA_DIR": data_dir,
        "MANIFEST": manifest, "EMPLOYER_ID": "synthetic-employer",
        "OPENAI_MODEL": "hr-approved-model", "GEMINI_MODEL": None,
        "RUBRIC_APPROVALS": approvals,
    }
    return config, store, rubric, approvals, manifest


def test_api_hides_saved_score_after_hr_approval_is_revoked(tmp_path):
    from openpyxl import load_workbook
    from io import BytesIO

    config, store, _, approvals, _ = _seed_approved_evaluation(tmp_path)
    with create_app(config, store=store).test_client() as client:
        original_registry = approvals.read_text()
        before = client.get("/api/applications", headers=AUTH).json["applications"][0]
        assert before["score"] == 85
        assert before["evaluation_status"] == "completed"

        registry = json.loads(original_registry)
        registry["approvals"][0]["revoked_at"] = "2026-12-19T10:00:00Z"
        approvals.write_text(json.dumps(registry), encoding="utf-8")
        approvals.chmod(0o600)

        listing = client.get("/api/applications", headers=AUTH).json["applications"][0]
        assert listing["score"] is None
        assert listing["evaluation_status"] == "blocked"
        details = client.get(f"/api/applications/{listing['id']}", headers=AUTH).json
        assert details["evaluation"] is None
        assert "revoked" in details["evaluation_reason"].lower()

        with client.get("/api/export", headers=AUTH) as response:
            assert response.status_code == 200
            workbook = load_workbook(BytesIO(response.data))
            try:
                assert workbook.active["E2"].value is None
            finally:
                workbook.close()

        approvals.write_text(original_registry, encoding="utf-8")
        approvals.chmod(0o600)
        restored = client.get("/api/applications", headers=AUTH).json["applications"][0]
        assert restored["score"] == 85
        assert restored["evaluation_status"] == "completed"


@pytest.mark.parametrize("case", [
    "expired", "fingerprint", "provider", "model", "application_identity", "rubric_changed", "employer",
])
def test_api_read_time_approval_mismatches_block_saved_scores(tmp_path, case):
    from jobinja.evaluation import Criterion, JobRubric

    approval_overrides = {}
    evaluation_overrides = {}
    provider = "openai"
    model = "hr-approved-model"
    if case == "expired":
        approval_overrides["expires_at"] = "2026-01-02T10:00:00Z"
    elif case == "fingerprint":
        approval_overrides["fingerprint"] = "0" * 64
    elif case == "provider":
        provider = "gemini"
    elif case == "model":
        model = "different-model"
    elif case == "application_identity":
        evaluation_overrides["application_key"] = None
    elif case == "employer":
        approval_overrides["employer_id"] = "another-employer"

    config, store, rubric, approvals, manifest = _seed_approved_evaluation(
        tmp_path, provider=provider, model=model,
        approval_overrides=approval_overrides,
        evaluation_overrides=evaluation_overrides,
    )
    if case == "rubric_changed":
        document = json.loads(manifest.read_text())
        document["postings"][0]["rubric"]["description"] = "A changed approved description."
        manifest.write_text(json.dumps(document), encoding="utf-8")
    with create_app(config, store=store).test_client() as client:
        listing = client.get("/api/applications", headers=AUTH).json["applications"][0]
        assert listing["score"] is None
        assert listing["evaluation_status"] == "blocked"
        details = client.get(f"/api/applications/{listing['id']}", headers=AUTH).json
        assert details["evaluation"] is None
        with client.get("/api/export", headers=AUTH) as response:
            assert response.status_code == 200
            workbook = load_workbook(BytesIO(response.data))
            try:
                assert workbook.active["E2"].value is None
            finally:
                workbook.close()


def test_api_module_endpoints_return_safe_status_shapes(settings):
    with create_app(settings).test_client() as client:
        assert client.get("/api/scans", headers=AUTH).json == {"scans": []}
        assert client.get("/api/evaluations", headers=AUTH).json == {"evaluations": []}
        assert client.get("/api/rubric", headers=AUTH).json == {"rubrics": []}
        assert client.get("/api/reports", headers=AUTH).json == {"reports": []}
        health = client.get("/api/system/health", headers=AUTH).json
        assert health["services"]["flask"]["status"] == "available"
        assert "path" not in str(health).lower()
        assert "token" not in str(health).lower()


def test_demo_mode_is_loopback_only_and_does_not_require_a_secret(settings):
    from jobinja.scans import ScanOutcome

    app = create_app(settings | {"API_TOKEN": None, "DEMO_MODE": True},
                     scan=lambda: ScanOutcome())
    with app.test_client() as client:
        assert client.get("/api/dashboard").status_code == 200
        remote = client.get("/api/dashboard", environ_base={"REMOTE_ADDR": "192.0.2.25"})
        assert remote.status_code == 403


def test_scan_and_manual_publication_revalidate_unseen_saved_approval(settings, tmp_path, monkeypatch):
    from urllib.parse import unquote

    manifest = _manifest(tmp_path)
    settings = approved_settings(settings, manifest)
    share = tmp_path / "HR shared folder"
    share.mkdir()
    provider = SyntheticManifestProvider()
    monkeypatch.setattr("jobinja.openai_provider.OpenAIEvaluationProvider", lambda _: provider)
    with create_app(settings | {"MANIFEST": manifest, "OPENAI_MODEL": "synthetic", "HR_SHARE": share}).test_client() as client:
        assert _wait(client, client.post("/api/scan", headers=AUTH).headers["Location"])["status"] == "completed"
        with_book = load_workbook(share / "report.xlsx")
        link = with_book.active["C2"].hyperlink.target
        assert with_book.active["E2"].value == 100
        with_book.close()
        original = (share / unquote(link)).read_bytes()
        # A daily/new-applicant export need not contain previously collected rows.
        document = json.loads(manifest.read_text())
        document["postings"][0]["applications"] = []
        manifest.write_text(json.dumps(document))
        path = settings["RUBRIC_APPROVALS"]
        registry = json.loads(path.read_text())
        registry["approvals"][0]["revoked_at"] = "2026-12-19T10:00:00Z"
        path.write_text(json.dumps(registry))
        assert _wait(client, client.post("/api/scan", headers=AUTH).headers["Location"])["status"] == "completed"
        for output in (settings["DATA_DIR"], share):
            book = load_workbook(output / "report.xlsx")
            assert book.active["E2"].value is None
            assert book.active["J2"].value == "نیازمند تنظیمات"
            book.close()
        assert (share / unquote(link)).read_bytes() == original
        assert provider.calls == 1
        health = client.get("/api/system/health", headers=AUTH).json
        assert health["services"]["hr_share"]["status"] == "requires_verification"
        response = client.post("/api/reports/generate", headers=AUTH)
        assert response.status_code == 201 and response.json["shared"] is True
        share.rename(tmp_path / "offline-share")
        assert client.post("/api/reports/generate", headers=AUTH).status_code == 503
        assert (settings["DATA_DIR"] / "report.xlsx").is_file()


def test_configured_employer_refuses_foreign_store_records(settings):
    store = JsonApplicationStore(settings["DATA_DIR"] / "applications.json")
    with store.run() as run:
        run.register(Application(source="jobinja", employer_id="other-employer", job_id="same-posting",
                                 application_id="one", candidate_name="Synthetic foreign applicant",
                                 job_title="Synthetic role", job_description=None))
    with create_app(settings | {"EMPLOYER_ID": "configured-employer"}, store=store).test_client() as client:
        for path in ("/api/applications", "/api/jobs", "/api/dashboard", "/api/export"):
            response = client.get(path, headers=AUTH)
            assert response.status_code == 503
            assert b"Synthetic foreign applicant" not in response.data


def test_manifest_cli_revalidates_saved_unseen_score(tmp_path, monkeypatch):
    import sys
    from jobinja.jobinja_export import main

    config, _, _, approvals, manifest = _seed_approved_evaluation(tmp_path)
    document = json.loads(manifest.read_text())
    document["postings"][0]["applications"] = []
    manifest.write_text(json.dumps(document))
    registry = json.loads(approvals.read_text())
    registry["approvals"][0]["revoked_at"] = "2026-12-19T10:00:00Z"
    approvals.write_text(json.dumps(registry))
    monkeypatch.setenv("JOBINJA_RUBRIC_APPROVALS", str(approvals))
    monkeypatch.setattr(sys, "argv", ["jobinja_export", str(manifest), "--output-dir", str(config["DATA_DIR"])])
    main()
    workbook = load_workbook(config["DATA_DIR"] / "report.xlsx")
    assert workbook.active["E2"].value is None
    workbook.close()


def test_cli_preserves_employer_boundary_with_invalid_registry(tmp_path, monkeypatch):
    import sys
    from jobinja.jobinja_export import main

    config, _, _, approvals, manifest = _seed_approved_evaluation(tmp_path)
    document = json.loads(manifest.read_text())
    document["employer_id"] = "different-employer"
    document["postings"][0]["applications"] = []
    manifest.write_text(json.dumps(document))
    approvals.write_text("invalid")
    monkeypatch.setenv("JOBINJA_RUBRIC_APPROVALS", str(approvals))
    monkeypatch.setattr(sys, "argv", ["jobinja_export", str(manifest), "--output-dir", str(config["DATA_DIR"])])
    with pytest.raises(SystemExit) as stopped:
        main()
    assert stopped.value.code == 1
    assert not (config["DATA_DIR"] / "report.xlsx").exists()
