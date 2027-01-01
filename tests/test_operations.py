"""Operations Center checks use only isolated data, never real services."""
from datetime import datetime, UTC, timedelta
from io import BytesIO
import json
from pathlib import Path
import subprocess
import shutil
from collections import namedtuple

import pytest

from jobinja import operations
from jobinja.api import create_app
from jobinja.demo import create_demo_app
from jobinja.storage import JsonApplicationStore
from test_manual_intake import settings, AUTH, HR, documents


def statuses(response):
    assert response.status_code == 200
    payload = response.json
    assert payload["network_checked"] is False
    assert len(payload["checks"]) == len(operations.CHECKS)
    assert len({item["id"] for item in payload["checks"]}) == len(operations.CHECKS)
    assert datetime.fromisoformat(payload["checked_at"]).utcoffset() == timedelta(0)
    return {item["id"]: item for item in payload["checks"]}


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file()}


def test_dependency_pins_match_demo_requirements():
    root = Path(__file__).resolve().parents[1]
    expected = dict(line.split("==") for line in (root / "requirements-demo.txt").read_text().splitlines() if "==" in line)
    assert expected == operations.CORE_PACKAGES


def test_fresh_core_checks_are_actual_and_nonmutating(tmp_path, monkeypatch):
    cfg = settings(tmp_path) | {"OPENAI_MODEL": None}
    for key in ("JOBINJA_CHROMIUM", "JOBINJA_BROWSER_CHANNEL", "JOBINJA_N8N_URL", "JOBINJA_BACKUP_DIR"):
        monkeypatch.delenv(key, raising=False)
    app = create_app(cfg)
    before = snapshot(cfg["DATA_DIR"])
    with app.test_client() as client:
        checks = statuses(client.get("/api/operations", headers=AUTH))
        for key in ("storage", "snapshots"):
            assert checks[key]["state"] == "READY", checks[key]
        for key in ("pdf", "docx", "excel"):
            assert checks[key]["state"] == "NOT_VERIFIED"
            assert checks[key]["reason"] == "document_probe_required"
        assert checks["archive"]["reason"] == "new_archive"
        assert checks["provider"]["state"] == "NOT_CONFIGURED"
        assert checks["n8n"]["state"] == "NOT_CONFIGURED"
        assert checks["restore"]["state"] == "NOT_VERIFIED"
        assert checks["employer"]["reason"] == "manual_only"
        assert checks["storage"]["required"] and not checks["share"]["required"]
        support = client.get("/api/operations/support", headers=AUTH)
        assert support.status_code == 200
        assert support.headers["Cache-Control"] == "no-store"
        assert support.headers["Content-Disposition"] == 'attachment; filename="jobinja-support.json"'
        statuses(support)
    assert snapshot(cfg["DATA_DIR"]) == before


@pytest.mark.parametrize("total,free,state,reason", [
    (500 * 1024**2, 200 * 1024**2, "READY", "private_accessible"),
    (500 * 1024**2, 50 * 1024**2, "DEGRADED", "storage_near_capacity"),
    (100 * 1024**2, 15 * 1024**2, "DEGRADED", "storage_near_capacity"),
    (500 * 1024**2, 0, "BLOCKED", "storage_capacity_exhausted"),
    (0, 0, "NOT_VERIFIED", "storage_capacity_unverified"),
    (None, None, "NOT_VERIFIED", "storage_capacity_unverified"),
])
def test_storage_capacity_status_is_read_only_and_sanitized(tmp_path, monkeypatch, total, free, state, reason):
    cfg = settings(tmp_path)
    app = create_app(cfg)
    before = snapshot(cfg["DATA_DIR"])
    paths = []

    def usage(path):
        paths.append(Path(path))
        if total is None:
            raise OSError("SYNTHETIC_PRIVATE_PATH")
        return namedtuple("Usage", "total used free")(total, total - free, free)

    monkeypatch.setattr(shutil, "disk_usage", usage)
    with app.test_client() as client:
        for endpoint in ("/api/operations", "/api/operations/support"):
            response = client.get(endpoint, headers=AUTH)
            row = statuses(response)["storage"]
            assert (row["state"], row["reason"]) == (state, reason)
            assert "SYNTHETIC_PRIVATE_PATH" not in response.get_data(as_text=True)
    assert paths == [Path(cfg["DATA_DIR"])] * 2
    assert snapshot(cfg["DATA_DIR"]) == before


