"""Sprint V-B: real API, JSON, original documents and workbook, with offline providers."""
from datetime import UTC, datetime, timedelta
from io import BytesIO
import json
from zipfile import ZipFile

from openpyxl import load_workbook
import pytest

from jobinja.api import create_app
from jobinja.evaluation import JobRubric, RubricApproval, rubric_approval_reason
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
    "employer_id", "job_id", "version", "fingerprint", "provider", "model", "timezone", "numeric_date", "quoted_date", "numeric_expiry",
    "numeric_revocation", "expiry_order", "legacy", "missing_timestamp", "duplicate_field",
    "float_timestamp", "bool_timestamp", "epoch_string", "malformed_offset"])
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
            if condition == "legacy":
                write_json(config["RUBRIC_APPROVALS"], {"schema_version": 1, "approvals": [row]})
                return
            if condition == "duplicate_field":
                raw = json.dumps(row).replace('{', '{"provider": "gemini", ', 1)
                config["RUBRIC_APPROVALS"].write_text('{"schema_version":2,"approvals":[' + raw + ']}')
                return
            if condition == "missing_timestamp":
                del row["approved_at"]
            elif condition == "expired":
                row["expires_at"] = (datetime.now(UTC)-timedelta(minutes=1)).isoformat()
            elif condition == "revoked":
                row["revoked_at"] = datetime.now(UTC).isoformat()
            elif condition == "future":
                row["approved_at"] = (datetime.now(UTC)+timedelta(hours=1)).isoformat()
            elif condition == "timezone":
                row["approved_at"] = "2026-01-01T10:00:00"
            elif condition in ("numeric_date", "quoted_date"):
                # A future compact calendar date must never become seconds since 1970.
                future = (datetime.now(UTC) + timedelta(days=2)).strftime("%Y%m%d")
                row["approved_at"] = int(future) if condition == "numeric_date" else future
            elif condition == "float_timestamp":
                row["approved_at"] = datetime.now(UTC).timestamp() - 3600.5
            elif condition == "bool_timestamp":
                row["approved_at"] = True
            elif condition == "epoch_string":
                row["approved_at"] = str(int(datetime.now(UTC).timestamp()) - 3600)
            elif condition == "malformed_offset":
                row["approved_at"] = "2026-01-01T10:00:00+25:00"
            elif condition == "numeric_expiry":
                row["expires_at"] = int((datetime.now(UTC) + timedelta(days=1)).timestamp())
            elif condition == "numeric_revocation":
                row["revoked_at"] = str(int(datetime.now(UTC).timestamp()))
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



def test_approval_effective_expiry_and_revocation_at_exact_boundaries():
    rubric = JobRubric(job_id="synthetic", version="v1", description="Reporting",
                       criteria=[{"id": "work", "requirement": "Reporting", "weight": 100}])
    key = ("synthetic", rubric.job_id, rubric.version, rubric.fingerprint, "openai", "fixture")
    fields = dict(zip(("employer_id", "job_id", "version", "fingerprint", "provider", "model"), key))
    fields.update(approved_by="Synthetic HR", approved_at="2026-01-01T13:30:00+03:30",
                  expires_at="2026-01-01T11:00:00Z")
    approval = RubricApproval.model_validate(fields)
    effective = datetime(2026, 1, 1, 10, tzinfo=UTC)
    expiry = effective + timedelta(hours=1)
    tick = timedelta(microseconds=1)

    def reason(at, item=approval):
        return rubric_approval_reason([rubric], employer_id=key[0], provider=key[4], model=key[5],
                                      approvals={key: item}, now=at)

    assert "not yet effective" in reason(effective - tick)
    assert reason(effective) is None
    assert reason(expiry - tick) is None
    assert "expired" in reason(expiry)
    revoked = RubricApproval.model_validate(fields | {"revoked_at": "2026-01-01T13:30:00+03:30"})
    assert "revoked" in reason(effective, revoked)
    assert "revoked" in reason(effective + tick, revoked)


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


