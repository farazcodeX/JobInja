"""Portable webhook contract and real synthetic Flask worker regression."""
import base64
import json
from pathlib import Path
import subprocess
from threading import Event

import pytest

from test_download_pipeline import (
    HEADERS, EMPLOYER, fake_gemini, manifest_settings, original_pdf,
    saved_evaluation, wait_for,
)
from jobinja.api import create_app
from jobinja.storage import JsonApplicationStore

WORKFLOW = Path(__file__).resolve().parents[1] / "workflows/jobinja-webhook-intake.json"
NODES = {n["name"]: n for n in json.loads(WORKFLOW.read_text(encoding="utf-8"))["nodes"]}


def payload(content=None):
    return dict(employer_id=EMPLOYER, job_id="p1", application_id="a1",
                candidate_name="Synthetic applicant", job_title="Synthetic reporting",
                filename="synthetic.pdf",
                resume_base64=base64.b64encode(original_pdf() if content is None else content).decode())


def code(name, value, *, run_id="a"*32, attempt=0, configured=True):
    """Execute the actual exported JS using Node; not an n8n runtime test."""
    js = NODES[name]["parameters"]["jsCode"]
    if configured:
        js = js.replace('const apiBaseUrl = "";', 'const apiBaseUrl = "https://synthetic.invalid";')
    harness = """
const fs=require('node:fs');const a=JSON.parse(fs.readFileSync(0,'utf8'));
const f=new Function('$input','$','$runIndex',a.js);
console.log(JSON.stringify(f({first:()=>({json:a.value})},
  ()=>({first:()=>({json:{runId:a.run_id}})}),a.attempt)[0].json));
"""
    result = subprocess.run(["node", "-e", harness], input=json.dumps(
        dict(js=js, value=value, run_id=run_id, attempt=attempt)),
        capture_output=True, text=True, check=True, timeout=15)
    return json.loads(result.stdout)


def test_portable_workflow_security_and_graph():
    w = json.loads(WORKFLOW.read_text(encoding="utf-8"))
    assert not w["active"] and not w["pinData"]
    assert w["settings"]["saveDataErrorExecution"] == w["settings"]["saveDataSuccessExecution"] == "none"
    assert not w["settings"]["saveManualExecutions"] and not w["settings"]["saveExecutionProgress"]
    assert NODES["Authenticated Intake"]["parameters"]["authentication"] == "headerAuth"
    assert all("credentials" not in n for n in NODES.values())
    assert all(n["type"] not in {"n8n-nodes-base.scheduleTrigger", "n8n-nodes-base.emailSend"} for n in NODES.values())
    for name in ("Submit Intake", "Read Intake Status"):
        params = NODES[name]["parameters"]
        assert params["genericAuthType"] == "httpHeaderAuth"
        assert not params["options"]["redirect"]["redirect"]["followRedirects"]
        assert params["options"]["timeout"] == 10000
    edges = w["connections"]
    assert edges["Submission Outcome"]["main"][0][0]["node"] == "Reply"
    assert edges["Continue Polling"]["main"][0][0]["node"] == "Wait Before Status"
    assert edges["Completed"]["main"][1][0]["node"] == "Flag Processing Outcome"


@pytest.mark.parametrize("change,status", [
    ({}, None), ({"job_id": ""}, 400), ({"resume_base64": "!!!="}, 400),
    ({"filename": "../x.pdf"}, 400), ({"filename": "x.exe"}, 400),
    ({"approval": "approved"}, 400), ({"candidate_name": 1}, 400),
])
def test_exported_webhook_validator(change, status):
    outcome = code("Validate Intake", {"body": payload() | change})
    if status is None:
        assert outcome["payload"]["application_id"] == "a1"
    else:
        assert outcome["httpStatus"] == status and "payload" not in outcome


def test_unconfigured_owner_url_fails_closed():
    assert code("Validate Intake", {"body": payload()}, configured=False)["httpStatus"] == 503


