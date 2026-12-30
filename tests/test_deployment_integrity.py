"""Deployment identity and diagnostics must be truthful, authenticated and read-only."""
import json
from pathlib import Path
import tempfile
from threading import Thread

import pytest
from werkzeug.serving import make_server

from jobinja import private_directory as private
from jobinja.api import create_app
from jobinja.demo import create_demo_app
from jobinja.provenance import normalize_revision
from scripts.release_verification import (VerificationError, checkout_context,
                                          verify_http, verify_response)
from test_manual_intake import settings, AUTH

REV = "a" * 40
OTHER = "b" * 40


def test_provenance_requires_auth_and_reports_only_allowlisted_metadata(tmp_path, monkeypatch):
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", REV.upper())
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_MESSAGE", "PRIVATE_MARKER")
    monkeypatch.setenv("JOBINJA_HR_APPROVAL_TOKEN", "SECRET_MARKER")
    with create_app(settings(tmp_path) | {"OPENAI_MODEL": "SECRET_MARKER"}).test_client() as client:
        assert client.get("/api/system/provenance").status_code == 401
        result = client.get("/api/system/provenance", headers=AUTH)
        assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
        assert result.json == {"schema_version": 1, "mode": "real", "environment": "production",
                               "revision": REV, "revision_status": "reported",
                               "revision_source": "railway_git_commit_sha"}
        assert "MARKER" not in result.get_data(as_text=True)
        assert verify_response(result.json, REV, "production")["matched"]
        health = client.get("/api/system/health", headers=AUTH)
        assert health.json["services"]["evaluation_provider"]["model"] is None
        assert "SECRET_MARKER" not in health.get_data(as_text=True)


@pytest.mark.parametrize("value,status", [(None, "unknown"), ("", "unknown"),
                                            ("main", "invalid"), ("a" * 39, "invalid"),
                                            ("a" * 40 + "\n", "invalid"), ("0" * 40, "invalid")])
def test_revision_missing_or_invalid_is_never_main(tmp_path, monkeypatch, value, status):
    if value is None:
        monkeypatch.delenv("RAILWAY_GIT_COMMIT_SHA", raising=False)
    else:
        monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", value)
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "private arbitrary environment")
    with create_app(settings(tmp_path)).test_client() as client:
        body = client.get("/api/system/provenance", headers=AUTH).json
    assert body["revision"] is None and body["revision_source"] is None
    assert body["revision_status"] == status and body["environment"] == "other"
    with pytest.raises(VerificationError):
        verify_response(body, REV, "production")


