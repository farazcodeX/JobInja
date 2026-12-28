"""Sprint V-B: real API, JSON, original documents and workbook, with offline providers."""
from datetime import UTC, datetime, timedelta
from io import BytesIO
import json
from zipfile import ZipFile

from openpyxl import load_workbook
import pytest

from jobinja.api import create_app
from jobinja.storage import Application, InvalidStore, JsonApplicationStore, write_json
from jobinja import openai_provider
from test_manual_intake import AUTH, HR, SyntheticProvider, TEXT, documents, settings
from test_api import _manifest, approved_settings, SyntheticManifestProvider, _wait, AUTH as MANIFEST_AUTH


def local_setup(client):
    key = client.post("/api/jobs", headers=AUTH, json={
        "job_title": "=Synthetic role", "description": "Review reporting quality."
    }).json["posting_key"]
    assert client.post(f"/api/jobs/{key}/rubric", headers=HR, json={
        "version": "v1", "criteria": [{"id": "work", "requirement": "Reporting", "weight": 100}]
    }).status_code == 201
    row, = client.get("/api/rubric", headers=AUTH).json["rubrics"]
    now = datetime.now(UTC)
    approval = {k: row[k] for k in ("employer_id", "job_id", "version", "fingerprint", "provider", "model")}
    return key, approval | {"approved_by": "Synthetic HR", "approved_at": (now-timedelta(hours=1)).isoformat(),
                            "expires_at": (now+timedelta(days=1)).isoformat()}


def install_approval(config, approval):
    write_json(config["RUBRIC_APPROVALS"], {"schema_version": 2, "approvals": [approval]})


def upload(client, key, filename, content, name="=Synthetic candidate"):
    return client.post(f"/api/jobs/{key}/applicants", headers=AUTH,
                       data={"name": name, "resume": (BytesIO(content), filename)})


def assert_score_hidden(client, ids):
    dashboard = client.get("/api/dashboard", headers=AUTH).json
    assert dashboard["analyzed_applications"] == 0 and dashboard["average_score"] is None
    for route, data_key in (("/api/applications", "applications"), ("/api/evaluations", "evaluations"),
                            ("/api/hr/queue?view=all", "applications")):
        response = client.get(route, headers=AUTH)
        assert response.status_code == 200
        assert {r["id"] for r in response.json[data_key]} == set(ids)
        assert all(r["score"] is None for r in response.json[data_key])
    for stage in client.get("/api/pipeline", headers=AUTH).json["stages"]:
        assert all(r["score"] is None for r in stage["applications"])
    for identifier in ids:
        detail = client.get(f"/api/applications/{identifier}", headers=AUTH).json
        assert detail["evaluation"] is None and detail["score"] is None
        assert detail["strengths"] == detail["weaknesses"] == []
    for path in ("/api/export", "/api/hr/report", "/api/export/bundle"):
        assert client.get(path).status_code == 401
        result = client.get(path + ("?view=all" if path.endswith("/report") else ""), headers=AUTH)
        assert result.status_code == 200
        if path.endswith("bundle"):
            with ZipFile(BytesIO(result.data)) as z:
                stream = BytesIO(z.read("report.xlsx"))
        else:
            stream = BytesIO(result.data)
        book = load_workbook(stream)
        try:
            sheet, col = (book["صف بررسی"], 8) if path.endswith("/report") else (book.active, 5)
            assert sheet.max_row == len(ids) + 1
            assert all(sheet.cell(i, col).value is None for i in range(2, sheet.max_row + 1))
            if not path.endswith("/report"):
                assert sheet["A2"].value == "=Synthetic candidate" and sheet["A2"].data_type == "s"
        finally:
            book.close()


@pytest.mark.parametrize("condition", ["missing", "corrupt", "expired", "revoked", "future",
    "employer_id", "job_id", "version", "fingerprint", "provider", "model", "timezone", "expiry_order"])
def test_invalid_approval_never_calls_provider_and_score_is_hidden(tmp_path, monkeypatch, condition):
    config = settings(tmp_path)
    SyntheticProvider.calls = 0
    monkeypatch.setattr(openai_provider, "OpenAIEvaluationProvider", SyntheticProvider)
    with create_app(config).test_client() as client:
        key, approval = local_setup(client)
        def invalidate():
            row = approval.copy()
            if condition == "missing":
                config["RUBRIC_APPROVALS"].unlink(missing_ok=True)
                return
            if condition == "corrupt":
                config["RUBRIC_APPROVALS"].write_text("{ invalid")
                return
            if condition == "expired":
                row["expires_at"] = (datetime.now(UTC)-timedelta(minutes=1)).isoformat()
            elif condition == "revoked":
                row["revoked_at"] = datetime.now(UTC).isoformat()
            elif condition == "future":
                row["approved_at"] = (datetime.now(UTC)+timedelta(hours=1)).isoformat()
            elif condition == "timezone":
                row["approved_at"] = "2026-01-01T10:00:00"
            elif condition == "expiry_order":
                row["expires_at"] = row["approved_at"]
            else:
                row[condition] = {"fingerprint": "0"*64, "provider": "gemini"}.get(condition, "mismatch")
            install_approval(config, row)
        install_approval(config, approval)
        pdf = documents()["resume.pdf"]
        original = upload(client, key, "original.pdf", pdf)
        assert original.status_code == 201 and original.json["evaluation_status"] == "completed"
        assert SyntheticProvider.calls == 1
        invalidate()
        docx = documents()["resume.docx"]
        response = upload(client, key, "other.docx", docx)
        assert response.status_code == 201 and response.json["evaluation_status"] == "blocked"
        assert SyntheticProvider.calls == 1
        assert_score_hidden(client, [original.json["application_id"], response.json["application_id"]])


