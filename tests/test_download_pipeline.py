"""Acceptance tests for actual browser and API handoffs, using only synthetic data."""
from functools import partial
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from openpyxl import load_workbook
from playwright.sync_api import sync_playwright, expect
import pymupdf
import pytest

from browser_employer_fixture import approved, contract, fixture_app, serve
from jobinja.api import create_app
from jobinja.browser_agent import EmployerBrowser
from jobinja.evaluation import Criterion, JobRubric
from jobinja.storage import Checkpoint, JsonApplicationStore

HEADERS = {"Authorization": "Bearer synthetic-handoff-token"}
EMPLOYER = "synthetic-employer"
TEXT = "This synthetic resume describes weekly reporting and data checks."


def fake_gemini(monkeypatch, *, fail=False):
    """Simulate only HTTP transport, exercising the real adapter and its validators."""
    calls = []

    class Transport:
        def open(self, request, timeout):
            payload = json.loads(request.data)
            source = json.loads(payload["contents"][0]["parts"][0]["text"])
            assert source["resume_text"].strip() == TEXT
            assert source["job_rubric"]["job_id"] == "p1"
            assert timeout == 30
            calls.append(source)
            if fail:
                raise HTTPError(request.full_url, 503, "synthetic error", {}, None)
            answer = {"summary_fa": "تجربه گزارش هفتگی ثبت شده است. شواهد بررسی شد.",
                      "score_reason_fa": "شواهد مرتبط گزارش هفتگی وجود دارد.",
                      "criteria": [{"criterion_id": "test", "status": "met",
                                    "evidence": "weekly reporting"}]}
            if len(source["job_rubric"]["criteria"]) > 1:
                answer["criteria"] += [
                    {"criterion_id": "daily", "status": "partial", "evidence": "weekly reporting"},
                    {"criterion_id": "cert", "status": "insufficient_evidence", "evidence": ""},
                ]
            return BytesIO(json.dumps({
                "candidates": [{"finishReason": "STOP", "content": {
                    "parts": [{"text": json.dumps(answer)}]}}],
                "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 50,
                                  "totalTokenCount": 150},
            }).encode())

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test")
    monkeypatch.setattr("jobinja.gemini.build_opener", lambda *_: Transport())
    monkeypatch.setattr("jobinja.gemini.time.sleep", lambda _: None)
    return calls


def settings(tmp_path, model="fixture"):
    return dict(API_TOKEN="synthetic-handoff-token", DATA_DIR=tmp_path / "data",
                EMPLOYER_ID=EMPLOYER, OPENAI_MODEL=None, GEMINI_MODEL=model,
                HR_SHARE=None, BROWSER_AI_AUTHORIZED=True,
                MANIFEST=None, EMPLOYER_CONTRACT=None, BROWSER_STATE=None)


def original_pdf():
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), TEXT)
        return pdf.tobytes()


def wait_for(get, *, timeout=150):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = get()
        if status["status"] != "running":
            return status
        time.sleep(0.08)
    pytest.fail("The processing worker did not finish.")


def manifest_settings(tmp_path):
    config = settings(tmp_path)
    rubric = contract().navigation.rubrics["p1"]
    manifest = tmp_path / "scope.json"
    manifest.write_text(json.dumps({"employer_id": EMPLOYER, "postings": [
        {"title": "Synthetic reporting", "rubric": rubric.model_dump(mode="json"),
         "applications": []}]}))
    config.update(MANIFEST=manifest,
                  RUBRIC_APPROVALS=approved(tmp_path / "approved.json", [rubric], "fixture", "gemini"))
    return config


def submit(client, original, *, suffix=".pdf", **overrides):
    metadata = dict(employer_id=EMPLOYER, job_id="p1", application_id="a1",
                    candidate_name="Synthetic applicant", job_title="Synthetic reporting")
    response = client.post("/api/employer/intake", headers=HEADERS,
                           data=metadata | overrides | {"resume": (BytesIO(original), "original" + suffix)})
    assert response.status_code == 202
    return wait_for(lambda: client.get(response.headers["Location"], headers=HEADERS).json)


def saved_evaluation(config, client, *, model):
    row, = JsonApplicationStore(config["DATA_DIR"] / "applications.json").records()
    assert row.application.key == ("jobinja:" + EMPLOYER, "p1", "a1")
    assert row.checkpoint == Checkpoint.EXPORTED
    assert row.extracted_text.strip() == TEXT
    evaluation = row.current_evaluation
    assert evaluation is not None and evaluation.provider == "gemini" and evaluation.model == model
    assert 0 <= evaluation.score <= 100 and evaluation.summary_fa and evaluation.score_reason_fa
    assert evaluation.application_key == row.application.key and evaluation.rubric_fingerprint
    assert evaluation.criteria and evaluation.criteria[0].criterion_id == "test"
    assert sum(c.points for c in evaluation.criteria) == evaluation.score
    # Fresh application instance must see the same saved result and export it.
    listing = client.get("/api/applications", headers=HEADERS).json
    item, = listing["applications"]
    profile = client.get("/api/applications/" + item["id"], headers=HEADERS).json
    assert profile["evaluation"]["score"] == evaluation.score
    assert profile["evaluation"]["summary_fa"] == evaluation.summary_fa
    assert profile["evaluation"]["criteria"]
    report = client.get("/api/export", headers=HEADERS)
    assert report.status_code == 200
    with BytesIO(report.data) as data:
        workbook = load_workbook(data)
        sheet = workbook.active
        assert sheet.max_row == 2 and sheet["E2"].value == evaluation.score and sheet["C2"].hyperlink
        workbook.close()
    original = client.get(profile["resume_url"], headers=HEADERS)
    assert original.status_code == 200 and original.data.startswith((b"%PDF-", b"PK"))
    return row, profile