def test_sanitized_export_excludes_seeded_sensitive_values(tmp_path, monkeypatch):
    markers = ["SYNTHETIC_SECRET_API", "SYNTHETIC_SECRET_MODEL", "SYNTHETIC_NAME",
               "SYNTHETIC_NOTE", "SYNTHETIC_DOC", "SYNTHETIC_PATH", "SYNTHETIC_URL",
               "SYNTHETIC_COOKIE", "SYNTHETIC_TOKEN", "SYNTHETIC_HR",
               "SYNTHETIC_EXCEPTION"]
    cfg = settings(tmp_path / markers[5]) | {"API_TOKEN": markers[8], "HR_APPROVAL_TOKEN": markers[9],
                                           "OPENAI_MODEL": markers[1]}
    headers = {"Authorization": "Bearer " + markers[8]}
    monkeypatch.setenv("OPENAI_API_KEY", markers[0])
    monkeypatch.setenv("JOBINJA_N8N_URL", "https://example.invalid/" + markers[6])
    cfg["BROWSER_STATE"] = tmp_path / markers[7]
    profile = cfg["BROWSER_STATE"] / "browser-profile"
    operations.private_directory(profile)
    (profile / "Cookies").write_text(markers[7], encoding="utf-8")
    from docx import Document
    doc = Document()
    doc.add_paragraph("Synthetic private resume " + markers[4] + " with sixty characters of text.")
    stream = BytesIO()
    doc.save(stream)
    app = create_app(cfg)
    with app.test_client() as client:
        job = client.post("/api/jobs", headers=headers, json={"job_title":"Synthetic private role", "description":markers[5]}).json["posting_key"]
        applicant = client.post(f"/api/jobs/{job}/applicants", headers=headers,
                                data={"name":markers[2], "resume":(BytesIO(stream.getvalue()),"secret.docx")})
        assert applicant.status_code == 201
        key = client.get("/api/applications", headers=headers).json["applications"][0]["id"]
        assert client.patch(f"/api/applications/{key}/workflow", headers=headers,
                            json={"stage":"reviewing","note":markers[3]}).status_code == 200
        # Check the ordinary healthy path as well as a forced fault.
        healthy = client.get("/api/operations/support", headers=headers)
        assert statuses(healthy)["session"]["state"] == "NOT_VERIFIED"
        assert not any(marker in healthy.get_data(as_text=True) for marker in markers)
        # A local subsystem exception must be reduced to a fixed result code.
        def fail(*args, **kwargs):
            raise OSError(markers[10])
        monkeypatch.setattr(operations, "directory_accessible", fail)
        for endpoint in ("/api/operations", "/api/operations/support"):
            response = client.get(endpoint, headers=headers)
            assert response.status_code == 200
            assert not any(marker in response.get_data(as_text=True) for marker in markers)
            assert set(response.json) == {"schema_version","mode","checked_at","network_checked","python","platform","packages","checks"}
            assert all(set(row) == {"id","category","required","state","reason"} for row in response.json["checks"])


def test_support_projection_drops_even_unexpected_fields(tmp_path):
    with create_app(settings(tmp_path)).test_client() as client:
        payload = client.get("/api/operations", headers=AUTH).json
    payload["secret"] = "SYNTHETIC_LEAK"
    payload["checks"][0]["raw"] = "SYNTHETIC_LEAK"
    payload["packages"][0]["expected"] = "SYNTHETIC_LEAK"
    assert "SYNTHETIC_LEAK" not in json.dumps(operations.support_report(payload))


def test_corrupt_store_and_inspection_limit_do_not_change_files(tmp_path, monkeypatch):
    cfg = settings(tmp_path)
    app = create_app(cfg)
    target = cfg["DATA_DIR"] / "applications.json"
    target.write_bytes(b'{"broken": true}')
    with app.test_client() as client:
        before = snapshot(cfg["DATA_DIR"])
        assert statuses(client.get("/api/operations", headers=AUTH))["snapshots"]["state"] == "BLOCKED"
        assert snapshot(cfg["DATA_DIR"]) == before
        monkeypatch.setattr(operations, "MAX_SNAPSHOT_BYTES", 1)
        assert statuses(client.get("/api/operations", headers=AUTH))["snapshots"]["reason"] == "snapshot_limit"
        assert snapshot(cfg["DATA_DIR"]) == before


def test_diagnostics_do_not_wait_for_application_write_lock(tmp_path):
    cfg = settings(tmp_path)
    app = create_app(cfg)
    store = JsonApplicationStore(cfg["DATA_DIR"] / "applications.json")
    with store.run():
        with app.test_client() as client:
            assert statuses(client.get("/api/operations", headers=AUTH))["snapshots"]["state"] == "READY"