def test_registry_revoked_inside_provider_does_not_save_or_send_second_cv(tmp_path, monkeypatch):
    manifest = _manifest(tmp_path)
    doc = json.loads(manifest.read_text())
    doc["postings"][0]["applications"].append(doc["postings"][0]["applications"][0] |
        {"application_id": "two", "candidate_name": "Second synthetic applicant"})
    manifest.write_text(json.dumps(doc))
    config = approved_settings({"DATA_DIR": tmp_path/"data", "API_TOKEN": "synthetic-test-token",
        "GEMINI_MODEL": None, "HR_SHARE": None, "EMPLOYER_CONTRACT": None}, manifest) | {
        "MANIFEST": manifest, "OPENAI_MODEL": "synthetic"}
    registry = config["RUBRIC_APPROVALS"]
    class RevokingProvider(SyntheticManifestProvider):
        def assess(self, instructions, input_json):
            response = super().assess(instructions, input_json)
            data = json.loads(registry.read_text())
            data["approvals"][0]["revoked_at"] = datetime.now(UTC).isoformat()
            write_json(registry, data)
            return response
    provider = RevokingProvider()
    monkeypatch.setattr(openai_provider, "OpenAIEvaluationProvider", lambda _: provider)
    with create_app(config).test_client() as client:
        result = _wait(client, client.post("/api/scan", headers=MANIFEST_AUTH).headers["Location"])
        assert result["status"] == "partial"
        assert provider.calls == 1
        rows = client.get("/api/applications", headers=MANIFEST_AUTH).json["applications"]
        assert len(rows) == 2 and all(r["score"] is None and r["evaluation_status"] == "blocked" for r in rows)
    records = JsonApplicationStore(config["DATA_DIR"]/"applications.json").records()
    assert all(r.evaluation is None and r.extracted_text for r in records)


def test_wrong_actual_provider_model_is_blocked(tmp_path, monkeypatch):
    config = settings(tmp_path)
    class WrongModel(SyntheticProvider):
        model = "unexpected-model"
        def __init__(self, _): pass
        def assess(self, *args):
            pytest.fail("A mismatched provider must not receive CV text.")
    monkeypatch.setattr(openai_provider, "OpenAIEvaluationProvider", WrongModel)
    with create_app(config).test_client() as client:
        key, approval = local_setup(client)
        install_approval(config, approval)
        result = upload(client, key, "resume.pdf", documents()["resume.pdf"])
        assert result.status_code == 201 and result.json["evaluation_status"] == "blocked"


def test_demo_factory_cannot_expose_private_store(tmp_path):
    config = settings(tmp_path)
    with create_app(config).test_client() as client:
        key, _ = local_setup(client)
        assert upload(client, key, "resume.pdf", documents()["resume.pdf"]).status_code == 201
    path = config["DATA_DIR"]/"applications.json"
    before = path.read_bytes()
    with pytest.raises(InvalidStore, match="non-fixture"):
        create_app(config | {"DEMO_MODE": True, "API_TOKEN": None, "OPENAI_MODEL": None})
    assert path.read_bytes() == before