def test_received_download_retry_and_duplicate(tmp_path, monkeypatch):
    cfg = manifest_settings(tmp_path)
    content = original_pdf()
    calls = fake_gemini(monkeypatch, fail=True)
    failed = submit(create_app(cfg).test_client(), content)
    assert failed["status"] == "partial" and len(calls) == 2
    row, = JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
    assert row.checkpoint == Checkpoint.EXTRACTED and row.evaluation is None and row.issue
    calls = fake_gemini(monkeypatch)
    assert submit(create_app(cfg).test_client(), content)["status"] == "completed"
    assert submit(create_app(cfg).test_client(), content)["status"] == "completed"
    assert len(calls) == 1
    row, profile = saved_evaluation(cfg, create_app(cfg).test_client(), model="fixture")
    archive = cfg["DATA_DIR"] / "resumes" / row.resume_path
    assert archive.read_bytes() == content
    # An interrupted or damaged archive can be restored by exact digest, without a new score.
    archive.unlink()
    assert submit(create_app(cfg).test_client(), content)["status"] == "completed"
    assert archive.read_bytes() == content and len(calls) == 1
    changed = original_pdf()  # new PDF ID, same extracted text, distinct original bytes
    assert changed != content
    assert submit(create_app(cfg).test_client(), changed)["status"] == "partial"
    conflict, = JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
    assert conflict.resume_conflict and conflict.evaluation == row.evaluation
    assert conflict.current_evaluation is None and archive.read_bytes() == content
    assert submit(create_app(cfg).test_client(), content)["status"] == "completed"
    assert len(calls) == 1


def test_received_download_scope_privacy_and_validation(tmp_path, monkeypatch):
    cfg = manifest_settings(tmp_path) | {"BROWSER_AI_AUTHORIZED": False}
    calls = fake_gemini(monkeypatch)
    app = create_app(cfg)
    client = app.test_client()
    assert client.post("/api/employer/intake").status_code == 401
    assert client.post("/api/employer/intake", headers=HEADERS, data={
        "employer_id": "other", "job_id": "p1", "application_id": "a1",
        "candidate_name": "Synthetic", "job_title": "Synthetic",
        "resume": (BytesIO(original_pdf()), "original.pdf")}).status_code == 403
    assert submit(client, b"not a PDF")["status"] == "partial"
    assert submit(client, original_pdf())["reason_code"] == "evaluation_blocked"
    row, = JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
    assert row.checkpoint == Checkpoint.EXTRACTED and row.current_evaluation is None and not calls


