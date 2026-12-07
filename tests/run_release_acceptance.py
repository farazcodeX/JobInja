"""Run real local HTTP and browser acceptance against a synthetic JobInja bundle."""

import argparse
from contextlib import contextmanager
import hashlib
from io import BytesIO
import json
import logging
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from unittest.mock import patch
from urllib.parse import unquote
from urllib.request import Request, urlopen

from docx import Document
from flask import Flask, jsonify, request
from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright
import pymupdf
from werkzeug.serving import make_server

from jobinja.api import create_app
from jobinja.storage import JsonApplicationStore
from release_n8n import LocalN8n, smtp_sink


TOKEN = "synthetic-release-audit-token"
PDF_TEXT = "Built Python reporting tools and automated checks for synthetic datasets."
DOCX_TEXT = "Maintained SQL data pipelines and resolved production data quality issues."
CORRUPT = b"corrupt synthetic PDF"
SUMMARY = "متقاضی کار مرتبط انجام داده است. گواهی در رزومه ذکر نشده است."
REASON = "شواهد کار مرتبط وجود دارد و گواهی مستند نشده است."
UNAVAILABLE = "فایل رزومه در دسترس نیست"
POSTINGS = {
    "reporting": ("Python reporting", "Build Python reports.", "resume.pdf", PDF_TEXT, 70),
    "data": ("SQL data", "Maintain SQL pipelines.", "resume.docx", DOCX_TEXT, 35),
}


class FixtureProvider:
    name = "fixture"
    model = "release-audit"
    calls = []

    def __init__(self, model):
        assert model == "synthetic"

    def assess(self, instructions, input_json):
        payload = json.loads(input_json)
        rubric = payload["job_rubric"]
        _, description, _, quote, score = POSTINGS[rubric["job_id"]]
        assert rubric["description"] == description and rubric["version"] == "release-1"
        assert quote in payload["resume_text"]
        self.calls.append(rubric["job_id"])
        return json.dumps({
            "summary_fa": SUMMARY, "score_reason_fa": REASON,
            "criteria": [
                {"criterion_id": "work", "status": "met" if score == 70 else "partial",
                 "evidence": quote},
                {"criterion_id": "certificate", "status": "insufficient_evidence", "evidence": ""},
            ],
        })


@contextmanager
def serve(app):
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def make_bundle(root):
    (root / "resume.pdf").write_bytes(CORRUPT)
    document = Document()
    document.add_paragraph(DOCX_TEXT)
    document.save(root / "resume.docx")
    manifest = root / "bundle.json"
    manifest.write_text(json.dumps({"postings": [
        {"title": title, "rubric": {
            "job_id": job, "version": "release-1", "description": description,
            "criteria": [
                {"id": "work", "weight": 70, "requirement": description},
                {"id": "certificate", "weight": 30, "requirement": "Provide a certificate."},
            ],
        }, "applications": [{
            "application_id": "shared-id", "candidate_name": f"Synthetic {job}",
            "resume_path": name, "applied_at": "2026-01-15T10:00:00+03:30",
        }] * (2 if job == "data" else 1)}
        for job, (title, description, name, _, _) in POSTINGS.items()
    ]}), encoding="utf-8")
    return manifest


def request_api(url, path, method="GET"):
    req = Request(url + path, method=method, headers={"Authorization": f"Bearer {TOKEN}"})
    with urlopen(req, timeout=5) as response:
        return response.status, response.headers, response.read()


def scan(url):
    code, headers, body = request_api(url, "/api/scan", "POST")
    assert code == 202
    run_id = json.loads(body)["run_id"]
    assert run_id in headers["Location"]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        status = json.loads(request_api(url, headers["Location"])[2])
        assert status["run_id"] == run_id
        if status["status"] != "running":
            return status["status"]
        time.sleep(0.05)
    raise AssertionError("Scan did not complete")


