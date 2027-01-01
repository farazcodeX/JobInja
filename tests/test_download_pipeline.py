"""Acceptance tests for actual browser and API handoffs, using only synthetic data."""
from functools import partial
from io import BytesIO
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import stat
import subprocess
import time
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import unquote

from openpyxl import load_workbook
from playwright.sync_api import sync_playwright, expect
import pymupdf
import pytest

from browser_employer_fixture import approved, contract, fixture_app, serve
from jobinja.api import create_app
from jobinja.browser_agent import EmployerBrowser
from jobinja.backup import create_backup, restore_backup, verify_backup
from jobinja.evaluation import Criterion, JobRubric, load_rubric_approvals, rubric_approval_reason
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


def manifest_settings(tmp_path, model="fixture", *, rubric=None, registry=None):
    config = settings(tmp_path, model)
    rubric = rubric or contract().navigation.rubrics["p1"]
    manifest = tmp_path / "scope.json"
    manifest.write_text(json.dumps({"employer_id": EMPLOYER, "postings": [
        {"title": "Synthetic reporting", "rubric": rubric.model_dump(mode="json"),
         "applications": []}]}))
    config.update(MANIFEST=manifest,
                  RUBRIC_APPROVALS=registry or approved(tmp_path / "approved.json", [rubric], model, "gemini"))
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
        assert (config["DATA_DIR"] / unquote(sheet["C2"].hyperlink.target)).resolve() == (
            config["DATA_DIR"] / "resumes" / row.resume_path).resolve()
        assert sheet["D2"].value == evaluation.summary_fa
        assert sheet["F2"].value == evaluation.score_reason_fa
        labels = {criterion.criterion_id: criterion.requirement for criterion in evaluation.criteria}
        expected_missing = "، ".join(labels[key] or key for key in evaluation.missing_criterion_ids) or None
        assert sheet["G2"].value == expected_missing
        for column, items in (("O", evaluation.strengths), ("P", evaluation.weaknesses)):
            expected = "\n".join(f"{item.requirement or item.criterion_id}: {item.evidence}" for item in items) or None
            assert sheet[f"{column}2"].value == expected
        workbook.close()
    approval = profile["rubric_approval"]
    assert approval["approval_status"] == "approved"
    assert approval["fingerprint"] == evaluation.rubric_fingerprint
    assert (approval["provider"], approval["model"], approval["employer_id"]) == ("gemini", model, EMPLOYER)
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
    archive.write_bytes(b"synthetic archive corruption")
    assert create_app(cfg).test_client().get(profile["resume_url"], headers=HEADERS).status_code == 404
    assert submit(create_app(cfg).test_client(), changed)["status"] == "partial"
    damaged, = JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
    assert damaged.resume_conflict and damaged.evaluation == row.evaluation
    assert archive.read_bytes() == b"synthetic archive corruption"
    assert submit(create_app(cfg).test_client(), content)["status"] == "completed"
    assert archive.read_bytes() == content and len(calls) == 1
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


def synthetic_live_rubric():
    old = contract().navigation.rubrics["p1"]
    return JobRubric(job_id=old.job_id, version=old.version, description=old.description,
                     criteria=(Criterion(id="test", requirement="Reporting", weight=50),
                               Criterion(id="daily", requirement="Daily reporting", weight=30),
                               Criterion(id="cert", requirement="Python certification", weight=20)))


def live_gemini_configuration(tmp_path, rubric):
    if os.getenv("JOBINJA_TEST_LIVE_PIPELINE") != "1":
        pytest.skip("Explicit live Gemini acceptance only")
    assert os.getenv("GEMINI_API_KEY") and os.getenv("JOBINJA_GEMINI_MODEL"), "Missing live test configuration"
    model = os.environ["JOBINJA_GEMINI_MODEL"]
    registry = os.getenv("JOBINJA_TEST_LIVE_APPROVALS")
    if registry:
        registry = Path(registry)
    else:
        assert os.getenv("JOBINJA_TEST_SYNTHETIC_APPROVAL") == "1", "Authorize the isolated synthetic test rubric"
        registry = approved(tmp_path / "synthetic-only-approval.json", (rubric,), model, "gemini",
                            approved_by="Operator-authorized synthetic test only")
    reason = rubric_approval_reason((rubric,), employer_id=EMPLOYER, provider="gemini",
                                    model=model, approvals=load_rubric_approvals(registry))
    assert reason is None, "Live synthetic test rubric approval is absent or invalid"
    return model, registry