@pytest.mark.parametrize("state,expected", [
    ({"statusCode":202,"body":{"run_id":"a"*32,"status":"running"}}, "accepted"),
    ({"statusCode":409,"body":{"run_id":"b"*32,"status":"running"}}, "retry_required"),
    ({"statusCode":503}, "retry_required"), ({"error":"private transport error"}, "retry_required"),
    ({"statusCode":403}, "rejected"), ({"statusCode":401}, "rejected"),
    ({"statusCode":202,"body":{"run_id":"bad","status":"running"}}, "retry_required"),
])
def test_submission_outcomes(state, expected):
    result = code("Submission Outcome", state)
    assert result["status"] == expected
    assert ("runId" in result) == (expected == "accepted")
    assert "private transport error" not in json.dumps(result)


@pytest.mark.parametrize("response,attempt,expected", [
    ({"statusCode":200,"body":{"run_id":"a"*32,"status":"completed"}}, 0, "completed"),
    ({"statusCode":200,"body":{"run_id":"a"*32,"status":"partial","reason_code":"evaluation_blocked"}}, 0, "partial"),
    ({"statusCode":200,"body":{"run_id":"b"*32,"status":"completed"}}, 0, "status_unconfirmed"),
    ({"statusCode":503}, 0, "polling"), ({"error":"timeout"}, 29, "poll_timeout"),
    ({"statusCode":200,"body":{"run_id":"a"*32,"status":"running"}}, 29, "poll_timeout"),
    ({"statusCode":401}, 0, "status_unconfirmed"),
])
def test_polling_terminal_and_retry(response, attempt, expected):
    assert code("Poll Outcome", response, attempt=attempt)["status"] == expected


def post(client, data, headers=HEADERS):
    return client.post("/api/employer/intake", headers=headers, json=data)


def terminal(client, response):
    assert response.status_code == 202
    return wait_for(lambda: client.get(response.headers["Location"], headers=HEADERS).json)


def test_json_auth_validation_scope(tmp_path, monkeypatch):
    cfg = manifest_settings(tmp_path)
    calls = fake_gemini(monkeypatch)
    client = create_app(cfg).test_client()
    data = payload()
    assert post(client, data, {}).status_code == 401
    assert post(client, data, {"Authorization":"Bearer wrong"}).status_code == 401
    for invalid in ([], data | {"resume_base64":"!!!"}, data | {"job_id":""}, data | {"approval":True}):
        assert post(client, invalid).status_code == 400
    for mismatch in ({"employer_id":"other"}, {"job_id":"other"}):
        assert post(client, data | mismatch).status_code == 403
    assert not calls