def verify_workbook(url, root, records, *, missing=()):
    status, _, content = request_api(url, "/api/export")
    assert status == 200
    book = load_workbook(BytesIO(content))
    try:
        sheet = book.active
        assert sheet.sheet_view.rightToLeft and sheet.freeze_panes == "A2"
        assert sheet.auto_filter.ref == "A1:K3" and len(sheet.conditional_formatting) == 1
        rows = list(sheet.values)
        assert len(rows) == 3 and rows[0][2] == "فایل رزومه"
        for index, record in enumerate(records, start=2):
            app = record.application
            title, _, _, evidence, score = POSTINGS[app.job_id]
            assert record.evaluation.score == score
            assert record.evaluation.criteria[0].evidence == evidence
            row = rows[index - 1]
            assert row[:2] == (app.candidate_name, title)
            assert row[3:] == (SUMMARY, score, REASON, "Provide a certificate.",
                               "2026-01-15T10:00:00+03:30", "صادرشده", "ارزیابی کامل", None)
            cell = sheet[f"C{index}"]
            target = root / "resumes" / record.resume_path
            if app.job_id in missing:
                assert cell.value == UNAVAILABLE and cell.hyperlink is None
            else:
                assert cell.value == "باز کردن رزومه"
                assert root / unquote(cell.hyperlink.target) == target
                assert target.is_file()
    finally:
        book.close()


def browser_check(browser, url, width, height):
    page = browser.new_page(viewport={"width": width, "height": height},
                            is_mobile=width == 375, accept_downloads=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda response: errors.append(f"{response.status} {response.url}")
            if response.status >= 400 and response.status != 401 else None)
    page.on("console", lambda message: errors.append(message.text)
            if message.type == "error" and "401" not in message.text else None)
    page.goto(url)
    token = page.get_by_label("توکن دسترسی")
    token.fill("invalid")
    page.get_by_role("button", name="ورود").click()
    expect(page.get_by_role("alert")).to_contain_text("معتبر نیست")
    token.fill(TOKEN)
    page.get_by_role("button", name="ورود").click()
    rows = page.locator("#applicant-rows tr")
    expect(rows).to_have_count(2)
    expect(page.locator("#analyzed")).to_have_text("۲")
    assert page.locator("html").get_attribute("dir") == "rtl"
    assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
    page.get_by_label("مرتب‌سازی").select_option("score_asc")
    expect(rows.first).to_contain_text("Synthetic data")
    page.get_by_label("مرتب‌سازی").select_option("score_desc")
    expect(rows.first).to_contain_text("Synthetic reporting")
    page.get_by_label("جست‌وجوی متقاضی").fill("Synthetic data")
    expect(rows).to_have_count(1)
    page.get_by_label("جست‌وجوی متقاضی").clear()
    page.get_by_label("عنوان شغل", exact=True).select_option("SQL data")
    expect(rows).to_have_count(1)
    page.get_by_label("وضعیت", exact=True).select_option("failed")
    expect(rows).to_have_count(0)
    page.get_by_label("وضعیت", exact=True).select_option("exported")
    expect(rows).to_have_count(1)
    page.get_by_role("button", name="جزئیات Synthetic data، SQL data").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text(SUMMARY)
    expect(dialog).to_contain_text(DOCX_TEXT)
    with page.expect_download() as downloaded:
        dialog.get_by_role("button", name="دریافت رزومه").click()
    assert downloaded.value.path().read_bytes().startswith(b"PK")
    page.keyboard.press("Escape")
    expect(dialog).not_to_be_visible()
    with page.expect_download() as downloaded:
        page.get_by_role("button", name="دریافت اکسل").click()
    assert downloaded.value.suggested_filename == "report.xlsx"
    page.get_by_role("button", name="پاک کردن فیلترها").click()
    expect(rows).to_have_count(2)
    expect(page.get_by_role("button", name="پاک کردن فیلترها")).to_be_hidden()
    page.get_by_role("button", name="بررسی درخواست‌های جدید").click()
    expect(page.locator("#notice")).to_contain_text("پایان یافت")
    expect(page.locator("#run-state")).to_have_text("موفق")
    expect(page.locator("#run-meta")).to_contain_text("۰ مورد نیازمند پیگیری")
    page.get_by_role("button", name="به‌روزرسانی").click()
    expect(page.get_by_role("button", name="به‌روزرسانی")).to_be_enabled()
    expect(page.locator("#run-state")).to_have_text("موفق")
    expect(rows).to_have_count(2)
    page.get_by_role("button", name="خروج").click()
    expect(rows).to_have_count(0)
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0
    assert not errors, errors
    page.close()
    print(f"Chromium {width} x {height}: authentication, filters, sorting, details, downloads, scan, and logout passed.")


