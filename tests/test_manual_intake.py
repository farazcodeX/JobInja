"""Local HR intake uses the real pipeline; only the external provider is substituted."""
from datetime import UTC, datetime, timedelta
from io import BytesIO
import json

from docx import Document
from openpyxl import load_workbook
import pymupdf

from jobinja.api import create_app
from jobinja import openai_provider
from jobinja.storage import JsonApplicationStore


AUTH = {'Authorization': 'Bearer synthetic-token'}
HR = AUTH | {'X-HR-Token': 'synthetic-hr-token'}
TEXT = 'Synthetic applicant built Python reporting pipelines and reviewed data quality.'


class SyntheticProvider:
    name = 'openai'
    model = 'synthetic-manual'
    calls = 0

    def __init__(self, model):
        assert model == self.model

    def assess(self, instructions, input_json):
        type(self).calls += 1
        data = json.loads(input_json)
        assert TEXT in data['resume_text']
        return json.dumps({'summary_fa': 'متقاضی در گزارش‌گیری تجربه دارد. کیفیت داده را بررسی کرده است.',
                           'score_reason_fa': 'شواهد مرتبط در رزومه وجود دارد.',
                           'criteria': [{'criterion_id': c['id'], 'status': 'met', 'evidence': TEXT}
                                        for c in data['job_rubric']['criteria']]})


def settings(root):
    return dict(DATA_DIR=root/'data', API_TOKEN='synthetic-token', HR_APPROVAL_TOKEN='synthetic-hr-token',
                MANIFEST=None, EMPLOYER_CONTRACT=None, BROWSER_STATE=None, HR_SHARE=None,
                EMPLOYER_ID='synthetic-local-owner', BROWSER_AI_AUTHORIZED=True,
                OPENAI_MODEL='synthetic-manual', GEMINI_MODEL=None, RUBRIC_APPROVALS=root/'approvals.json')


def documents():
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50, 50), TEXT)
        pdf_bytes = pdf.tobytes()
    doc = Document()
    doc.add_paragraph(TEXT)
    buf = BytesIO()
    doc.save(buf)
    return {'resume.pdf': pdf_bytes, 'resume.docx': buf.getvalue()}


def test_manual_intake_approval_retry_and_revocation(tmp_path, monkeypatch):
    monkeypatch.setattr(openai_provider, 'OpenAIEvaluationProvider', SyntheticProvider)
    SyntheticProvider.calls = 0
    config = settings(tmp_path)
    with create_app(config).test_client() as client:
        assert client.get('/healthz').json == {'status': 'alive'}
        assert client.get('/api/readiness').status_code == 401
        assert client.get('/api/readiness', headers=AUTH).json == {'status': 'ready'}
        key = client.post('/api/jobs', headers=AUTH, json={'job_title':'Synthetic local role',
            'description':'Review reporting quality.'}).json['posting_key']
        endpoint = f'/api/jobs/{key}'
        def upload(filename, content):
            return client.post(endpoint+'/applicants', headers=AUTH,
                               data={'name':'Synthetic only', 'resume':(BytesIO(content), filename)})
        assert upload('damaged.pdf', b'%PDF-1.4\ncorrupt').status_code == 400
        assert upload('wrong.docx', b'garbage').status_code == 400
        files = documents()
        for name, content in files.items():
            response = upload(name, content)
            assert response.status_code == 201, response.json
            assert response.json['evaluation_status'] == 'blocked'
            assert upload(name, content).status_code == 409
        assert SyntheticProvider.calls == 0
        rubric = dict(version='v1', criteria=[dict(id='work',requirement='Review reporting quality',weight=100)])
        assert client.post(endpoint+'/rubric', headers=AUTH, json=rubric).status_code == 403
        response = client.post(endpoint+'/rubric', headers=HR, json=rubric)
        assert response.status_code == 201, response.json
        row, = client.get('/api/rubric', headers=AUTH).json['rubrics']
        assert row['approval_status'] == 'blocked'
        apps = client.get('/api/applications', headers=AUTH).json['applications']
        for app in apps:
            detail = client.get('/api/applications/'+app['id'], headers=AUTH).json
            assert detail['retry_available'] and detail['extracted_characters'] >= len(TEXT)
            if detail['resume_metadata']['file_type'] == 'PDF':
                assert detail['resume_metadata']['page_count'] == 1
            assert detail['evaluation'] is None
            assert client.post('/api/applications/'+app['id']+'/retry', headers=AUTH).json['evaluation_status'] == 'blocked'
        assert SyntheticProvider.calls == 0
        decision = {k: row[k] for k in ('employer_id','job_id','version','fingerprint','provider','model')}
        decision |= dict(action='approve', authorize_external=True, approved_by='Synthetic HR',
                         expires_at=(datetime.now(UTC)+timedelta(days=1)).isoformat())
        assert client.post('/api/rubric/decision', headers=HR,json=decision).status_code == 200
        for app in apps:
            path='/api/applications/'+app['id']
            response=client.post(path+'/retry',headers=AUTH)
            assert response.status_code == 200, response.json
            assert response.json['evaluation_status'] == 'completed'
            assert client.post(path+'/retry',headers=AUTH).status_code == 409
            detail=client.get(path,headers=AUTH).json
            assert detail['score'] == 100 and not detail['retry_available']
            assert client.patch(path+'/workflow', headers=AUTH, json={'stage':'shortlisted','note':'Synthetic review'}).status_code == 200
        assert SyntheticProvider.calls == 2
        workbook=load_workbook(BytesIO(client.get('/api/export',headers=AUTH).data))
        assert workbook.active.max_row == 3 and all(workbook.active[f'E{i}'].value == 100 for i in (2,3))
        workbook.close()
        assert client.post('/api/rubric/decision',headers=HR,json=decision|{'action':'revoke'}).status_code == 200
        workbook=load_workbook(BytesIO(client.get('/api/export',headers=AUTH).data))
        assert all(workbook.active[f'E{i}'].value is None for i in (2,3))
        workbook.close()
    with create_app(config).test_client() as client:
        rows = client.get('/api/applications',headers=AUTH).json['applications']
        assert len(rows)==2 and all(r['score'] is None and r['review_stage']=='shortlisted' for r in rows)
        assert client.get('/api/jobs',headers=AUTH).json['jobs'][0]['applicant_count']==2
    records=JsonApplicationStore(config['DATA_DIR']/'applications.json').records()
    assert len(records)==2 and all(r.evaluation and r.application.key[0]=='manual' for r in records)
    assert SyntheticProvider.calls == 2
    wrong=config|{'EMPLOYER_ID':'other-owner'}
    with create_app(wrong).test_client() as client:
        assert client.get('/api/applications',headers=AUTH).status_code==503