def test_live_synthetic_approval_requires_explicit_opt_in(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBINJA_TEST_LIVE_PIPELINE", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test")
    monkeypatch.setenv("JOBINJA_GEMINI_MODEL", "fixture")
    monkeypatch.delenv("JOBINJA_TEST_LIVE_APPROVALS", raising=False)
    monkeypatch.delenv("JOBINJA_TEST_SYNTHETIC_APPROVAL", raising=False)
    with pytest.raises(AssertionError, match="Authorize the isolated synthetic test rubric"):
        live_gemini_configuration(tmp_path, synthetic_live_rubric())
    assert not list(tmp_path.iterdir())
    monkeypatch.setenv("JOBINJA_TEST_SYNTHETIC_APPROVAL", "1")
    model, path = live_gemini_configuration(tmp_path, synthetic_live_rubric())
    assert model == "fixture" and path.parent == tmp_path
    registry = json.loads(path.read_text())
    approval, = registry["approvals"]
    assert approval["employer_id"] == EMPLOYER
    assert approval["approved_by"] == "Operator-authorized synthetic test only"


@pytest.mark.skipif(os.name != "posix", reason="POSIX executable failure reproduction")
def test_configured_worker_launch_failure_is_persisted(tmp_path, monkeypatch):
    executable = tmp_path / "broken-chromium"
    executable.write_text("#!/bin/sh\nexit 126\n")
    executable.chmod(0o700)
    monkeypatch.setenv("JOBINJA_CHROMIUM", str(executable))
    monkeypatch.delenv("JOBINJA_BROWSER_CHANNEL", raising=False)
    scope = contract()
    scope.employer_id = EMPLOYER
    scope.navigation.rubrics = {"p1": scope.navigation.rubrics["p1"]}
    scope.approved_applicants = {"p1": {"a1"}}
    contract_path = tmp_path / "scope.json"
    contract_path.write_text(scope.model_dump_json())
    cfg = settings(tmp_path) | dict(EMPLOYER_CONTRACT=contract_path,
                                    BROWSER_STATE=tmp_path / "browser", BROWSER_AI_AUTHORIZED=False)
    client = create_app(cfg).test_client()
    response = client.post("/api/scan", headers=HEADERS)
    assert response.status_code == 202
    status = wait_for(lambda: client.get(response.headers["Location"], headers=HEADERS).json)
    assert status["status"] == "failed" and status["reason_code"] == "browser_runtime_unavailable"
    assert "Chromium could not start" in status["error"]
    assert str(executable) not in status["error"]
    assert not JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
    assert create_app(cfg).test_client().get(response.headers["Location"], headers=HEADERS).json == status


@pytest.mark.parametrize("live", [False, True], ids=["local-transport-intake", "live-gemini-intake"])
def test_intake_to_app_acceptance(tmp_path, monkeypatch, caplog, live):
    """Use the real download handoff API with a fresh synthetic PDF and private data store."""
    caplog.set_level(logging.INFO, logger="jobinja.gemini")
    rubric = synthetic_live_rubric()
    if live:
        model, registry = live_gemini_configuration(tmp_path, rubric)
    else:
        model = "fixture"
        registry = approved(tmp_path / "approval.json", (rubric,), model, "gemini")
        calls = fake_gemini(monkeypatch)
    cfg = manifest_settings(tmp_path, model, rubric=rubric, registry=registry)
    original = original_pdf()
    client = create_app(cfg).test_client()
    for _ in range(2):
        outcome = submit(client, original)
        if live:
            print(f"intake status={outcome['status']} reason={outcome.get('reason_code')} run_id={outcome.get('run_id')}")
            if outcome["status"] != "completed":
                for record in caplog.records:
                    if record.name == "jobinja.gemini" and record.getMessage().startswith("gemini_request_"):
                        print(record.getMessage())
        assert outcome["status"] == "completed", outcome
    completed = [rec.getMessage() for rec in caplog.records
                 if rec.name == "jobinja.gemini" and rec.getMessage().startswith("gemini_request_completed ")]
    assert len(completed) == 1, "Expected one real provider completion across both intakes"
    if live:
        print(completed[0])
        assert "http_status=200" in completed[0]
    else:
        assert len(calls) == 1
    row, profile = saved_evaluation(cfg, create_app(cfg).test_client(), model=model)
    assert row.evaluation.rubric_fingerprint == rubric.fingerprint
    assert set(item.criterion_id for item in row.evaluation.criteria) == {"test", "daily", "cert"}
    assert "cert" in row.evaluation.missing_criterion_ids
    assert len(profile["evaluation"]["criteria"]) == 3
    assert (cfg["DATA_DIR"] / "resumes" / row.resume_path).read_bytes() == original
    if live:
        print(f"persistent evaluation provider={row.evaluation.provider} model={model} "
              f"criteria={len(row.evaluation.criteria)} score={row.evaluation.score} "
              f"missing={len(row.evaluation.missing_criterion_ids)} profile=verified xlsx=verified")