def n8n_outcomes(n8n):
    stub = Flask(__name__)
    run_id = "a" * 32
    polls = []
    end_state = "completed"
    transient = False
    start_timeout = False

    @stub.before_request
    def authorize():
        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            return jsonify(error="Unauthorized"), 401

    @stub.post("/api/scan")
    def start_active():
        if start_timeout:
            time.sleep(.35)
        return jsonify(run_id=run_id, status="running"), 409

    @stub.get("/api/scan/status")
    def active_status():
        assert request.args.get("run_id") == run_id
        polls.append(run_id)
        if transient and len(polls) == 1:
            time.sleep(.35)
            return jsonify(error="Synthetic first read timed out."), 503
        state = "running" if len(polls) == 1 else end_state
        return jsonify(run_id=run_id, status=state, applications_with_issues=0)

    with serve(stub) as url, smtp_sink() as (port, messages):
        n8n.set_url(url)
        n8n.configure_smtp(port)
        n8n.nodes["Wait Before Poll"]["parameters"]["amount"] = 0
        n8n.install()
        n8n.execute("completed")
        assert polls == [run_id] * 2
        message, = messages
        assert message["Subject"] == "JobInja scan: completed"
        assert f"Run ID: {run_id}" in message.get_body().get_content()
        polls.clear()
        end_state = "running"
        n8n.execute("poll_timeout")
        assert polls == [run_id] * 60
        assert messages[1]["Subject"] == "JobInja scan: poll_timeout"

        for end_state in ("partial", "verification_required", "failed"):
            polls.clear()
            n8n.execute(end_state)
            assert polls == [run_id] * 2
            assert messages[-1]["Subject"] == f"JobInja scan: {end_state}"
            if end_state == "verification_required":
                assert "authorized browser" in messages[-1].get_body().get_content()

        trans_read = n8n.nodes["Read Scan Status"]
        trans_read["parameters"]["options"]["timeout"] = 150
        trans_read["retryOnFail"] = False  # Exercise the workflow loop after a real read timeout.
        n8n.nodes["Start Scan"]["parameters"]["options"]["timeout"] = 150
        n8n.install()
        polls.clear()
        transient = True
        end_state = "completed"
        n8n.execute("completed")
        assert polls == [run_id] * 2
        polls.clear()
        start_timeout = True
        n8n.execute("start_unconfirmed")
        assert not polls
    print("n8n loopback: 409 tracking, all four outcomes, 60-poll cap, SMTP, read-timeout recovery and unconfirmed start passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", help="Path to system Chromium, if using it")
    parser.add_argument("--n8n", help="Path to the optional n8n 2.50.7 executable")
    args = parser.parse_args()
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with TemporaryDirectory(prefix="jobinja-release-acceptance-") as directory:
        root = Path(directory)
        manifest = make_bundle(root)
        cli_output = root / "cli"
        subprocess.run(
            [sys.executable, "-m", "jobinja.jobinja_export", str(manifest),
             "--output-dir", str(cli_output)], check=True, capture_output=True,
        )
        cli_records = JsonApplicationStore(cli_output / "applications.json").records()
        assert {record.status for record in cli_records} == {"failed", "extracted"}

        output = root / "out"
        store = JsonApplicationStore(output / "applications.json")
        assert store.records() == ()
        app = create_app({
            "DATA_DIR": output, "MANIFEST": manifest, "OPENAI_MODEL": "synthetic", "API_TOKEN": TOKEN,
        })
        docx_before = (root / "resume.docx").read_bytes()
        manifest_text = manifest.read_text(encoding="utf-8")

        with patch("jobinja.api.OpenAIEvaluationProvider", FixtureProvider), serve(app) as url:
            assert scan(url) == "partial"
            first, second = store.records()
            assert first.application.job_id == "reporting" and first.status == "failed"
            assert first.evaluation is None and second.evaluation.score == 35
            old = output / "resumes" / first.resume_path
            assert old.read_bytes() == CORRUPT

            with pymupdf.open() as pdf:
                pdf.new_page().insert_text((72, 72), PDF_TEXT)
                correct = pdf.tobytes()
            (root / "resume.pdf").write_bytes(correct)
            assert scan(url) == "completed"
            records = store.records()
            assert len(records) == 2 and old.read_bytes() == CORRUPT
            assert records[0].application.key == first.application.key
            assert FixtureProvider.calls == ["data", "reporting"]
            verify_workbook(url, output, records)

            checkpoint = hashlib.sha256(store.path.read_bytes()).hexdigest()
            active = output / "resumes" / records[0].resume_path
            assert active.read_bytes() == correct
            active.unlink()
            assert scan(url) == "partial"
            verify_workbook(url, output, records, missing=("reporting",))
            active.write_bytes(correct)
            assert scan(url) == "completed"
            verify_workbook(url, output, records)

            pending = create_app({
                "DATA_DIR": root / "pending", "MANIFEST": manifest, "OPENAI_MODEL": None,
                "GEMINI_MODEL": None, "API_TOKEN": TOKEN,
            })
            with sync_playwright() as playwright:
                with playwright.chromium.launch(executable_path=args.chromium) as browser:
                    for width, height in ((1440, 900), (768, 1024), (375, 812)):
                        browser_check(browser, url, width, height)
                    page = browser.new_page()
                    page.goto(url)
                    page.get_by_label("توکن دسترسی").fill(TOKEN)
                    page.get_by_role("button", name="ورود").click()
                    expect(page.locator("#applicant-rows tr")).to_have_count(2)
                    manifest.write_text("invalid synthetic manifest", encoding="utf-8")
                    try:
                        page.get_by_role("button", name="بررسی درخواست‌های جدید").click()
                        expect(page.locator("#notice")).to_contain_text("بررسی ناموفق بود")
                        expect(page.locator("#applicant-rows tr")).to_have_count(2)
                    finally:
                        manifest.write_text(manifest_text, encoding="utf-8")
                        page.close()
                    print("Chromium: a failed scan displayed the failure and retained the two saved rows.")
                    with serve(pending) as pending_url:
                        assert scan(pending_url) == "partial"
                        for width, height in ((1440, 900), (768, 1024), (375, 812)):
                            page = browser.new_page(viewport={"width": width, "height": height})
                            page.goto(pending_url)
                            page.get_by_label("توکن دسترسی").fill(TOKEN)
                            page.get_by_role("button", name="ورود").click()
                            rows = page.locator("#applicant-rows tr")
                            expect(rows).to_have_count(2)
                            expect(page.locator("#run-state")).to_have_text("ناتمام")
                            expect(rows.first).to_contain_text("نیازمند تنظیمات")
                            expect(rows.first.locator(".score-cell")).to_have_text("—")
                            rows.first.get_by_role("button").click()
                            expect(page.get_by_role("dialog")).to_contain_text("HR-approved evaluation provider")
                            assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
                            page.close()
                        print("Chromium: partial outcome, blocked evaluation and blank score passed at all three widths.")

            if args.n8n:
                n8n = LocalN8n(args.n8n, root / "n8n", url, TOKEN)
                n8n.verify_schedule()
                n8n.install()
                prior = json.loads(request_api(url, "/api/scan/status")[2])["run_id"]
                n8n.execute("completed")
                latest = json.loads(request_api(url, "/api/scan/status")[2])
                assert latest["run_id"] != prior and latest["status"] == "completed"
                verify_workbook(url, output, records)
                manifest.write_text("invalid synthetic manifest", encoding="utf-8")
                n8n.execute("failed")
                manifest.write_text(manifest_text, encoding="utf-8")
                n8n_outcomes(n8n)

            assert hashlib.sha256(store.path.read_bytes()).hexdigest() == checkpoint
            assert FixtureProvider.calls == ["data", "reporting"]
            assert (root / "resume.docx").read_bytes() == docx_before
            assert (root / "resume.pdf").read_bytes() == correct
            assert old.read_bytes() == CORRUPT
        print("Release E2E: two job-scoped records, corrected CV preserved, score and evidence verified, archive links restored.")


if __name__ == "__main__":
    main()
