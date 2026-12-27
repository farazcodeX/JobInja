"""Loopback-only approval and recovery journeys. No provider or employer traffic."""
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import unquote
from zipfile import ZipFile

from openpyxl import load_workbook
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

from jobinja.api import create_app
from jobinja.backup import create_backup, restore_backup
from jobinja.demo import create_demo_app
from jobinja.storage import JsonApplicationStore


@contextmanager
def serve(browser, app):
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = Thread(target=server.serve_forever)
    thread.start()
    page = browser.new_page(viewport={"width":1280,"height":800})
    page.set_default_timeout(7000)
    try:
        page.goto(f"http://127.0.0.1:{server.server_port}")
        yield page
    finally:
        page.close()
        server.shutdown()
        thread.join()
        server.server_close()


def recover(browser, root):
    d = root/"demo"
    for iteration in range(2):
        with serve(browser,create_demo_app(d)) as page:
            l = page.locator
            expect(l("#applicant-rows tr")).to_have_count(2)
            l("#scan").click()
            expect(l("#run-state")).to_contain_text("موفق")
            l('[data-page="applicants"]').click()
            l("#applicant-rows button").first.click()
            if iteration == 0:
                l(".workflow-editor select").select_option("reviewing")
                l(".workflow-editor textarea").fill("Synthetic interview")
                l(".workflow-editor button.primary").click()
                expect(l("#notice")).to_contain_text("ذخیره شد")
            expect(l(".workflow-editor textarea")).to_have_value("Synthetic interview")
            page.keyboard.press("Escape")
            l('[data-page="reports"]').click()
            with page.expect_download() as downloaded:
                page.get_by_text("اکسل همراه رزومه‌ها",exact=True).click()
            with ZipFile(downloaded.value.path()) as archive:
                sheet=load_workbook(io.BytesIO(archive.read("report.xlsx"))).active
                assert sheet.max_row==3
                for index in (2,3):
                    entry=unquote(sheet[f"C{index}"].hyperlink.target)
                    assert archive.read(entry)==(d/entry).read_bytes()
                    assert sheet[f"E{index}"].value==100
            l('[data-page="scans"]').click()
            expect(l("#scan-history .record-item")).to_have_count(iteration+1)
        records=JsonApplicationStore(d/"demo-applications.json").records()
        assert len(records)==2 and all(r.extracted_text and r.evaluation.provider=="fixture" for r in records)
        if not iteration:
            result=create_backup(d,root/"safe")
            d=root/"restore"
            restore_backup(result["archive_path"],d)
    print("PASS Demo scan, scored PDF/DOCX, HR note, portable Excel, backup, restored restart and rescan")


def approval(browser,root):
    token,secret=secrets.token_hex(),secrets.token_hex()
    manifest=root/"manifest.json"
    manifest.write_text(json.dumps(dict(employer_id="company",postings=[dict(title="Example",applications=[],
        rubric=dict(job_id="1",version="v1",description="Sample",criteria=[dict(id="1",requirement="Task",weight=100)]))])))
    app=create_app(dict(DATA_DIR=root/"hr", API_TOKEN=token, HR_APPROVAL_TOKEN=secret,
        EMPLOYER_CONTRACT=None, EMPLOYER_ID="company", MANIFEST=manifest, OPENAI_MODEL="test",
        GEMINI_MODEL=None, RUBRIC_APPROVALS=root/"approval.json"))
    with serve(browser,app) as page:
        l=page.locator
        l("#token").fill(token)
        l("#token").press("Enter")
        l('[data-page="evaluations"]').click()
        for action in ("تأیید ارزیابی بیرونی","لغو تأیید","نسخه جدید معیارها"):
            l("#rubric-list").get_by_role("button",name=action).click()
            l('#fields [name=token]').fill(secret)
            if action.startswith("تأیید"):
                l('[name=approved_by]').fill("HR")
                l('[name=expires]').fill("2090-02-01T10:00")
            elif action.startswith("نسخه"):
                l('[name=version]').fill("v2")
                l('[name=criterion0]').fill("New task")
            page.once("dialog",lambda dialog:dialog.accept())
            with page.expect_response("**/decision") as res:
                l("#manager button[type=submit]").click()
            assert res.value.status==200
            expect(l("#manage")).to_be_hidden()
            expect(l("#rubric-list .badge")).to_have_text("تأیید معتبر" if action.startswith("تأیید") else "مسدود")
        expect(l("#rubric-list")).to_contain_text("v2")
    print("PASS separate HR authorization, grant, revocation, version change, fresh approval required")


if __name__=="__main__":
    with TemporaryDirectory() as root, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("JOBINJA_TEST_CHROMIUM"))
        try:
            recover(browser,Path(root))
            approval(browser,Path(root))
        finally:
            browser.close()