@pytest.mark.parametrize("live", [False, True], ids=["local-transport", "live-gemini"])
def test_browser_to_app_acceptance(tmp_path, monkeypatch, caplog, live):
    """Real Chromium download -> actual Flask /scan worker -> Gemini -> persisted HR views."""
    caplog.set_level(logging.INFO, logger="jobinja.gemini")
    rubric = synthetic_live_rubric()
    if live:
        model, registry = live_gemini_configuration(tmp_path, rubric)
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
    if not live:
        registry = approved(tmp_path / "approval.json", (rubric,), model, "gemini")
    scope.navigation.rubrics = {"p1": rubric}
    scope.approved_applicants = {"p1": {"a1"}}
    path = tmp_path / "contract.json"
    path.write_text(scope.model_dump_json())
    cfg = settings(tmp_path, model) | dict(EMPLOYER_CONTRACT=path,
        BROWSER_STATE=tmp_path / "browser",
        RUBRIC_APPROVALS=registry)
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
                assert "http_status=200" in completed[0]
            else:
                assert len(calls) == 1
            row, profile = saved_evaluation(cfg, create_app(cfg).test_client(), model=model)
            assert len(profile["evaluation"]["criteria"]) == 3
            assert row.evaluation.rubric_fingerprint == rubric.fingerprint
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


def _verify_private_intake(directory, original, monkeypatch):
    cfg = manifest_settings(directory) | {"BROWSER_AI_AUTHORIZED": False}
    attempts = []

    def forbidden(*args, **kwargs):
        attempts.append(True)
        raise AssertionError("Private intake must not initialize external Gemini transport")

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-tripwire")
    monkeypatch.setattr("jobinja.gemini.build_opener", forbidden)
    client = create_app(cfg).test_client()
    content = original.read_bytes()
    for _ in range(2):
        outcome = submit(client, content, suffix=original.suffix.lower())
        assert outcome["status"] == "partial"
        assert outcome.get("reason_code") == "evaluation_blocked"
    row, = JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
    assert row.application.key == ("jobinja:" + EMPLOYER, "p1", "a1")
    if row.checkpoint == Checkpoint.DOWNLOADED:
        assert row.issue and row.issue.status == "needs_review"
        assert row.extracted_text is None
    else:
        assert row.checkpoint == Checkpoint.EXTRACTED and row.extracted_text.strip()
    assert row.evaluation is None and not attempts
    archive = cfg["DATA_DIR"] / "resumes"
    assert (archive / row.resume_path).read_bytes() == content
    assert len(list(archive.iterdir())) == 1
    item, = client.get("/api/applications", headers=HEADERS).json["applications"]
    profile = client.get("/api/applications/" + item["id"], headers=HEADERS).json
    original_response = client.get(profile["resume_url"], headers=HEADERS)
    assert original_response.status_code == 200 and original_response.data == content
    assert profile["evaluation"] is None
    return row.checkpoint


@pytest.mark.parametrize("image_only", [False, True], ids=["text", "image-only"])
def test_private_intake_acceptance_harness(tmp_path, monkeypatch, image_only):
    original = tmp_path / "synthetic.pdf"
    if image_only:
        with pymupdf.open(stream=original_pdf(), filetype="pdf") as source, pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_image(page.rect, pixmap=source[0].get_pixmap())
            original.write_bytes(pdf.tobytes())
    else:
        original.write_bytes(original_pdf())
    checkpoint = _verify_private_intake(tmp_path, original, monkeypatch)
    assert checkpoint == (Checkpoint.DOWNLOADED if image_only else Checkpoint.EXTRACTED)


def test_private_original_intake(monkeypatch):
    """Opt-in actual document check, with no external transfer and no applicant data in output."""
    source = os.environ.get("JOBINJA_TEST_PRIVATE_CV")
    if not source:
        pytest.skip("Private original was not supplied to this test run")
    try:
        # Unlike pytest's retained temp directories, this private scratch tree is removed on exit.
        with TemporaryDirectory(prefix="jobinja-private-acceptance-") as private:
            checkpoint = _verify_private_intake(Path(private), Path(source), monkeypatch)
    except Exception:
        pytest.fail("Private original processing failed; inspect privately without document data in logs", pytrace=False)
    print("LOCAL ORIGINAL ACCEPTED: byte match, private retrieval, duplicate prevention,"
          f" checkpoint={checkpoint.value}; external AI blocked")