def test_interrupted_archive_can_be_restored_by_exact_reupload(tmp_path):
    config = settings(tmp_path) | {'BROWSER_AI_AUTHORIZED':False}
    with create_app(config).test_client() as client:
        key=client.post('/api/jobs',headers=AUTH,json={'job_title':'Synthetic local role'}).json['posting_key']
        contents=documents()['resume.pdf']
        def upload():
            return client.post(f'/api/jobs/{key}/applicants',headers=AUTH,data={'name':'Synthetic applicant','resume':(BytesIO(contents),'resume.pdf')})
        assert upload().status_code==201
        store=JsonApplicationStore(config['DATA_DIR']/'applications.json')
        original,=store.records()
        (config['DATA_DIR']/'resumes'/original.resume_path).unlink()
        assert upload().status_code==200
        restored,=store.records()
        assert restored.application.key==original.application.key and restored.extracted_text==original.extracted_text
        assert (config['DATA_DIR']/'resumes'/restored.resume_path).read_bytes()==contents
        assert upload().status_code==409


def test_unsafe_docx_upload_leaves_no_application(tmp_path):
    from zipfile import ZipFile
    data = BytesIO(documents()["resume.docx"])
    with ZipFile(data, "a") as archive:
        archive.writestr("../outside.xml", "synthetic")
    data.seek(0)
    with create_app(settings(tmp_path) | {"BROWSER_AI_AUTHORIZED": False}).test_client() as client:
        key = client.post("/api/jobs", headers=AUTH, json={"job_title": "Synthetic role"}).json["posting_key"]
        endpoint = f"/api/jobs/{key}/applicants"
        response = client.post(endpoint, headers=AUTH, data={"name": "Synthetic", "resume": (data, "resume.docx")})
        assert response.status_code == 400
        assert client.get("/api/applications", headers=AUTH).json["total"] == 0
    assert not (tmp_path / "outside.xml").exists()


def test_concurrent_duplicate_uploads_commit_exactly_one_application(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    import jobinja.hr as hr

    config = settings(tmp_path) | {"BROWSER_AI_AUTHORIZED": False}
    app = create_app(config)
    entered, release = Event(), Event()
    collect = hr.collect_and_report

    def blocked_collect(*args, **kwargs):
        entered.set()
        assert release.wait(10), "test must release the first upload"
        return collect(*args, **kwargs)

    monkeypatch.setattr(hr, "collect_and_report", blocked_collect)
    with app.test_client() as client:
        key = client.post("/api/jobs", headers=AUTH, json={"job_title": "Synthetic role"}).json["posting_key"]
    content = documents()["resume.pdf"]

    def upload():
        with app.test_client() as client:
            return client.post(f"/api/jobs/{key}/applicants", headers=AUTH,
                data={"name": "Synthetic", "resume": (BytesIO(content), "resume.pdf")}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(upload)
        try:
            assert entered.wait(10)
            assert pool.submit(upload).result(timeout=10) == 409
        finally:
            release.set()
        assert first.result(timeout=10) == 201
    assert upload() == 409
    records = JsonApplicationStore(config["DATA_DIR"] / "applications.json").records()
    assert len(records) == 1
    assert len(list((config["DATA_DIR"] / "resumes").glob("*.pdf"))) == 1
