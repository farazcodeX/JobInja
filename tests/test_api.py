from io import BytesIO
import json
from threading import Event
import time

from openpyxl import load_workbook
import pymupdf
import pytest

from jobinja.api import create_app
from jobinja.demo import run_demo
from jobinja.storage import Application, Checkpoint, JsonApplicationStore


AUTH = {"Authorization": "Bearer synthetic-test-token"}


@pytest.fixture
def settings(tmp_path):
    return {"API_TOKEN": "synthetic-test-token", "DATA_DIR": tmp_path / "out",
            "MANIFEST": None, "OPENAI_MODEL": None}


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
    ("POST", "/api/scan"),
    ("GET", "/api/scan/status"),
    ("GET", "/api/export"),
    ("GET", "/api/resumes/any"),
])
def test_routes_require_authorization(settings, method, path):
    with create_app(settings).test_client() as client:
        for headers in ({}, {"Authorization": "Bearer incorrect"}):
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

    with create_app(settings).test_client() as client:
        stats = client.get("/api/dashboard", headers=AUTH).json
        assert stats == {"total_applications": 2, "analyzed_applications": 2,
                         "new_applications": 0, "pending_applications": 0,
                         "average_score": 100, "statuses": {"exported": 2}}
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


def test_scan_runs_bundle_and_reuses_saved_records(settings, tmp_path):
    manifest = _manifest(tmp_path)
    with create_app(settings | {"MANIFEST": manifest}).test_client() as client:
        ids = []
        for _ in range(2):
            started = client.post("/api/scan", headers=AUTH)
            assert started.status_code == 202
            run = _wait(client, started.headers["Location"])
            assert run["status"] == "completed"
            assert run["applications_with_issues"] == 0
            ids.append(run["run_id"])
        assert len(set(ids)) == 2
        assert client.get("/api/scan/status", headers=AUTH, query_string={"run_id": ids[0]}).json[
            "status"] == "completed"
        assert client.get("/api/applications", headers=AUTH).json["total"] == 1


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
        assert (issues["status"], issues["applications_with_issues"]) == ("completed_with_issues", 1)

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

    with create_demo_app(output).test_client() as client:
        assert client.get("/api/dashboard", headers=AUTH).json["total_applications"] == 0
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

    with pytest.raises(ValueError, match="dedicated demo directory"):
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
        assert _wait(client, started.headers["Location"])["status"] == "completed"

        (tmp_path / "resume.pdf").write_bytes(b"synthetic conflicting replacement")
        started = client.post("/api/scan", headers=AUTH)
        run = _wait(client, started.headers["Location"])
        assert (run["status"], run["applications_with_issues"]) == ("completed_with_issues", 1)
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

    def removed(*args, **kwargs):
        raise FileNotFoundError("synthetic private path")

    monkeypatch.setattr("jobinja.api.send_file", removed)
    with create_app(settings).test_client() as client:
        response = client.get("/api/export", headers=AUTH)
        assert response.status_code == 404
        assert response.json == {"error": "Report not available."}


def test_malformed_snapshot_returns_generic_storage_error(settings):
    output = settings["DATA_DIR"]
    output.mkdir()
    (output / "applications.json").write_text("synthetic private input")
    with create_app(settings).test_client() as client:
        response = client.get("/api/applications", headers=AUTH)
        assert response.status_code == 503
        assert response.json == {"error": "Application data is temporarily unavailable."}