@pytest.mark.parametrize("first", ["manifest", "browser"])
def test_mixed_intake_requires_authorization_in_both_orders(tmp_path, monkeypatch, first):
    import sys
    from jobinja.jobinja_export import main

    manifest = _manifest(tmp_path)
    cfg = approved_settings(settings(tmp_path), manifest) | {
        "MANIFEST": manifest, "OPENAI_MODEL": "synthetic", "API_TOKEN": "synthetic-test-token",
        "BROWSER_AI_AUTHORIZED": False,
    }
    provider = SyntheticManifestProvider()
    monkeypatch.setattr(openai_provider, "OpenAIEvaluationProvider", lambda _: provider)

    def scan(browser=False, **overrides):
        with create_app(cfg | overrides).test_client() as client:
            if browser:
                response = client.post("/api/employer/intake", headers=MANIFEST_AUTH, data={
                    "employer_id": "synthetic-employer", "job_id": "reporting", "application_id": "one",
                    "candidate_name": "Synthetic applicant", "job_title": "Synthetic reporting",
                    "resume": (BytesIO((tmp_path/"resume.pdf").read_bytes()), "original.pdf")})
            else:
                response = client.post("/api/scan", headers=MANIFEST_AUTH)
            assert response.status_code == 202
            return _wait(client, response.headers["Location"])

    if first == "manifest":
        assert scan(OPENAI_MODEL=None)["status"] == "partial"
    assert scan(browser=True)["reason_code"] == "evaluation_blocked"
    blocked = scan()
    assert blocked["status"] == "partial" and blocked["reason_code"] == "evaluation_blocked"
    assert provider.calls == 0
    store = JsonApplicationStore(cfg["DATA_DIR"]/"applications.json")
    record, = store.records()
    assert record.intake_methods == ("browser", "manifest") and record.evaluation is None
    assert record.evaluation_blocked_reason
    monkeypatch.setenv("JOBINJA_RUBRIC_APPROVALS", str(cfg["RUBRIC_APPROVALS"]))
    monkeypatch.delenv("JOBINJA_BROWSER_AI_AUTHORIZED", raising=False)
    monkeypatch.delenv("JOBINJA_HR_SHARE", raising=False)
    monkeypatch.setattr(sys, "argv", ["jobinja_export", str(manifest), "--output-dir",
        str(cfg["DATA_DIR"]), "--employer-id", "synthetic-employer", "--openai-model", "synthetic"])
    main()
    assert provider.calls == 0
    assert scan(BROWSER_AI_AUTHORIZED=True)["status"] == "completed"
    assert scan(BROWSER_AI_AUTHORIZED=True)["status"] == "completed"
    assert provider.calls == 1
    main()
    book = load_workbook(cfg["DATA_DIR"]/"report.xlsx")
    try:
        assert book.active.max_row == 2 and book.active["E2"].value is None
    finally:
        book.close()
    assert provider.calls == 1 and store.records()[0].evaluation.score == 100


def test_revoked_during_gemini_backoff_prevents_retry(tmp_path, monkeypatch):
    from urllib.error import HTTPError
    from unittest.mock import Mock
    from jobinja.gemini import GeminiProvider

    config = settings(tmp_path) | {"OPENAI_MODEL": None, "GEMINI_MODEL": "synthetic-gemini"}
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-only")
    provider = GeminiProvider(config["GEMINI_MODEL"])
    provider._client.open = Mock(side_effect=HTTPError("", 429, "", {}, None))
    monkeypatch.setattr("jobinja.api.GeminiProvider", lambda _: provider)
    with create_app(config).test_client() as client:
        key, approval = local_setup(client)
        install_approval(config, approval)
        def revoke(_):
            install_approval(config, approval | {"revoked_at": datetime.now(UTC).isoformat()})
        monkeypatch.setattr("jobinja.gemini.time.sleep", revoke)
        result = upload(client, key, "رزومه.pdf", documents()["resume.pdf"])
        assert result.status_code == 201 and result.json["evaluation_status"] == "blocked"
        assert provider._client.open.call_count == 1
        record, = JsonApplicationStore(config["DATA_DIR"]/"applications.json").records()
        assert record.evaluation is None and "revoked" in record.evaluation_blocked_reason


