"""Rehearse scheduled Gemini evaluation and reviewer access on loopback with synthetic CVs."""

import argparse
from datetime import datetime
from io import BytesIO
import json
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

from flask import request
from playwright.sync_api import expect, sync_playwright
import pymupdf

from jobinja.api import create_app
from jobinja.resume import ExtractionStatus, extract_resume
from jobinja.storage import JsonApplicationStore
from release_n8n import LocalN8n
from run_release_acceptance import (
    FixtureProvider, PDF_TEXT, POSTINGS, TOKEN, make_bundle, request_api, serve, verify_workbook,
)


def reviewer_check(browser, url, originals):
    with browser.new_context(accept_downloads=True) as reviewer:
        page = reviewer.new_page()
        page.goto(url)
        expect(page.locator("#workspace")).to_be_hidden()
        page.get_by_label("توکن دسترسی").fill(TOKEN)
        page.get_by_role("button", name="ورود").click()
        expect(page.locator("#run-state")).to_have_text("موفق")
        expect(page.locator("#applicant-rows tr")).to_have_count(len(originals))
        with page.expect_download() as downloaded:
            page.get_by_role("button", name="دریافت اکسل").click()
        assert downloaded.value.path().read_bytes() == request_api(url, "/api/export")[2]
        for job, (title, _, _, evidence, _) in POSTINGS.items():
            page.get_by_role("button", name=f"جزئیات Synthetic {job}، {title}").click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_contain_text(evidence)
            with page.expect_download() as downloaded:
                dialog.get_by_role("button", name="دریافت رزومه").click()
            assert downloaded.value.path().read_bytes() == originals[job]
            page.keyboard.press("Escape")


def assert_private(url, paths):
    for path in paths:
        try:
            with urlopen(url + path, timeout=5) as response:
                raise AssertionError(f"Unauthenticated request returned HTTP {response.status}")
        except HTTPError as error:
            with error:
                assert error.code == 401


def scheduled_acceptance(root, n8n_binary, chromium):
    manifest = make_bundle(root)
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), PDF_TEXT)
        pdf.save(root / "valid.pdf")
    (root / "valid.pdf").replace(root / "resume.pdf")
    originals = {job: (root / filename).read_bytes() for job, (_, _, filename, _, _) in POSTINGS.items()}
    output = root / "private"
    app = create_app({
        "DATA_DIR": output, "MANIFEST": manifest, "EMPLOYER_CONTRACT": None,
        "HR_SHARE": None, "OPENAI_MODEL": None, "GEMINI_MODEL": "synthetic", "API_TOKEN": TOKEN,
    })
    starts, polls = Queue(), Queue()

    @app.after_request
    def observe_workflow(response):
        if request.path == "/api/scan" and request.method == "POST" and response.status_code == 202:
            starts.put((time.monotonic(), response.get_json()["run_id"]))
        if request.path == "/api/scan/status" and request.args.get("run_id") and response.status_code == 200:
            polls.put((time.monotonic(), response.get_json()))
        return response

    fixture = FixtureProvider("synthetic")
    fixture.calls = []

    def gemini_response(outgoing, timeout):
        assert timeout == 30
        assert outgoing.full_url == "https://generativelanguage.googleapis.com/v1beta/models/synthetic:generateContent"
        payload = json.loads(outgoing.data)
        assert payload["generationConfig"]["responseMimeType"] == "application/json"
        instructions = payload["systemInstruction"]["parts"][0]["text"]
        answer = fixture.assess(instructions, payload["contents"][0]["parts"][0]["text"])
        return BytesIO(json.dumps({"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": answer}]},
        }]}).encode())

    with patch.dict("os.environ", {"GEMINI_API_KEY": "synthetic-fixture-key"}), \
            patch("jobinja.gemini.build_opener") as opener, serve(app) as url:
        opener.return_value.open.side_effect = gemini_response
        assert_private(url, ("/api/dashboard", "/api/applications", "/api/export"))
        n8n = LocalN8n(n8n_binary, root / "n8n", url, TOKEN)
        with n8n.scheduled_run() as target:
            try:
                started_at, run_id = starts.get(timeout=max(1, (target - datetime.now(target.tzinfo)).total_seconds() + 10))
                polled_at, result = polls.get(timeout=n8n.stock_wait + 25)
            except Empty as error:
                raise AssertionError("The scheduled n8n run did not start or poll Flask.") from error
            assert result["run_id"] == run_id and result["status"] == "completed", result
            assert result["applications_with_issues"] == 0
            assert polled_at - started_at >= n8n.stock_wait - 1
            assert starts.empty(), "The synthetic schedule started more than one scan"
            print(f"n8n: scheduled trigger completed the same run after a {polled_at - started_at:.1f}s wait.")

        records = JsonApplicationStore(output / "applications.json").records()
        verify_workbook(url, output, records)
        assert sorted(fixture.calls) == sorted(POSTINGS)
        for record in records:
            job = record.application.job_id
            archive = output / "resumes" / record.resume_path
            assert archive.read_bytes() == originals[job]
            extracted = extract_resume(archive)
            assert extracted.status == ExtractionStatus.EXTRACTED
            evaluation = record.evaluation
            assert evaluation.provider == "gemini" and evaluation.rubric_version == "release-1"
            assert evaluation.application_key == record.application.key
            assert evaluation.criteria[0].evidence in extracted.text
            assert evaluation.criteria[0].points == POSTINGS[job][-1]
            assert evaluation.missing_criterion_ids == ("certificate",)
        applications = json.loads(request_api(url, "/api/applications")[2])["applications"]
        for item in applications:
            detail_url = f"/api/applications/{item['id']}"
            detail = json.loads(request_api(url, detail_url)[2])
            assert_private(url, (detail_url, detail["resume_url"]))
        with sync_playwright() as playwright:
            with playwright.chromium.launch(executable_path=chromium) as browser:
                reviewer_check(browser, url, originals)
        print("Gemini fixture: rubric, weighted scores and verbatim evidence verified against the original CVs.")
        print("Reviewer: private dashboard, Excel workbook, and both original CVs accessible with authorization.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", help="Path to system Chromium, if using it")
    parser.add_argument("--n8n", required=True, help="Path to the isolated n8n 2.50.7 executable")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="jobinja-scheduled-acceptance-") as directory:
        scheduled_acceptance(Path(directory), args.n8n, args.chromium)


if __name__ == "__main__":
    main()