def test_document_and_review_lifecycle_restart_and_scoped_report(tmp_path, monkeypatch):
    config = settings(tmp_path)
    SyntheticProvider.calls = 0
    monkeypatch.setattr(openai_provider, "OpenAIEvaluationProvider", SyntheticProvider)
    with create_app(config).test_client() as client:
        key, approval = local_setup(client)
        install_approval(config, approval)
        for name, content in [("empty.pdf", b""), ("corrupt.pdf", b"%PDF-1.4"),
                              ("bad.docx", b"garbage"), ("wrong.txt", b"hello")]:
            assert upload(client, key, name, content).status_code == 400
        assert client.post(f"/api/jobs/{key}/applicants", headers=AUTH, data={"name": " "}).status_code == 400
        rows = []
        for name, content in documents().items():
            result = upload(client, key, name, content)
            assert result.status_code == 201
            assert upload(client, key, name, content).status_code == 409
            rows.append(result.json["application_id"])
        assert SyntheticProvider.calls == 2
        for identifier in rows:
            path = f"/api/hr/review/{identifier}"
            saved = client.get(path, headers=AUTH).json
            assert TEXT in saved["extracted_text"]
            assert client.post(path+"/notes", headers=AUTH, json={"revision": 0, "text": "   "}).status_code == 400
            note = client.post(path+"/notes", headers=AUTH, json={"revision": 0, "text": "یادداشت آزمایشی"}).json
            assert note["revision"] == 1
            assert client.patch(path+"/notes/"+note["notes"][0]["id"], headers=AUTH,
                                json={"revision": 1, "text": "ویرایش آزمایشی"}).status_code == 200
            assert client.patch(f"/api/applications/{identifier}/workflow", headers=AUTH,
                                json={"revision": 2, "stage": "shortlisted"}).status_code == 200
            assert client.patch(f"/api/applications/{identifier}/workflow", headers=AUTH,
                                json={"revision": 2, "stage": "hired"}).status_code == 409
    with create_app(config).test_client() as client:
        queue = client.get("/api/hr/queue?view=all&stage=shortlisted&limit=1", headers=AUTH).json
        assert queue["total"] == 2 and len(queue["applications"]) == 1
        assert queue["metrics"]["actions"] == 6 and queue["metrics"]["pending"] == 2
        for identifier in rows:
            review = client.get(f"/api/hr/review/{identifier}", headers=AUTH).json
            assert review["revision"] == 3 and review["notes"][0]["text"] == "ویرایش آزمایشی"
            assert [e["revision"] for e in review["activity"]] == [3, 2, 1]
            detail = client.get(f"/api/applications/{identifier}", headers=AUTH).json
            assert client.get(detail["resume_url"], headers=AUTH).status_code == 200
        exported = client.get("/api/hr/report?view=all&stage=shortlisted", headers=AUTH)
        book = load_workbook(BytesIO(exported.data))
        try:
            sheet = book["صف بررسی"]
            assert sheet.max_row == 3 and {sheet.cell(i, 1).value for i in (2, 3)} == set(rows)
            assert all(sheet.cell(i, 3).data_type == "s" and sheet.cell(i, 4).value == "shortlisted"
                       and sheet.cell(i, 8).value == 100 for i in (2, 3))
        finally:
            book.close()


def test_missing_original_never_advances_extracted_record(tmp_path, monkeypatch):
    manifest = _manifest(tmp_path)
    config = approved_settings({"DATA_DIR": tmp_path/"data", "API_TOKEN": "synthetic-test-token",
        "GEMINI_MODEL": None, "HR_SHARE": None, "EMPLOYER_CONTRACT": None}, manifest) | {
        "MANIFEST": manifest, "OPENAI_MODEL": None}
    store = JsonApplicationStore(config["DATA_DIR"]/"applications.json")
    with create_app(config).test_client() as client:
        _wait(client, client.post("/api/scan", headers=MANIFEST_AUTH).headers["Location"])
    saved, = store.records()
    assert saved.extracted_text and saved.evaluation is None
    (config["DATA_DIR"]/"resumes"/saved.resume_path).unlink()
    (tmp_path/"resume.pdf").unlink()
    provider = SyntheticManifestProvider()
    monkeypatch.setattr(openai_provider, "OpenAIEvaluationProvider", lambda _: provider)
    with create_app(config | {"OPENAI_MODEL": "synthetic"}).test_client() as client:
        _wait(client, client.post("/api/scan", headers=MANIFEST_AUTH).headers["Location"])
        row, = client.get("/api/applications", headers=MANIFEST_AUTH).json["applications"]
        assert row["status"] == "failed" and row["score"] is None and not row["resume_available"]
    assert provider.calls == 0


def test_employer_download_score_hidden_when_browser_authorization_removed(tmp_path, monkeypatch):
    manifest = _manifest(tmp_path)
    config = approved_settings(settings(tmp_path), manifest) | {"MANIFEST": manifest,
        "OPENAI_MODEL": "synthetic", "BROWSER_AI_AUTHORIZED": True}
    provider = SyntheticManifestProvider()
    monkeypatch.setattr(openai_provider, "OpenAIEvaluationProvider", lambda _: provider)
    with create_app(config).test_client() as client:
        result = client.post("/api/employer/intake", headers=AUTH, data={
            "employer_id": "synthetic-employer", "job_id": "reporting", "application_id": "one",
            "candidate_name": "=Synthetic candidate", "job_title": "Synthetic reporting",
            "resume": (BytesIO((tmp_path/"resume.pdf").read_bytes()), "original.pdf")})
        assert result.status_code == 202
        # The helper uses a different fixture token; use the local API token.
        import time
        deadline = time.monotonic() + 5
        while True:
            run = client.get(result.headers["Location"], headers=AUTH).json
            if run["status"] != "running":
                break
            assert time.monotonic() < deadline
            time.sleep(.01)
        assert run["status"] == "completed" and provider.calls == 1
        row, = client.get("/api/applications", headers=AUTH).json["applications"]
        assert row["score"] == 100
    with create_app(config | {"BROWSER_AI_AUTHORIZED": False}).test_client() as client:
        assert_score_hidden(client, [row["id"]])
