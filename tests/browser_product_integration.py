"""Verify frontend revalidation after an independent HR approval change."""
import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pymupdf
from playwright.sync_api import expect, sync_playwright
from jobinja.api import create_app
from jobinja.storage import Application, JsonApplicationStore
from jobinja import openai_provider
from test_manual_intake import AUTH, HR, SyntheticProvider, settings, documents, TEXT
from browser_visual_acceptance import seed, LONG_NAME
from run_release_acceptance import serve


def demo_restart(browser, root):
    """Use the real demo factory twice, retaining the synthetic archive and HR history."""
    from openpyxl import load_workbook
    from jobinja.demo import create_demo_app

    failures = []
    for restart in (False, True):
        with serve(create_demo_app(root)) as url, browser.new_context(locale="fa-IR") as context:
            def local(route):
                if route.request.url.startswith(url + "/"):
                    route.continue_()
                else:
                    failures.append("external request")
                    route.abort()
            context.route("**/*", local)
            page = context.new_page()
            page.on("pageerror", lambda _: failures.append("page error"))
            page.on("response", lambda r: failures.append(r.status) if r.status >= 400 else None)
            page.goto(url)
            expect(page.locator("#demo-banner")).to_be_visible()
            assert context.request.get(url + "/api/readiness").json() == {"status": "ready"}
            if not restart:
                with page.expect_response(lambda r: r.request.method == "POST" and r.url == url+"/api/scan") as scan:
                    page.locator("#scan").click()
                assert scan.value.status == 202
                run = scan.value.json()["run_id"]
                expect(page.locator("#run-state")).to_have_attribute("data-status", "completed", timeout=30000)
            history = context.request.get(url + "/api/scans").json()["scans"]
            assert any(row["run_id"] == run and row["status"] == "completed" for row in history)
            with page.expect_download() as download:
                page.locator("#export").click()
            with download.value.path().open("rb") as stream:
                book = load_workbook(stream, read_only=True)
                try:
                    rows = list(book.active.values)
                    assert len(rows) == 3 and rows[0][:2] == ("نام متقاضی", "عنوان شغل")
                    assert {r[0] for r in rows[1:]} == {"نمونه یک", "نمونه دو"}
                    assert all(r[1] and r[2] and r[3] and isinstance(r[4], (float, int)) for r in rows[1:])
                finally:
                    book.close()
            page.locator('[data-page="workbench"]').click()
            cards = page.locator("#hr-queue .hr-queue-item")
            expect(cards).to_have_count(2)
            if not restart:
                key = cards.first.get_attribute("data-application-id")
                originals = {p.read_bytes() for p in (root/"resumes").rglob("*") if p.suffix in (".pdf", ".docx")}
                assert len(originals) == 2
            opened = set()
            assert key in {card.get_attribute("data-application-id") for card in cards.all()}
            for card in cards.all():
                identifier = card.get_attribute("data-application-id")
                card.locator(".hr-open").click()
                expect(page.locator("#hr-note-text")).to_be_visible()
                with page.expect_download() as original:
                    page.get_by_role("button", name="دریافت اصل رزومه").click()
                content = original.value.path().read_bytes()
                assert content in originals
                opened.add(content)
                page.get_by_text("پیش‌نمایش متن استخراج‌شده از رزومه", exact=True).click()
                preview = page.locator(".hr-extracted")
                expect(preview).to_contain_text("Python" if content.startswith(b"%PDF") else "SQL")
                assert "Vazirmatn" in preview.evaluate("el=>getComputedStyle(el).fontFamily")
                if identifier == key:
                    if not restart:
                        page.locator("#hr-note-text").fill("پیگیری گزارش‌گیری SQL")
                        page.locator("#hr-note-save").click()
                        expect(page.locator(".hr-note p").first).to_contain_text("گزارش‌گیری")
                        page.locator("#details select[name=review_stage]").select_option("reviewing")
                        page.get_by_role("button", name="ذخیره مرحله استخدام").click()
                    expect(page.locator(".hr-timeline")).to_contain_text("تغییر مرحله")
                    expect(page.locator(".hr-note p").first).to_contain_text("گزارش‌گیری")
                page.keyboard.press("Escape")
                expect(page.locator("#details")).to_be_hidden()
            assert opened == originals and not failures, failures


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium", required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="jobinja-product-ui-") as directory, sync_playwright() as pw:
        config = settings(Path(directory))
        app = create_app(config)
        with patch.object(openai_provider, "OpenAIEvaluationProvider", SyntheticProvider):
            phrase = "کارشناس داده با پنج سال تجربه در گزارش و بهبود کیفیت داده"
            with pymupdf.open() as pdf:
                page = pdf.new_page()
                page.insert_htmlbox(pymupdf.Rect(20, 20, 550, 600),
                                    f'<p dir="rtl">{phrase}</p><p>{TEXT}</p>')
                original = pdf.tobytes()
            seed(app, config, resumes=documents() | {"resume.pdf": original})
        app = create_app(config)  # Reopen the persisted data before browser login.
        with serve(app) as url, pw.chromium.launch(executable_path=args.chromium) as browser:
            context = browser.new_context(locale="fa-IR", viewport={"width": 390, "height": 844})
            external, errors = [], []
            def local_only(route):
                if route.request.url.startswith(url + "/"):
                    route.continue_()
                else:
                    external.append(route.request.url.split("?")[0])
                    route.abort()
            context.route("**/*", local_only)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator("#token").fill("synthetic-token")
            page.locator("#token").press("Enter")
            expect(page.locator("#workspace")).to_be_visible()
            page.locator('[data-page="applicants"]').click()
            expect(page.locator("#applicant-rows tr")).to_have_count(2)
            expect(page.locator(".score-cell").filter(has_text="۱۰۰")).to_have_count(1)
            page.locator('[data-page="system"]').click()
            with app.test_client() as client:
                rubric, = client.get("/api/rubric", headers=AUTH).json["rubrics"]
                bound = {k: rubric[k] for k in ("employer_id", "job_id", "version", "fingerprint", "provider", "model")}
                assert client.post("/api/rubric/decision", headers=HR, json=bound | {"action": "revoke"}).status_code == 200
            page.locator('[data-page="overview"]').click()
            expect(page.locator("#analyzed")).to_have_text("۰")
            page.locator('[data-page="applicants"]').click()
            expect(page.locator("#applicant-rows tr")).to_have_count(2)
            expect(page.locator(".score-cell").filter(has_text="۱۰۰")).to_have_count(0)
            page.locator("#applicant-rows tr button").first.click()
            expect(page.locator("#detail-title")).not_to_have_text("جزئیات درخواست")
            expect(page.locator("#detail-body")).not_to_contain_text("امتیاز ۱۰۰ از ۱۰۰")
            page.keyboard.press("Escape")
            expect(page.locator("#details")).to_be_hidden()
            page.locator('[data-page="workbench"]').click()
            page.locator(".hr-queue-item").filter(has_text=LONG_NAME).locator(".hr-open").click()
            page.get_by_text("پیش‌نمایش متن استخراج‌شده از رزومه", exact=True).click()
            preview = page.locator(".hr-extracted")
            expect(preview).to_contain_text(phrase)
            expect(preview).to_contain_text(TEXT)
            expect(preview).to_have_css("direction", "rtl")
            expect(preview).to_have_css("unicode-bidi", "plaintext")
            with page.expect_download() as downloaded:
                page.get_by_role("button", name="دریافت اصل رزومه").click()
            assert downloaded.value.path().read_bytes() == original
            page.keyboard.press("Escape")
            expect(page.locator("#details")).to_be_hidden()
            page.locator('[data-page="system"]').click()
            # Add 21 distinct synthetic records so the filtered queue spans two pages.
            store = JsonApplicationStore(config["DATA_DIR"] / "applications.json")
            with store.run() as run:
                for index in range(21):
                    run.register(Application(source="manual", employer_id=config["EMPLOYER_ID"],
                        job_id="pagination", application_id=str(index), candidate_name=f"Queue QA {index:02}",
                        job_title="نمونه", job_description=None,
                        applied_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=index)))
            page.locator('[data-page="workbench"]').click()
            cards = page.locator("#hr-queue .hr-queue-item")
            expect(cards).to_have_count(20)
            page.locator("#hr-search").fill("Queue QA")
            page.locator("#hr-advanced summary").click()
            page.locator("#hr-sort").select_option("oldest")
            page.locator("#hr-stage").select_option("new")
            page.locator("#hr-filters button[type=submit]").click()
            expect(cards.first).to_contain_text("Queue QA 00")
            page.locator("#hr-next-page").click()
            expect(cards).to_have_count(1)
            expect(cards.first).to_contain_text("Queue QA 20")
            expect(page.locator("#hr-next-page")).to_be_disabled()
            page.locator("#hr-prev-page").click()
            expect(cards).to_have_count(20)
            page.locator("#hr-sort").select_option("newest")
            page.locator("#hr-filters button[type=submit]").click()
            expect(cards.first).to_contain_text("Queue QA 20")
            # Error after another navigation must not restore stale rows.
            page.locator('[data-page="system"]').click()
            page.route("**/api/dashboard", lambda route: route.fulfill(status=503, content_type="application/json", body='{"error":"synthetic"}'))
            page.locator('[data-page="applicants"]').click()
            expect(page.locator("#applicant-rows tr")).to_have_count(0)
            expect(page.locator("#notice")).to_be_visible()
            assert not external and not errors, (external, errors)
            context.close()
            demo_restart(browser, Path(directory) / "isolated-demo")
    print("Product browser: approval revalidation, failed refresh, demo files, HR, Excel and restart verified.")


if __name__ == "__main__":
    main()