def test_demo_cannot_report_production_provenance(tmp_path, monkeypatch):
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", REV)
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    with create_demo_app(tmp_path / "demo").test_client() as client:
        result = client.get("/api/system/provenance")
        assert result.json == {"schema_version": 1, "mode": "demo", "environment": "demo",
                               "revision": None, "revision_status": "unknown", "revision_source": None}
        assert client.get("/api/system/provenance", environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403
    with create_app(settings(tmp_path / "real")).test_client() as client:
        assert client.get("/api/system/provenance", headers=AUTH).json["revision"] == REV


def test_diagnostic_gets_do_not_create_files_or_recover_stale_scans(tmp_path, monkeypatch):
    cfg = settings(tmp_path)
    share = tmp_path / "share"; share.mkdir()
    backup = private.private_directory(tmp_path / "backup")
    profile = private.private_directory(tmp_path / "browser" / "browser-profile")
    cfg.update(HR_SHARE=share, BROWSER_STATE=profile.parent)
    monkeypatch.setenv("JOBINJA_BACKUP_DIR", str(backup))
    app = create_app(cfg)
    root = cfg["DATA_DIR"]
    (root / "resumes").mkdir()
    # Written after startup: diagnostics must not recover this running row.
    scans = root / "scans.json"
    scans.write_text(json.dumps({"synthetic": {"run_id": "synthetic", "status": "running", "source": "real"}}))
    before = scans.read_bytes()
    writes = []
    orig_open = Path.open
    def forbidden(*args, **kwargs):
        writes.append("write or create")
        raise AssertionError("A diagnostic attempted a write")
    def guarded_open(self, mode="r", *args, **kwargs):
        if any(c in mode for c in "wax+"):
            return forbidden()
        return orig_open(self, mode, *args, **kwargs)
    monkeypatch.setattr(Path, "mkdir", forbidden)
    monkeypatch.setattr(Path, "open", guarded_open)
    monkeypatch.setattr(tempfile, "NamedTemporaryFile", forbidden)
    monkeypatch.setattr(tempfile, "TemporaryDirectory", forbidden)
    monkeypatch.setattr(private, "NamedTemporaryFile", forbidden)
    with app.test_client() as client:
        for path in ("/", "/healthz", "/api/readiness", "/api/system/health",
                     "/api/system/provenance", "/api/operations", "/api/operations/support"):
            response = client.get(path, headers=AUTH)
            assert response.status_code == 200, (path, response.status_code)
        body = client.get("/api/system/health", headers=AUTH).json
        assert body["services"]["backup_destination"]["status"] == "requires_verification"
    assert scans.read_bytes() == before and not writes
    assert not list(share.iterdir()) and not list(backup.iterdir())


def test_metadata_check_does_not_create_missing_directory(tmp_path):
    missing = tmp_path / "missing"
    with pytest.raises(ValueError):
        private.private_directory(missing, create=False)
    assert not private.directory_accessible(missing) and not missing.exists()


def test_checkout_context_distinguishes_push_and_pr_merge(tmp_path):
    env = {"GITHUB_SHA": REV, "GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/main"}
    assert checkout_context(env, REV)["tested_sha_kind"] == "push"
    with pytest.raises(VerificationError):
        checkout_context(env, OTHER)
    path = tmp_path / "event.json"
    path.write_text(json.dumps({"pull_request": {"head": {"sha": OTHER}, "base": {"sha": "c" * 40},
                                                 "merge_commit_sha": REV}}))
    env.update(GITHUB_EVENT_NAME="pull_request", GITHUB_REF="refs/pull/42/merge", GITHUB_EVENT_PATH=str(path))
    context = checkout_context(env, REV, ["c" * 40, OTHER])
    assert context["tested_sha_kind"] == "pr_merge"
    assert context["pr_head_sha"] == OTHER and context["checkout_sha"] == REV
    with pytest.raises(VerificationError):
        checkout_context(env, REV, [OTHER, "c" * 40])


def test_runtime_verifier_uses_real_loopback_http_and_rejects_mismatch(tmp_path, monkeypatch):
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", REV)
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    cfg = settings(tmp_path)
    app = create_app(cfg)
    server = make_server("127.0.0.1", 0, app)
    thread = Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        origin = f"http://127.0.0.1:{server.server_port}"
        assert verify_http(origin, REV, cfg["API_TOKEN"])["matched"]
        for revision, token in ((OTHER, cfg["API_TOKEN"]), (REV, "incorrect")):
            with pytest.raises(VerificationError):
                verify_http(origin, revision, token)
        with pytest.raises(VerificationError):
            verify_http("http://example.invalid", REV, cfg["API_TOKEN"])
    finally:
        server.shutdown(); thread.join(timeout=5); server.server_close()


def test_revision_validator_rejects_short_or_arbitrary_input():
    assert normalize_revision(REV.upper()) == REV
    assert normalize_revision("main") is None
    assert normalize_revision("0" * 40) is None

def test_verifier_refuses_redirect_and_does_not_send_token_to_target(tmp_path):
    from flask import Flask, redirect, request
    app = Flask(__name__)
    requests = []
    @app.get("/api/system/provenance")
    def redirect_identity():
        return redirect("/unexpected")
    @app.get("/unexpected")
    def unexpected():
        requests.append(request.headers.get("Authorization"))
        return "unexpected"
    server = make_server("127.0.0.1", 0, app)
    thread = Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        with pytest.raises(VerificationError, match="Redirect refused"):
            verify_http(f"http://127.0.0.1:{server.server_port}", REV, "synthetic-token")
        assert requests == []
    finally:
        server.shutdown(); thread.join(timeout=5); server.server_close()
