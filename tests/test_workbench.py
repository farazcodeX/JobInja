"""WorkBench acceptance uses synthetic applicants and the actual Flask routes."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO
import json

import pytest
from openpyxl import load_workbook

from jobinja import openai_provider, storage
from jobinja.api import create_app
from jobinja.demo import create_demo_app
from jobinja.storage import Application, JsonApplicationStore, JsonWorkflowStore
from test_manual_intake import AUTH, HR, SyntheticProvider, TEXT, documents, settings


def queue(client, **filters):
    result = client.get("/api/hr/queue", headers=AUTH, query_string=filters)
    assert result.status_code == 200, result.json
    return result.json


def review(client, key, **filters):
    result = client.get(f"/api/hr/review/{key}", headers=AUTH, query_string=filters)
    assert result.status_code == 200, result.json
    return result.json


def stage(client,key,value,revision,**extra):
    return client.patch(f"/api/applications/{key}/workflow", headers=AUTH,
                        json={"stage":value,"revision":revision,**extra})


def note(client,key,revision,text):
    return client.post(f"/api/hr/review/{key}/notes",headers=AUTH,json={"revision":revision,"text":text})


def workbook(client,**filters):
    result=client.get("/api/hr/report",headers=AUTH,query_string=filters)
    assert result.status_code==200
    return load_workbook(BytesIO(result.data))


def seed(config):
    app=create_app(config)
    with app.test_client() as client:
        keys=[]
        for i,(filename,content) in enumerate(documents().items()):
            # Formula-looking posting and applicant strings must stay literal.
            job=client.post("/api/jobs",headers=AUTH,json={"job_title":["=1+1","@SUM(A1)"][i],
                "description":"Review reporting quality."}).json["posting_key"]
            result=client.post(f"/api/jobs/{job}/applicants",headers=AUTH,
                data={"name":f"Synthetic Applicant {i}","resume":(BytesIO(content),filename)})
            assert result.status_code==201
            keys.append(result.json["application_id"])
    return app,keys


def test_queue_filters_paging_navigation_and_scope(tmp_path):
    app,keys=seed(settings(tmp_path))
    with app.test_client() as client:
        first=queue(client,limit=1)
        second=queue(client,limit=1,offset=1)
        assert first["total"]==2 and first["applications"]!=second["applications"]
        assert queue(client,limit=1)["applications"]==first["applications"]
        ordered=[first["applications"][0]["id"],second["applications"][0]["id"]]
        assert set(ordered)==set(keys)
        assert review(client,ordered[0])["next_id"]==ordered[1]
        assert review(client,ordered[1])["previous_id"]==ordered[0]
        assert review(client,ordered[0])["previous_id"] is None
        assert review(client,ordered[1])["next_id"] is None
        assert queue(client,view="approval")["total"]==2
        choice=first["applications"][0]["posting_id"]
        filtered=queue(client,posting=choice,q="Synthetic")
        assert filtered["total"]==1 and filtered["applications"][0]["id"]==ordered[0]
        assert review(client,ordered[0],posting=choice)["next_id"] is None
        assert review(client,ordered[1],posting=choice)["position"] is None
        assert queue(client,q="not-found")["total"]==0
        assert queue(client,sort="oldest")["total"]==2
        assert queue(client,sort="newest")["total"]==2
        assert client.get("/api/hr/queue?limit=101",headers=AUTH).status_code==400
        assert client.get("/api/hr/report?start=2027-01-01&end=2026-01-01",headers=AUTH).status_code==400
        assert stage(client,ordered[1],"needs_hr_review",0).status_code==200
        assert queue(client)["applications"][0]["id"]==ordered[1]
        assert queue(client,view="new")["total"]==1
        assert queue(client,view="attention")["total"]==2
        assert stage(client,ordered[1],"shortlisted",1).status_code==200
        assert queue(client,view="decision")["total"]==1
        assert stage(client,ordered[1],"hired",2).status_code==200
        assert queue(client)["total"]==1
        assert review(client,ordered[1])["position"] is None
        assert queue(client,view="completed")["total"]==1
        assert queue(client,view="all")["metrics"]["completed"]==1
        assert client.get("/api/hr/review/"+("f"*64),headers=AUTH).status_code==404
        assert client.get("/api/resumes/"+("f"*64),headers=AUTH).status_code==404
        for key in keys:
            assert TEXT in review(client,key)["extracted_text"]
            assert client.get("/api/resumes/"+key,headers=AUTH).status_code==200


def test_atomic_review_notes_conflicts_and_audit_redaction(tmp_path):
    cfg=settings(tmp_path)
    app,keys=seed(cfg)
    key,other=keys
    path=f"/api/hr/review/{key}/notes"
    marker="<img src=x onerror=alert(1)> SYNTHETIC_PRIVATE_TEXT"
    with app.test_client() as client:
        assert note(client,key,0,"").status_code==400
        assert note(client,key,0,"x"*1001).status_code==400
        created=note(client,key,0,marker)
        assert created.status_code==201
        nid=created.json["notes"][0]["id"]
        assert note(client,key,0,"stale").status_code==409
        assert stage(client,key,"reviewing",0).status_code==409
        assert client.patch(f"/api/applications/{key}/workflow",headers=AUTH,json={"stage":"hired"}).status_code==409
        assert client.patch(f"/api/hr/review/{other}/notes/{nid}",headers=AUTH,
                            json={"revision":0,"text":"wrong posting"}).status_code==404
        assert client.patch(path+"/"+nid,headers=AUTH,json={"revision":1,"text":"SYNTHETIC_EDITED_NOTE_TEXT"}).status_code==200
        assert stage(client,key,"reviewing",2,note="legacy-private").status_code==200
        assert stage(client,key,"rejected",3).status_code==200
        assert stage(client,key,"reviewing",4).status_code==400
        assert stage(client,key,"new",4,reopen=True).status_code==400
        assert stage(client,key,"reviewing",4,reopen=True).status_code==200
        assert client.delete(path+"/"+nid,headers=AUTH,json={"revision":5}).status_code==200
        state=review(client,key,view="all")
        assert state["revision"]==6 and not state["notes"]
        assert [x["kind"] for x in state["activity"]]==["note_removed","reopened","decision_recorded","stage_changed","note_edited","note_created"]
        assert [x["revision"] for x in state["activity"]]==list(range(6,0,-1))
        assert all(x["schema_version"]==1 and x["actor_scope"]=="workspace" and x["application_id"]==key
                   and len(x["posting_id"])==64 and datetime.fromisoformat(x["timestamp"]).utcoffset()==timedelta(0) for x in state["activity"])
        assert len({x["id"] for x in state["activity"]})==6
        serialized=json.dumps(state["activity"])
        for sensitive in (marker,"SYNTHETIC_PRIVATE_TEXT","legacy-private","SYNTHETIC_EDITED_NOTE_TEXT",TEXT,"Synthetic Applicant",cfg["API_TOKEN"],str(cfg["DATA_DIR"])):
            assert sensitive not in serialized
        assert queue(client,view="all")["metrics"]["actions"]==6
        assert queue(client,view="all")["metrics"]["decisions_recorded"]==1
        today=datetime.now(UTC).date().isoformat()
        assert queue(client,view="all",start=today,end=today)["metrics"]["actions"]==6
        assert queue(client,view="all",start="2000-01-01",end="2000-01-01")["metrics"]["actions"]==0
    with create_app(cfg).test_client() as client:
        assert review(client,key,view="all")["revision"]==6


def test_concurrent_http_edits_exactly_one_winner(tmp_path):
    app,keys=seed(settings(tmp_path))
    key=keys[0]
    def mutate(value):
        with app.test_client() as client:
            return stage(client,key,value,0).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(mutate,["reviewing","on_hold"]))
    assert sorted(results)==[200,409]
    with app.test_client() as client:
        state=review(client,key)
        assert state["revision"]==len(state["activity"])==1


def test_failed_atomic_write_and_corrupt_activity_fail_closed(tmp_path,monkeypatch):
    cfg=settings(tmp_path)
    app,keys=seed(cfg)
    key=keys[0]
    with app.test_client() as client:
        assert note(client,key,0,"first").status_code==201
        file=cfg["DATA_DIR"]/"workflow.json"
        before=file.read_bytes()
        def fail(*args,**kwargs):
            raise OSError("SYNTHETIC_SENSITIVE_PATH")
        with monkeypatch.context() as m:
            m.setattr(storage.os,"replace",fail)
            response=stage(client,key,"reviewing",1)
            assert response.status_code==503 and "SYNTHETIC_SENSITIVE_PATH" not in response.text
        assert file.read_bytes()==before
        assert review(client,key)["revision"]==1
        broken=json.loads(before)
        broken["entries"][key]["activity"]=[]
        file.write_text(json.dumps(broken),encoding="utf-8")
        corrupt=file.read_bytes()
        assert client.get("/api/hr/queue",headers=AUTH).status_code==503
        assert stage(client,key,"reviewing",1).status_code==503
        assert note(client,key,1,"not saved").status_code==503
        assert client.get("/api/hr/report",headers=AUTH).status_code==503
        assert file.read_bytes()==corrupt


def test_legacy_snapshot_preserved_without_invented_activity(tmp_path):
    path=tmp_path/"workflow.json"
    key="a"*64
    path.write_text(json.dumps({"version":1,"entries":{key:{"stage":"reviewing","note":"previous",
        "updated_at":"2026-01-01T10:00:00+00:00","history":[]}}}),encoding="utf-8")
    store=JsonWorkflowStore(path)
    assert store.get(key).revision==0 and not store.get(key).activity
    entry=store.update(key,"shortlisted",expected_revision=0,posting_id="b"*64,actor_scope="workspace",preserve_note=True)
    assert entry.note=="previous" and entry.history[0].note=="previous"
    assert len(entry.activity)==1 and entry.activity[0].previous_stage=="reviewing"


def test_anonymous_and_demo_isolation(tmp_path):
    cfg=settings(tmp_path/"real")
    real,keys=seed(cfg)
    real_file=cfg["DATA_DIR"]/"workflow.json"
    with real.test_client() as client:
        k=keys[0]
        for method,path in (("GET","/api/hr/queue"),("GET",f"/api/hr/review/{k}"),("GET","/api/hr/report"),
                            ("POST",f"/api/hr/review/{k}/notes"),("PATCH",f"/api/applications/{k}/workflow"),
                            ("GET",f"/api/resumes/{k}")):
            assert client.open(path,method=method).status_code==401
        assert client.get("/workflow.json").status_code==404
        assert client.get("/static/workflow.json").status_code==404
        assert note(client,k,0,"real synthetic").status_code==201
    original=real_file.read_bytes()
    with create_demo_app(tmp_path/"demo").test_client() as client:
        result=queue(client)
        assert result["total"]==2 and set(x["id"] for x in result["applications"]).isdisjoint(keys)
        assert client.get("/api/hr/review/"+keys[0]).status_code==404
        assert client.get("/api/hr/queue",environ_base={"REMOTE_ADDR":"192.0.2.1"}).status_code==403
        demo_id=result["applications"][0]["id"]
        assert note(client,demo_id,0,"demo synthetic").status_code==201
        assert review(client,demo_id)["activity"][0]["actor_scope"]=="demo"
        assert workbook(client,view="all")["صف بررسی"].max_row==3
    assert real_file.read_bytes()==original


def test_employer_scope_mismatch_fails_closed(tmp_path):
    cfg=settings(tmp_path)
    app,keys=seed(cfg)
    store=JsonApplicationStore(cfg["DATA_DIR"]/"applications.json")
    with store.run() as run:
        run.register(Application(source="jobinja",employer_id="another-employer",job_id="foreign",
            application_id="one",candidate_name="Synthetic foreign",job_title="Foreign",job_description=None))
    with app.test_client() as client:
        assert client.get("/api/hr/queue",headers=AUTH).status_code==503
        assert client.get("/api/hr/report",headers=AUTH).status_code==503
        assert note(client,keys[0],0,"not saved").status_code==503


def test_workload_export_scope_literal_strings_and_approval_revocation(tmp_path,monkeypatch):
    monkeypatch.setattr(openai_provider,"OpenAIEvaluationProvider",SyntheticProvider)
    cfg=settings(tmp_path)
    app,keys=seed(cfg)
    with app.test_client() as client:
        rows=queue(client,view="all")["applications"]
        assert all(row["score"] is None for row in rows)
        key=keys[0]
        posting=next(row["posting_id"] for row in rows if row["id"]==key)
        job_path="/api/jobs/"+posting+"/rubric"
        assert client.post(job_path,headers=HR,json={"version":"v1","criteria":[{"id":"work","requirement":"Review reporting quality","weight":100}]}).status_code==201
        row,=client.get("/api/rubric",headers=AUTH).json["rubrics"]
        decision={k:row[k] for k in ("employer_id","job_id","version","fingerprint","provider","model")}
        decision.update(action="approve",authorize_external=True,approved_by="Synthetic HR",expires_at=(datetime.now(UTC)+timedelta(days=1)).isoformat())
        assert client.post("/api/rubric/decision",headers=HR,json=decision).status_code==200
        assert client.post(f"/api/applications/{key}/retry",headers=AUTH).json["evaluation_status"]=="completed"
        assert queue(client,posting=posting)["applications"][0]["score"]==100
        book=workbook(client,posting=posting)
        sheet=book["صف بررسی"]
        assert sheet.max_row==2 and sheet["C2"].value=="=1+1" and sheet["C2"].data_type=="s"
        assert sheet["H2"].value==100
        assert "Synthetic Applicant" not in str(list(sheet.values)) and TEXT not in str(list(sheet.values))
        book.close()
        # A corrupt registry and an expired approval must withhold the saved
        # score in both the queue and generated workbook (no recomputation).
        registry=cfg["RUBRIC_APPROVALS"]
        valid=registry.read_bytes()
        registry.write_bytes(b"corrupted")
        assert queue(client,posting=posting)["applications"][0]["score"] is None
        expired=json.loads(valid)
        expired["approvals"][0]["approved_at"]="2025-01-01T00:00:00Z"
        expired["approvals"][0]["expires_at"]="2025-01-02T00:00:00Z"
        registry.write_text(json.dumps(expired),encoding="utf-8")
        assert queue(client,posting=posting)["applications"][0]["score"] is None
        expired_book=workbook(client,posting=posting)
        assert expired_book["صف بررسی"]["H2"].value is None
        expired_book.close()
        registry.write_bytes(valid)
        assert queue(client,posting=posting)["applications"][0]["score"]==100
        assert client.post("/api/rubric/decision",headers=HR,json=decision|{"action":"revoke"}).status_code==200
        assert queue(client,posting=posting)["applications"][0]["score"] is None
        book=workbook(client,posting=posting)
        assert book["صف بررسی"]["H2"].value is None
        book.close()
        assert note(client,key,0,"after revocation").status_code==201
        assert review(client,key)["activity"][0]["evaluation_state"]=="blocked"


def test_workbook_formula_like_values_are_literal():
    from jobinja.reporting import export_hr_workload
    values=["=1+1","+SUM(A1)","-1+2","@SUM(1)","\t=1","\n=1"]
    book=load_workbook(export_hr_workload([{"job_title":value} for value in values],{"stage_counts":{},"activity_by_day":{}}))
    cells=[book["صف بررسی"].cell(i+2,3) for i in range(len(values))]
    assert [c.value for c in cells]==values and all(c.data_type=="s" for c in cells)
    book.close()


def test_note_actor_scope_and_explicit_correction(tmp_path):
    cfg=settings(tmp_path)
    app,keys=seed(cfg)
    key=keys[0]
    with app.test_client() as client:
        posting=next(row["posting_id"] for row in queue(client)["applications"] if row["id"]==key)
    store=JsonWorkflowStore(cfg["DATA_DIR"]/"workflow.json")
    entry=store.update_note(key,"create",expected_revision=0,posting_id=posting,actor_scope="local",
                            evaluation_state="unknown",text="local note")
    with app.test_client() as client:
        nid=entry.notes[0].id
        assert not review(client,key)["notes"][0]["can_edit"]
        assert client.patch(f"/api/hr/review/{key}/notes/{nid}",headers=AUTH,
                            json={"revision":1,"text":"not allowed"}).status_code==403
        assert stage(client,key,"hired",1).status_code==200
        assert stage(client,key,"rejected",2).status_code==400
        assert stage(client,key,"rejected",2,reopen=True).status_code==200
        assert review(client,key,view="all")["activity"][0]["kind"]=="decision_corrected"