def test_json_delivery_concurrent_duplicate_and_recovery(tmp_path, monkeypatch):
    cfg = manifest_settings(tmp_path)
    rejected_calls = fake_gemini(monkeypatch, fail=True)
    client = create_app(cfg).test_client()
    data = payload()
    assert terminal(client, post(client, data))["status"] == "partial"
    assert len(rejected_calls) == 2  # bounded adapter retries
    calls = fake_gemini(monkeypatch)
    entered, release = Event(), Event()
    from jobinja import api
    original = api.collect_received_resume
    def held(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        return original(*args, **kwargs)
    monkeypatch.setattr(api, "collect_received_resume", held)
    response = post(client, data)
    try:
        assert response.status_code == 202 and entered.wait(5)
        duplicate = post(client, data)
        assert duplicate.status_code == 409
        assert code("Submission Outcome", {"statusCode":409,"body":duplicate.json})["status"] == "retry_required"
    finally:
        release.set()
    assert terminal(client, response)["status"] == "completed"
    assert terminal(client, post(client, data))["status"] == "completed"
    assert len(calls) == 1
    row, _ = saved_evaluation(cfg, client, model="fixture")
    assert row.resume_path


@pytest.mark.parametrize("modification", ["missing", "invalid", "expired", "revoked"])
def test_json_approval_failure_never_calls_provider(tmp_path, monkeypatch, modification):
    cfg = manifest_settings(tmp_path)
    path = cfg["RUBRIC_APPROVALS"]
    registry = json.loads(path.read_text())
    if modification == "missing":
        registry["approvals"] = []
    elif modification == "invalid":
        registry["approvals"][0]["fingerprint"] = "0"*64
    elif modification == "expired":
        registry["approvals"][0]["expires_at"] = "2026-01-02T10:00:00Z"
    else:
        registry["approvals"][0]["revoked_at"] = "2026-01-02T10:00:00Z"
    path.write_text(json.dumps(registry))
    calls = fake_gemini(monkeypatch)
    client = create_app(cfg).test_client()
    status = terminal(client, post(client, payload()))
    assert status["status"] == "partial" and status["reason_code"] == "evaluation_blocked"
    row, = JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
    assert row.current_evaluation is None and not calls
    from io import BytesIO
    from openpyxl import load_workbook
    item, = client.get("/api/applications", headers=HEADERS).json["applications"]
    profile = client.get("/api/applications/" + item["id"], headers=HEADERS).json
    assert item["score"] is None and profile["evaluation"] is None
    report = client.get("/api/export", headers=HEADERS)
    assert report.status_code == 200
    workbook = load_workbook(BytesIO(report.data))
    try:
        assert workbook.active["E2"].value is None
    finally:
        workbook.close()


@pytest.mark.parametrize("changes", [
    {"applied_at": "not-a-date"},
    {"applied_at": "123"},
    {"candidate_name": "Synthetic\x00applicant"},
    {"filename": "NUL.pdf"},
    {"filename": "bad?.pdf"},
    {"resume_base64": "AB=="},
    {"resume_base64": ""},
])
def test_invalid_json_metadata_rejected_before_worker(tmp_path, monkeypatch, changes):
    cfg = manifest_settings(tmp_path)
    calls = fake_gemini(monkeypatch)
    client = create_app(cfg).test_client()
    data = payload() | changes
    assert post(client, data).status_code == 400
    assert not JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
    assert client.get("/api/scan/status", headers=HEADERS).json["status"] == "idle"
    assert not calls


def test_invalid_document_and_malformed_json_do_not_create_work(tmp_path, monkeypatch):
    cfg = manifest_settings(tmp_path)
    calls = fake_gemini(monkeypatch)
    client = create_app(cfg).test_client()
    assert client.post("/api/employer/intake", headers=HEADERS,
                       data="{", content_type="application/json").status_code == 400
    for data in (payload(b"not a PDF"), payload(b"%PDF-1.7\n%%EOF"),
                 payload() | {"filename": "synthetic.docx"}):
        assert post(client, data).status_code == 400
    assert not JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
    assert not calls


@pytest.mark.parametrize("changes", [
    {"candidate_name": "Synthetic\x00applicant"}, {"filename": "NUL.pdf"},
    {"filename": "bad?.pdf"}, {"resume_base64": "AB=="}, {"applied_at": "123"},
])
def test_webhook_rejects_unsafe_metadata(changes):
    assert code("Validate Intake", {"body": payload() | changes})["httpStatus"] == 400


def test_json_oversized_original_rejected(tmp_path, monkeypatch):
    cfg = manifest_settings(tmp_path)
    calls = fake_gemini(monkeypatch)
    client = create_app(cfg).test_client()
    data = payload(b"x" * (8 * 1024 * 1024 + 1))
    assert post(client, data).status_code == 413
    assert not JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
    assert not calls


def test_exact_run_status_after_orphaned_worker_restart(tmp_path, monkeypatch):
    cfg = manifest_settings(tmp_path)
    calls = fake_gemini(monkeypatch)
    client = create_app(cfg).test_client()
    data = payload()
    original = terminal(client, post(client, data))
    scans = cfg["DATA_DIR"] / "scans.json"
    runs = json.loads(scans.read_text())
    orphan = "f" * 32
    runs[orphan] = {"run_id": orphan, "status": "running", "source": "real"}
    scans.write_text(json.dumps(runs))
    restarted = create_app(cfg).test_client()
    assert restarted.get("/api/scan/status?run_id="+orphan, headers=HEADERS).json["reason_code"] == "worker_interrupted"
    assert restarted.get("/api/scan/status?run_id="+original["run_id"], headers=HEADERS).json["status"] == "completed"
    retry = terminal(restarted, post(restarted, data))
    assert retry["status"] == "completed" and retry["run_id"] != orphan
    assert len(JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()) == len(calls) == 1
