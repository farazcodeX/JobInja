"""Local HR regression checks with synthetic records only."""
import io
import json
import time
from zipfile import ZipFile
from urllib.parse import unquote

from openpyxl import load_workbook
import pytest

from jobinja.api import create_app
from jobinja.backup import create_backup, restore_backup, BackupError
from jobinja.demo import create_demo_app, run_demo
from jobinja.storage import Application, JsonApplicationStore


def client_for(data, **options):
    config = dict(DATA_DIR=data, API_TOKEN="unit", MANIFEST=None, EMPLOYER_CONTRACT=None,
                  GEMINI_MODEL=None, OPENAI_MODEL=None, RUBRIC_APPROVALS=None)
    client = create_app(config | options).test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer unit"
    return client


def scan(c):
    start = c.post("/api/scan")
    assert start.status_code == 202
    for _ in range(500):
        state = c.get(start.headers["Location"]).json["status"]
        if state != "running":
            return state
        time.sleep(.01)
    pytest.fail("Scan stalled")


def test_demo_failure_releases_lock(tmp_path, monkeypatch):
    import jobinja.demo as demo
    c = create_demo_app(tmp_path).test_client()
    with monkeypatch.context() as m:
        m.setattr(demo, "run_demo", lambda path: 1/0)
        assert scan(c) == "failed"
    assert scan(c) == "completed"
    assert (tmp_path/"demo-scans.lock").exists()
    assert len(c.get("/api/scans").json["scans"]) == 2


def test_demo_restore_twice_and_rescan(tmp_path):
    d = tmp_path/"demo"
    c = create_demo_app(d).test_client()
    for _ in range(2):
        assert scan(c) == "completed"
    a = c.get("/api/applications").json["applications"][0]
    path = "/api/applications/"+a["id"]
    for stage in ("reviewing","hired"):
        assert c.patch(path+"/workflow", json=dict(stage=stage,note=stage,revision=c.get(path).json["workflow_revision"])).status_code == 200
    assert c.post("/api/jobs", json={"job_title":"HR"}).status_code == 201
    z = create_backup(d,tmp_path/"safe")["archive_path"]
    assert scan(c) == "completed"
    with pytest.raises(RuntimeError):
        client_for(d)
    with pytest.raises(BackupError):
        restore_backup(z,d)
    for n in range(2):
        target = tmp_path/str(n)
        restore_backup(z,target)
        other = create_demo_app(target).test_client()
        assert scan(other) == "completed"
        assert len(other.get("/api/scans").json["scans"]) == 3
        assert other.get("/api/dashboard").json["posting_count"] == 3
        assert other.get(path).json["workflow_note"] == "hired"
        assert other.get(path).json["workflow_history"][0]["stage"] == "reviewing"
        assert other.get("/api/applications").json["total"] == 2


def test_scoped_postings(tmp_path):
    store = JsonApplicationStore(tmp_path/"applications.json")
    with store.run() as batch:
        for employer in ("alpha","beta"):
            batch.register(Application(source="jobinja",employer_id=employer,job_id="same",
                application_id="1",candidate_name=employer,job_title="Analyst",job_description=None))
    c = client_for(tmp_path)
    a,b = c.get("/api/jobs").json["jobs"]
    assert a["posting_key"] != b["posting_key"]
    for row in (a,b):
        assert row["applicant_count"] == 1
        assert c.get("/api/applications?posting_key="+row["posting_key"]).json["total"] == 1
    url = "/api/jobs/"+a["posting_key"]
    assert c.patch(url,json=dict(job_title="Edited", archived=True)).status_code == 200
    assert c.delete(url).status_code == 409
    assert c.patch(url,json=dict(archived=False)).status_code == 200
    assert {r["job_title"] for r in c.get("/api/applications").json["applications"]} == {"Analyst","Edited"}


@pytest.mark.parametrize("ext",["pdf","docx"])
def test_upload_and_portable_report(tmp_path,ext):
    demo=tmp_path/"source"
    run_demo(demo)
    original=next((demo/"resumes").glob("*."+ext)).read_bytes()
    c=client_for(tmp_path/"private")
    keys=[c.post("/api/jobs",json=dict(job_title="Staff")).json["posting_key"] for _ in range(2)]
    def upload(key):
        return c.post("/api/jobs/"+key+"/applicants",data={"name":"Test","resume":(io.BytesIO(original),"sample."+ext)})
    assert upload(keys[0]).status_code == 201
    assert upload(keys[0]).status_code == 409
    assert c.delete("/api/jobs/"+keys[0]).status_code == 409
    assert c.delete("/api/jobs/"+keys[1]).status_code == 200
    assert c.get("/api/applications").json["applications"][0]["status"] == "extracted"
    archive=c.get("/api/export/bundle")
    assert archive.status_code == 200
    with ZipFile(io.BytesIO(archive.data)) as z:
        sheet=load_workbook(io.BytesIO(z.read("report.xlsx"))).active
        assert z.read(unquote(sheet["C2"].hyperlink.target)) == original
        assert sheet["L2"].value == c.get("/api/jobs").json["jobs"][0]["job_id"]


def test_head_does_not_regenerate(tmp_path,monkeypatch):
    c=create_demo_app(tmp_path).test_client()
    monkeypatch.setattr("jobinja.api.export_report",lambda *a,**k:pytest.fail("unexpected write"))
    assert c.head("/api/export").status_code == 200
    assert c.get("/api/reports").status_code == 200


def test_admin_approval_binding(tmp_path):
    manifest=tmp_path/"manifest.json"
    manifest.write_text(json.dumps(dict(employer_id="org",postings=[dict(title="Role",applications=[],
        rubric=dict(job_id="1",version="v1",description="Sample",criteria=[dict(id="1",requirement="Task",weight=100)]))])))
    c=client_for(tmp_path/"data",MANIFEST=manifest,HR_APPROVAL_TOKEN="separate",OPENAI_MODEL="test",
                 RUBRIC_APPROVALS=tmp_path/"approval.json")
    def current():
        return c.get("/api/rubric").json["rubrics"][0]
    row=current()
    assert row["approval_status"]=="blocked"
    body=dict(row,action="approve",approved_by="HR",authorize_external=True)
    url="/api/rubric/decision"
    assert c.post(url,json=body).status_code==403
    c.environ_base["HTTP_X_HR_TOKEN"]="separate"
    for field in ("job_id","version","fingerprint","model","provider","employer_id"):
        assert c.post(url,json=body|{field:"different"}).status_code==409
    assert c.post(url,json=body|{"authorize_external":False}).status_code==400
    assert c.post(url,json=body|{"expires_at":"2020-01-01T00:00:00Z"}).status_code==400
    assert c.post(url,json=body).status_code==200
    assert current()["approval_status"]=="approved"
    assert c.post(url,json=body|{"action":"revoke"}).status_code==200
    assert current()["approval_status"]=="blocked"
    revised=body|{"action":"revise","next_version":"v2",
                  "criteria":[{"id":"1","requirement":"New task","weight":100}]}
    assert c.post(url,json=revised).status_code==200
    assert current()["version"]=="v2"
    assert current()["fingerprint"] != row["fingerprint"]
    assert current()["approval_status"]=="blocked"
    assert c.post(url,json=body).status_code==409