@pytest.mark.parametrize("failure", [None, "bad\x00text", "\ud800", TimeoutError("private"), ValueError("private")])
def test_bad_parser_output_is_recoverable(tmp_path, monkeypatch, failure):
    from jobinja import resume
    config = settings(tmp_path)
    monkeypatch.setattr(openai_provider, "OpenAIEvaluationProvider", SyntheticProvider)
    SyntheticProvider.calls = 0
    with create_app(config).test_client() as client:
        key, approval = local_setup(client)
        install_approval(config, approval)
        data = documents()["resume.pdf"]
        def broken(_):
            if isinstance(failure, Exception):
                raise failure
            return failure
        with monkeypatch.context() as patch:
            patch.setattr(resume, "_read_pdf", broken)
            result = upload(client, key, "رزومه آزمایشی.pdf", data)
        assert result.status_code == 201 and result.json["status"] == "failed"
        assert SyntheticProvider.calls == 0
        path = "/api/applications/" + result.json["application_id"]
        detail = client.get(path, headers=AUTH).json
        assert detail["score"] is None and "private" not in detail["issue"]["reason"]
        assert client.get(detail["resume_url"], headers=AUTH).data == data
        assert client.post(path+"/retry", headers=AUTH).json["evaluation_status"] == "completed"
        assert SyntheticProvider.calls == 1


def test_demo_review_restart_duplicate_and_isolation(tmp_path):
    from jobinja.demo import create_demo_app

    real = settings(tmp_path)
    with create_app(real).test_client() as client:
        key, _ = local_setup(client)
        assert upload(client, key, "original.pdf", documents()["resume.pdf"]).status_code == 201
    root = real["DATA_DIR"]
    snapshot = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    demo = tmp_path/"demo"
    with create_demo_app(demo).test_client() as client:
        queue = client.get("/api/hr/queue?view=all").json
        assert queue["total"] == 2
        identifier = queue["applications"][0]["id"]
        path = "/api/hr/review/" + identifier
        assert client.get(path).json["extracted_text"]
        note = client.post(path+"/notes", json={"revision": 0, "text": "آزمایشی"}).json["notes"][0]
        target = path+"/notes/"+note["id"]
        assert client.patch(target, json={"revision": 1, "text": "تغییر"}).status_code == 200
        assert client.delete(target, json={"revision": 2}).status_code == 200
        assert client.patch("/api/applications/"+identifier+"/workflow",
                            json={"revision": 3, "stage": "hired"}).status_code == 200
    with create_demo_app(demo).test_client() as client:
        review = client.get(path).json
        assert not review["notes"] and review["revision"] == 4
        assert [x["kind"] for x in review["activity"]] == [
            "decision_recorded", "note_removed", "note_edited", "note_created"]
        assert all(x["actor_scope"] == "demo" for x in review["activity"])
        assert all(x["note_id"] == note["id"] for x in review["activity"][1:])
        assert client.get("/api/dashboard").json["total_applications"] == 2
        book = load_workbook(BytesIO(client.get("/api/hr/report?view=completed").data))
        try:
            sheet = book["صف بررسی"]
            assert sheet.max_row == 2 and sheet["A2"].value == identifier and sheet["D2"].value == "hired"
        finally:
            book.close()
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == snapshot