def _encrypted_backup_roundtrip(archive, tmp_path):
    """Encrypt a verified synthetic snapshot and authenticate it before restore."""
    if not shutil.which("openssl"):
        pytest.skip("OpenSSL CMS is unavailable")
    destination = os.getenv("JOBINJA_TEST_BACKUP_DESTINATION")
    key_directory = os.getenv("JOBINJA_TEST_BACKUP_KEY_DIR")
    assert bool(destination) == bool(key_directory)
    if destination:
        destination = Path(destination)
        key_directory = Path(key_directory)
        assert destination.resolve() != key_directory.resolve()
        for directory in (destination, key_directory):
            assert not directory.is_symlink() and stat.S_IMODE(directory.stat().st_mode) == 0o700
    else:
        destination = key_directory = tmp_path
    certificate = key_directory / "backup-recipient-v1.crt"
    private_key = key_directory / "backup-recipient-v1.key"
    if key_directory == tmp_path:
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-noenc",
                        "-sha256", "-days", "1", "-subj", "/CN=JobInja synthetic backup",
                        "-keyout", str(private_key), "-out", str(certificate)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        private_key.chmod(0o600)
    assert certificate.is_file() and not certificate.is_symlink()
    assert private_key.is_file() and not private_key.is_symlink()
    assert stat.S_IMODE(private_key.stat().st_mode) == 0o600
    with TemporaryDirectory(prefix=".synthetic-encryption-check-", dir=destination) as directory:
        ciphertext = Path(directory) / "backup.cms"
        ciphertext.touch(mode=0o600, exist_ok=False)
        subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-aes-256-gcm",
                        "-in", str(archive), "-outform", "DER", "-out", str(ciphertext),
                        str(certificate)], check=True, capture_output=True)
        assert stat.S_IMODE(ciphertext.stat().st_mode) == 0o600
        ciphertext_digest = hashlib.sha256(ciphertext.read_bytes()).hexdigest()
        decrypted = tmp_path / "decrypted" / "backup.zip"
        decrypted.parent.mkdir(mode=0o700)
        decrypted.touch(mode=0o600, exist_ok=False)
        decrypt = ["openssl", "cms", "-decrypt", "-binary", "-inform", "DER",
                   "-recip", str(certificate), "-inkey", str(private_key)]
        subprocess.run(decrypt + ["-in", str(ciphertext), "-out", str(decrypted)],
                       check=True, capture_output=True)
        assert hashlib.sha256(ciphertext.read_bytes()).hexdigest() == ciphertext_digest
        assert decrypted.read_bytes() == archive.read_bytes()
        # A changed authentication tag must never be accepted as a restored archive.
        damaged = tmp_path / "damaged.cms"
        payload = bytearray(ciphertext.read_bytes())
        payload[-1] ^= 1
        damaged.write_bytes(payload)
        rejected = subprocess.run(decrypt + ["-in", str(damaged),
                                  "-out", str(tmp_path / "rejected.zip")], capture_output=True)
        assert rejected.returncode != 0
    shutil.copyfile(archive.with_name("backup.zip.sha256"),
                    decrypted.with_name("backup.zip.sha256"))
    return decrypted


@pytest.mark.parametrize("encrypted", [False, True], ids=["plain", "encrypted"])
def test_isolated_backup_restore_reads_original_and_report(tmp_path, monkeypatch, encrypted):
    cfg = manifest_settings(tmp_path)
    calls = fake_gemini(monkeypatch)
    content = original_pdf()
    assert submit(create_app(cfg).test_client(), content)["status"] == "completed"
    original_row, _ = saved_evaluation(cfg, create_app(cfg).test_client(), model="fixture")
    backup = create_backup(cfg["DATA_DIR"], tmp_path / "backups")
    archive = Path(backup["archive_path"])
    assert verify_backup(archive)["verified"]
    if encrypted:
        archive = _encrypted_backup_roundtrip(archive, tmp_path)
        assert verify_backup(archive)["verified"]
    restored_dir = tmp_path / "isolated"
    assert restore_backup(archive, restored_dir)["restore_status"] == "verified"
    restored_cfg = cfg | {"DATA_DIR": restored_dir}
    restored_row, profile = saved_evaluation(restored_cfg, create_app(restored_cfg).test_client(), model="fixture")
    assert restored_row == original_row
    assert (restored_dir / "applications.json").read_bytes() == (cfg["DATA_DIR"] / "applications.json").read_bytes()
    assert (restored_dir / "resumes" / restored_row.resume_path).read_bytes() == content
    assert create_app(restored_cfg).test_client().get(profile["resume_url"], headers=HEADERS).data == content
    assert len(calls) == 1