def test_rejected_redirected_snapshot(tmp_path):
    cfg = settings(tmp_path)
    app = create_app(cfg)
    outside = tmp_path / "outside.json"
    outside.write_bytes(b'{"secret":"never read redirected data"}')
    dest = cfg["DATA_DIR"] / "applications.json"
    try:
        dest.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation unavailable on this platform")
    with app.test_client() as client:
        result = statuses(client.get("/api/operations", headers=AUTH))
        assert result["snapshots"]["state"] == "BLOCKED"
    assert outside.read_bytes() == b'{"secret":"never read redirected data"}'


def test_configuration_is_not_connectivity_and_approval_revocation(tmp_path, monkeypatch):
    cfg = settings(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-only")
    monkeypatch.setenv("JOBINJA_N8N_URL", "https://example.invalid")
    monkeypatch.setenv("JOBINJA_BROWSER_CHANNEL", "chrome")
    monkeypatch.delenv("JOBINJA_CHROMIUM", raising=False)
    share = tmp_path / "hr-share"
    share.mkdir()
    cfg["HR_SHARE"] = share
    with create_app(cfg).test_client() as client:
        def check():
            return statuses(client.get("/api/operations", headers=AUTH))
        result = check()
        assert all(result[id]["state"] == "NOT_VERIFIED" for id in ("provider","n8n","browser","share","restore"))
        assert not list(share.iterdir())
        job = client.post("/api/jobs",headers=AUTH,json={"job_title":"Synthetic role","description":"Review reporting quality"}).json["posting_key"]
        assert client.post(f"/api/jobs/{job}/rubric",headers=HR,json={"version":"v1","criteria":[{"id":"work","requirement":"Review reporting quality","weight":100}]}).status_code == 201
        result = check()
        assert result["rubric"]["state"] == "READY"
        assert result["approval"]["state"] == "ACTION_REQUIRED"
        row, = client.get("/api/rubric",headers=AUTH).json["rubrics"]
        decision = {key:row[key] for key in ("employer_id","job_id","version","fingerprint","provider","model")}
        decision.update(action="approve", authorize_external=True, approved_by="Synthetic HR",
                        expires_at=(datetime.now(UTC)+timedelta(days=1)).isoformat())
        assert client.post("/api/rubric/decision",headers=HR,json=decision).status_code == 200
        assert check()["approval"]["state"] == "READY"
        assert client.post("/api/rubric/decision",headers=HR,json=decision|{"action":"revoke"}).status_code == 200
        assert check()["approval"]["state"] == "ACTION_REQUIRED"
        cfg["RUBRIC_APPROVALS"].write_bytes(b"corrupted")
        assert check()["approval"]["reason"] == "approval_registry_invalid"
        assert not list(share.iterdir())


def test_demo_isolated_probe_and_remote_rejection(tmp_path):
    # A real store beside the separate demo is never read, written or reported.
    real = tmp_path / "real"
    real.mkdir()
    original = real / "applications.json"
    original.write_bytes(b'{"synthetic_private_marker":"DO_NOT_TOUCH"}')
    app = create_demo_app(tmp_path / "demo")
    before = snapshot(tmp_path)
    with app.test_client() as client:
        result = statuses(client.get("/api/operations"))
        assert all(result[id]["state"] == "DISABLED" for id in ("provider","n8n","approval","share","employer"))
        assert client.get("/api/operations", environ_base={"REMOTE_ADDR":"192.0.2.1"}).status_code == 403
        assert client.post("/api/operations/probe/demo", json={}).status_code == 400
        response = client.post("/api/operations/probe/demo", json={"confirm":True})
        assert response.status_code == 200, response.json
        assert response.json["passed"] and all(response.json["checks"].values())
    assert snapshot(tmp_path) == before


def test_probe_timeout_and_failure_are_not_success(tmp_path, monkeypatch):
    with create_app(settings(tmp_path)).test_client() as client:
        def timeout(*args, **kwargs):
            raise subprocess.TimeoutExpired("sensitive command", 20, output=b"secret value")
        monkeypatch.setattr(subprocess, "run", timeout)
        response = client.post("/api/operations/probe/browser", headers=AUTH, json={"confirm":True})
        assert response.status_code == 503 and response.json["reason"] == "timeout"
        assert not response.json["passed"] and "secret" not in response.get_data(as_text=True)


def test_missing_document_dependency_classified(tmp_path, monkeypatch):
    app = create_app(settings(tmp_path))
    original = operations._installed
    monkeypatch.setattr(operations, "_installed", lambda name: None if name == "PyMuPDF" else original(name))
    with app.test_client() as client:
        results = statuses(client.get("/api/operations", headers=AUTH))
        assert results["dependencies"]["reason"] == "dependencies_missing"
        assert results["pdf"]["state"] == "BLOCKED"