def test_parallel_note_edits_and_failed_replace(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from jobinja import storage
    from test_workbench import seed, note

    cfg = settings(tmp_path)
    app, keys = seed(cfg)
    key = keys[0]
    with app.test_client() as client:
        nid = note(client, key, 0, "initial").json["notes"][0]["id"]
    path = f"/api/hr/review/{key}/notes/{nid}"
    gate = Barrier(2)
    def change(text):
        with app.test_client() as client:
            gate.wait(timeout=10)
            return client.patch(path, headers=AUTH, json={"revision": 1, "text": text}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(change, ["one", "two"]))
    assert sorted(results) == [200, 409]
    snapshot = cfg["DATA_DIR"]/"workflow.json"
    before = snapshot.read_bytes()
    def denied(*args):
        raise PermissionError("private/fixture")
    with app.test_client() as client, monkeypatch.context() as patch:
        patch.setattr(storage.os, "replace", denied)
        response = client.delete(path, headers=AUTH, json={"revision": 2})
        assert response.status_code == 503 and b"private/fixture" not in response.data
    assert snapshot.read_bytes() == before
    with create_app(cfg).test_client() as client:
        state = client.get(f"/api/hr/review/{key}", headers=AUTH).json
        assert state["revision"] == len(state["activity"]) == 2
        assert state["notes"][0]["text"] == ["one", "two"][results.index(200)]
        assert client.delete(path, headers=AUTH, json={"revision": 2}).status_code == 200


def test_large_scoped_workbook_and_empty_result(tmp_path):
    from jobinja.storage import ApplicationRecord
    cfg = settings(tmp_path)
    app = create_app(cfg)
    records = [ApplicationRecord(application=Application(
        source="manual", employer_id=cfg["EMPLOYER_ID"], job_id="role", application_id=str(i),
        candidate_name=f"نمونه {i}", job_title="=+-@"[i % 4] + f"گزارش {i}", job_description=None,
        applied_at=datetime(2026, 1, 1, tzinfo=UTC))) for i in range(250)]
    write_json(cfg["DATA_DIR"]/"applications.json", {
        "version": 2, "records": [row.model_dump(mode="json") for row in records]})
    with app.test_client() as client:
        listing = client.get("/api/hr/queue?view=all&limit=100&offset=200", headers=AUTH).json
        assert listing["total"] == 250 and len(listing["applications"]) == 50
        for query, count in (("view=all", 250), ("view=all", 250), ("view=completed", 0)):
            result = client.get("/api/hr/report?"+query, headers=AUTH)
            assert result.status_code == 200
            book = load_workbook(BytesIO(result.data))
            try:
                sheet = book["صف بررسی"]
                assert sheet.max_row == count+1
                assert len({c.value for c in sheet["A"][1:]}) == count
                if count:
                    assert {c.value for c in sheet["C"][1:]} == {r.application.job_title for r in records}
                    assert all(c.data_type == "s" for c in sheet["C"][1:])
                    assert all(c.value == "2026-01-01T00:00:00+00:00" for c in sheet["E"][1:])
            finally:
                book.close()


def test_browser_missing_and_no_false_readiness(tmp_path, monkeypatch):
    from test_operations import statuses
    monkeypatch.setenv("JOBINJA_CHROMIUM", str(tmp_path/"missing-synthetic-browser"))
    monkeypatch.delenv("JOBINJA_BROWSER_CHANNEL", raising=False)
    with create_app(settings(tmp_path)).test_client() as client:
        result = statuses(client.get("/api/operations", headers=AUTH))
        assert result["browser"]["state"] == "BLOCKED"
        assert result["browser"]["reason"] == "browser_path_invalid"
        assert result["session"]["state"] != "READY"
        assert client.get("/healthz").json["status"] == "alive"


@pytest.mark.parametrize("failures", [2, 20])
def test_windows_scan_reader_contention(tmp_path, monkeypatch, failures):
    from jobinja import storage

    path = tmp_path / "scans.json"
    write_json(path, {"state": "running"})
    replace = storage.os.replace
    calls = []

    def contested(source, target):
        calls.append(source)
        assert json.loads(path.read_text()) == {"state": "running"}
        if len(calls) <= failures:
            error = PermissionError("reader still open")
            error.winerror = 5
            raise error
        return replace(source, target)

    monkeypatch.setattr(storage.os, "replace", contested)
    if failures == 2:
        write_json(path, {"state": "completed"})
        assert json.loads(path.read_text()) == {"state": "completed"}
        assert len(calls) == 3
    else:
        with pytest.raises(PermissionError):
            write_json(path, {"state": "completed"})
        assert json.loads(path.read_text()) == {"state": "running"}
        assert len(calls) == 7
    assert list(tmp_path.iterdir()) == [path]


def test_persian_pdf_preserves_word_order_through_review_and_evaluation(tmp_path, monkeypatch):
    import pymupdf

    phrase = "کارشناس داده با پنج سال تجربه در گزارش و بهبود کیفیت داده"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_htmlbox(pymupdf.Rect(20, 20, 550, 600),
                            f'<p dir="rtl">{phrase}</p><p>{TEXT}</p>')
        content = pdf.tobytes()

    received = []

    class RecordingProvider(SyntheticProvider):
        def assess(self, instructions, input_json):
            received.append(json.loads(input_json)["resume_text"])
            return super().assess(instructions, input_json)

    monkeypatch.setattr(openai_provider, "OpenAIEvaluationProvider", RecordingProvider)
    config = settings(tmp_path)
    with create_app(config).test_client() as client:
        key, approval = local_setup(client)
        install_approval(config, approval)
        result = upload(client, key, "رزومه فارسی.pdf", content)
        assert result.status_code == 201
        identifier = result.json["application_id"]
        assert len(received) == 1 and phrase in received[0] and TEXT in received[0]
    with create_app(config).test_client() as client:
        review = client.get("/api/hr/review/" + identifier, headers=AUTH).json
        assert review["extracted_text"] == received[0]
        assert client.get("/api/resumes/" + identifier, headers=AUTH).data == content


@pytest.mark.parametrize("filename,declared", [
    ("resume.pdf", "text/html"),
    ("resume.docx", "application/pdf"),
])
def test_conflicting_resume_media_type_is_rejected_before_storage(tmp_path, monkeypatch, filename, declared):
    config = settings(tmp_path)
    monkeypatch.setattr(openai_provider, "OpenAIEvaluationProvider", SyntheticProvider)
    SyntheticProvider.calls = 0
    with create_app(config).test_client() as client:
        key, approval = local_setup(client)
        install_approval(config, approval)
        content = documents()[filename]

        def submit(media_type, payload=content, name="=Synthetic candidate"):
            return client.post(f"/api/jobs/{key}/applicants", headers=AUTH,
                               data={"name": name, "resume": (BytesIO(payload), filename, media_type)})

        assert submit(declared).status_code == 400
        assert not client.get("/api/applications", headers=AUTH).json["applications"]
        assert not list((config["DATA_DIR"] / "resumes").glob("*.*"))
        assert SyntheticProvider.calls == 0
        original = submit("application/octet-stream")
        assert original.status_code == 201 and original.json["evaluation_status"] == "completed"
        assert SyntheticProvider.calls == 1
        identifier = original.json["application_id"]
        store = JsonApplicationStore(config["DATA_DIR"] / "applications.json")
        records = store.records()
        other_filename = "resume.docx" if filename.endswith(".pdf") else "resume.pdf"
        other_content = documents()[other_filename]
        correct_mime = ("application/pdf" if filename.endswith(".pdf") else
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document")

        assert submit(declared, name="Invalid replacement").status_code == 400
        assert submit(correct_mime, payload=other_content).status_code == 400
        assert store.records() == records
        assert client.get("/api/resumes/" + identifier, headers=AUTH).data == content
        assert SyntheticProvider.calls == 1

        # A correctly declared new upload still cannot bypass an invalid approval.
        install_approval(config, approval | {"approved_at": 20271231})
        response = upload(client, key, other_filename, other_content)
        assert response.status_code == 201 and response.json["evaluation_status"] == "blocked"
        assert SyntheticProvider.calls == 1
        assert_score_hidden(client, [identifier, response.json["application_id"]])
        assert client.get("/api/resumes/" + identifier, headers=AUTH).data == content


@pytest.mark.parametrize("filename", ["resume.pdf", "resume.docx"])
def test_digest_bound_archive_damage_is_not_downloadable_or_exportable_and_can_be_repaired(
    tmp_path, monkeypatch, filename
):
    config = settings(tmp_path)
    monkeypatch.setattr(openai_provider, "OpenAIEvaluationProvider", SyntheticProvider)
    SyntheticProvider.calls = 0
    content = documents()[filename]
    with create_app(config).test_client() as client:
        key, approval = local_setup(client)
        install_approval(config, approval)
        first = upload(client, key, filename, content)
        assert first.status_code == 201 and first.json["evaluation_status"] == "completed"
        identifier = first.json["application_id"]
        store = JsonApplicationStore(config["DATA_DIR"] / "applications.json")
        original, = store.records()
        archive = config["DATA_DIR"] / "resumes" / original.resume_path
        assert archive.read_bytes() == content and SyntheticProvider.calls == 1

    archive.write_bytes(content + b"\nsynthetic corruption")
    with create_app(config).test_client() as client:
        detail = client.get(f"/api/applications/{identifier}", headers=AUTH).json
        assert not detail["resume_available"] and detail["resume_url"] is None
        assert client.get(f"/api/resumes/{identifier}", headers=AUTH).status_code == 404
        assert not client.get("/api/applications", headers=AUTH).json["applications"][0]["resume_available"]
        assert not client.get("/api/hr/queue?view=all", headers=AUTH).json["applications"][0]["resume_available"]
        book = load_workbook(BytesIO(client.get("/api/export", headers=AUTH).data))
        try:
            assert book.active["C2"].hyperlink is None and book.active.max_row == 2
        finally:
            book.close()
        with ZipFile(BytesIO(client.get("/api/export/bundle", headers=AUTH).data)) as bundle:
            assert bundle.namelist() == ["report.xlsx"]
            book = load_workbook(BytesIO(bundle.read("report.xlsx")))
            try:
                assert book.active["C2"].hyperlink is None
            finally:
                book.close()
        assert store.records() == (original,)
        assert SyntheticProvider.calls == 1
        restored = upload(client, key, filename, content)
        assert restored.status_code == 200 and restored.json["application_id"] == identifier
        assert archive.read_bytes() == content and SyntheticProvider.calls == 1
        assert client.get(f"/api/resumes/{identifier}", headers=AUTH).data == content
        repaired, = store.records()
        assert repaired.application == original.application
        assert repaired.evaluation == original.evaluation and repaired.extracted_text == original.extracted_text
        assert upload(client, key, filename, content).status_code == 409


def test_factory_ignores_external_cache_config_in_demo_and_rejects_malformed_real_config(tmp_path, monkeypatch):
    from jobinja.demo import create_demo_app

    sentinel = "synthetic-invalid-private-config"
    monkeypatch.setenv("JOBINJA_GEMINI_CACHE_MAX_ENTRIES", sentinel)
    with pytest.raises(RuntimeError, match="JOBINJA_GEMINI_CACHE_MAX_ENTRIES") as error:
        create_app(settings(tmp_path))
    assert sentinel not in str(error.value)
    with create_app(settings(tmp_path) | {"GEMINI_CACHE_MAX_ENTRIES": 10}).test_client() as client:
        assert client.get("/api/readiness", headers=AUTH).status_code == 200
    with create_demo_app(tmp_path / "demo").test_client() as client:
        assert client.get("/api/readiness").status_code == 200
        assert client.get("/api/dashboard").json["total_applications"] == 2


@pytest.mark.parametrize("overrides", [
    {"SCAN_STORE_NAME": "Applications.json"},
    {"WORKFLOW_STORE_NAME": "Jobs.json"},
    {"SCAN_STORE_NAME": "history.json", "WORKFLOW_STORE_NAME": "History.json"},
    {"SCAN_STORE_NAME": "NUL.json"},
    {"WORKFLOW_STORE_NAME": "notes:secret.json"},
])
def test_factory_rejects_portably_unsafe_snapshot_names_before_writes(tmp_path, overrides):
    config = settings(tmp_path) | overrides
    with pytest.raises(RuntimeError, match="store|STORE"):
        create_app(config)
    assert not list(config["DATA_DIR"].glob("*.json"))