@pytest.mark.parametrize("legacy", [False, True], ids=["current", "legacy-duplicate"])
def test_encrypted_restore_preserves_two_document_types_and_health(tmp_path, monkeypatch, legacy):
    from docx import Document

    cfg = manifest_settings(tmp_path)
    calls = fake_gemini(monkeypatch)
    pdf = original_pdf()
    document = Document()
    document.add_paragraph(TEXT)
    buffer = BytesIO()
    document.save(buffer)
    docx = buffer.getvalue()

    client = create_app(cfg).test_client()
    assert submit(client, pdf, application_id="pdf")["status"] == "completed"
    assert submit(client, docx, suffix=".docx", application_id="docx")["status"] == "completed"
    before = JsonApplicationStore(cfg["DATA_DIR"] / "applications.json").records()
    # The two files deliberately contain the same extracted text and use the
    # same approved rubric. The existing evaluation cache may serve the second.
    assert len(before) == 2 and len(calls) == 1
    assert {row.application.application_id for row in before} == {"pdf", "docx"}
    assert all(row.checkpoint == Checkpoint.EXPORTED for row in before)
    if legacy:
        path = cfg["DATA_DIR"] / "applications.json"
        snapshot = json.loads(path.read_bytes())
        snapshot["version"] = 1
        first = snapshot["records"][0]
        # Distinct historical source keys for the same canonical application.
        alternate = json.loads(json.dumps(first))
        first["application"]["source"] = "jobinja"
        alternate["application"]["source"] = "jobinja-employer"
        snapshot["records"].append(alternate)
        path.write_text(json.dumps(snapshot))
        before = JsonApplicationStore(path).records()
        assert len(before) == 2

    from jobinja.backup import create_encrypted_backup, restore_encrypted_backup, _snapshot_inventory
    from jobinja.private_directory import private_directory
    keys = private_directory(tmp_path / "synthetic-keys")
    scratch = private_directory(tmp_path / "private-scratch")
    certificate, key = keys / "public.crt", keys / "private.key"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-noenc", "-sha256", "-days", "1",
                    "-subj", "/CN=JobInja synthetic recovery", "-keyout", str(key), "-out", str(certificate)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    key.chmod(0o600)
    source = cfg["DATA_DIR"]
    source_files = {p.relative_to(source): p.read_bytes() for p in _snapshot_inventory(source)}
    backup = create_encrypted_backup(source, tmp_path / "encrypted-backup", certificate, scratch)
    restored = tmp_path / "isolated"
    verified = restore_encrypted_backup(backup["encrypted_archive_path"], restored, certificate, key, scratch,
                                        expected_sha256=backup["ciphertext_sha256"])
    assert verified["restore_status"] == "verified" and verified["encryption_authenticated"]
    assert backup["manifest_sha256"] == verified["manifest_sha256"]
    assert backup["archive_sha256"] == verified["archive_sha256"]
    assert backup["file_count"] == verified["file_count"]
    assert backup["uncompressed_size_bytes"] == verified["uncompressed_size_bytes"]
    assert not list(scratch.iterdir())
    after = JsonApplicationStore(restored / "applications.json").records()
    assert after == before
    assert {p.relative_to(restored): p.read_bytes() for p in _snapshot_inventory(restored)} == source_files
    assert {p.relative_to(source): p.read_bytes() for p in _snapshot_inventory(source)} == source_files

    service = create_app(cfg | {"DATA_DIR": restored}).test_client()
    assert service.get("/healthz").status_code == 200
    assert service.get("/api/applications").status_code == 401
    listing = service.get("/api/applications", headers=HEADERS)
    assert listing.status_code == 200
    assert len(listing.json["applications"]) == 2
    originals = {"pdf": pdf, "docx": docx}
    for row in after:
        assert (restored / "resumes" / row.resume_path).read_bytes() == originals[row.application.application_id]
    report = service.get("/api/export", headers=HEADERS)
    assert report.status_code == 200
    workbook = load_workbook(BytesIO(report.data))
    try:
        assert workbook.active.max_row == 3
        assert all(workbook.active[f"C{i}"].hyperlink for i in (2, 3))
    finally:
        workbook.close()
    assert len(calls) == 1  # restoration must not invoke a provider again