@pytest.mark.parametrize("live", [False, True], ids=["local-transport", "live-gemini"])
def test_browser_to_app_acceptance(tmp_path, monkeypatch, caplog, live):
    """Real Chromium download -> actual Flask /scan worker -> Gemini -> persisted HR views."""
    caplog.set_level(logging.INFO, logger="jobinja.gemini")
    if live:
        if os.getenv("JOBINJA_TEST_LIVE_PIPELINE") != "1":
            pytest.skip("Explicit live Gemini acceptance only")
        assert os.getenv("GEMINI_API_KEY") and os.getenv("JOBINJA_GEMINI_MODEL"), "Missing live test configuration"
        model = os.environ["JOBINJA_GEMINI_MODEL"]
    else:
        model = "fixture"
        calls = fake_gemini(monkeypatch)
    browser_path = os.environ.get("JOBINJA_TEST_CHROMIUM")
    if not browser_path or not Path(browser_path).is_file():
        pytest.skip("Set JOBINJA_TEST_CHROMIUM to the approved Chromium executable")
    monkeypatch.setenv("JOBINJA_CHROMIUM", browser_path)
    monkeypatch.setenv("JOBINJA_USERNAME", "fixture")
    monkeypatch.setenv("JOBINJA_PASSWORD", "fixture-secret")
    scope = contract()
    scope.employer_id = EMPLOYER
    old = scope.navigation.rubrics["p1"]
    rubric = JobRubric(job_id=old.job_id, version=old.version, description=old.description,
                       criteria=(Criterion(id="test", requirement="Reporting", weight=50),
                                 Criterion(id="daily", requirement="Daily reporting", weight=30),
                                 Criterion(id="cert", requirement="Python certification", weight=20)))
    scope.navigation.rubrics = {"p1": rubric}
    scope.approved_applicants = {"p1": {"a1"}}
    path = tmp_path / "contract.json"
    path.write_text(scope.model_dump_json())
    cfg = settings(tmp_path, model) | dict(EMPLOYER_CONTRACT=path,
        BROWSER_STATE=tmp_path / "browser",
        RUBRIC_APPROVALS=approved(tmp_path / "approval.json", scope.navigation.rubrics.values(), model, "gemini"))
    employer_app, remote = fixture_app()
    with serve(employer_app) as panel_url:
        monkeypatch.setattr("jobinja.daily.EmployerBrowser", partial(EmployerBrowser, panel=panel_url))
        with serve(create_app(cfg)) as application_url:
            def call(path, method="GET"):
                with urlopen(Request(application_url.rstrip("/") + path, headers=HEADERS, method=method), timeout=10) as response:
                    return json.loads(response.read()), response.headers.get("Location")
            for _ in range(2):
                run, location = call("/api/scan", "POST")
                outcome = wait_for(lambda: call(location)[0])
                assert outcome["status"] == "completed", outcome
            assert remote["downloads"], "No original forwarded by the actual browser"
            assert set(remote["downloads"]) == {("p1", "a1")}
            completed = [rec.getMessage() for rec in caplog.records
                         if rec.name == "jobinja.gemini" and rec.getMessage().startswith("gemini_request_completed ")]
            assert len(completed) == 1, "Expected one valid provider completion across both scans"
            if live:
                print(completed[0])  # sanitized model, duration and token usage only
            else:
                assert len(calls) == 1
            row, profile = saved_evaluation(cfg, create_app(cfg).test_client(), model=model)
            assert len(profile["evaluation"]["criteria"]) == 3
            if not live:
                assert profile["strengths"][0]["criterion_id"] == "test"
                assert profile["weaknesses"][0]["criterion_id"] == "daily"
                assert profile["evaluation"]["missing_criterion_ids"] == ["cert"]
                with BytesIO(create_app(cfg).test_client().get("/api/export", headers=HEADERS).data) as data:
                    workbook = load_workbook(data)
                    assert "weekly reporting" in workbook.active["O2"].value
                    assert "weekly reporting" in workbook.active["P2"].value
                    workbook.close()
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=browser_path)
                page = browser.new_page()
                page.goto(application_url)
                page.locator("#token").fill("synthetic-handoff-token")
                page.locator("#token").press("Enter")
                page.locator('[data-page="applicants"]').click()
                expect(page.locator("#applicant-rows tr")).to_have_count(1)
                page.locator("#applicant-rows button").first.click()
                expect(page.locator("#detail-body")).to_contain_text(profile["evaluation"]["summary_fa"])
                expect(page.locator("#detail-body")).to_contain_text(model)
                browser.close()
            print("ACCEPTED", "actual Gemini" if live else "fixture transport",
                  "provider=gemini", "model=" + model, "score=" + str(row.evaluation.score),
                  "original downloaded, stored, scored, restarted, rendered, exported")


def test_docx_received_download(tmp_path, monkeypatch):
    from docx import Document
    cv = Document()
    cv.add_paragraph(TEXT)
    payload = BytesIO()
    cv.save(payload)
    cfg = manifest_settings(tmp_path)
    calls = fake_gemini(monkeypatch)
    assert submit(create_app(cfg).test_client(), payload.getvalue(), suffix=".docx")["status"] == "completed"
    row, _ = saved_evaluation(cfg, create_app(cfg).test_client(), model="fixture")
    assert row.resume_path.endswith(".docx") and len(calls) == 1


def test_private_original_intake(tmp_path, monkeypatch):
    """Opt-in actual document check, with no external transfer and no applicant data in output."""
    source = os.environ.get("JOBINJA_TEST_PRIVATE_CV")
    if not source:
        pytest.skip("Private original was not supplied to this test run")
    original = Path(source)
    cfg = manifest_settings(tmp_path) | {"BROWSER_AI_AUTHORIZED": False}
    calls = fake_gemini(monkeypatch)
    def require(condition, reason):
        if not condition:
            pytest.fail(reason, pytrace=False)
    try:
        content = original.read_bytes()
        outcome = submit(create_app(cfg).test_client(), content, suffix=original.suffix.lower())
        row, = JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
        require(outcome.get("reason_code") == "evaluation_blocked", "Original intake did not complete locally")
        require(row.checkpoint == Checkpoint.EXTRACTED and bool(row.extracted_text.strip()), "Original extraction failed")
        require(row.evaluation is None and not calls, "External processing was not blocked")
        require((cfg["DATA_DIR"] / "resumes" / row.resume_path).read_bytes() == content, "Archived original differs")
    except Exception:
        pytest.fail("Private original processing failed; inspect privately without document data in logs", pytrace=False)
    print("LOCAL ORIGINAL ACCEPTED: format, byte match, extraction and private persistence; external AI blocked")
