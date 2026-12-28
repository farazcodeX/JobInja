"""Verify frontend revalidation after an independent HR approval change."""
import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from jobinja.api import create_app
from jobinja.storage import Application, JsonApplicationStore
from jobinja import openai_provider
from test_manual_intake import AUTH, HR, SyntheticProvider, settings
from browser_visual_acceptance import seed
from run_release_acceptance import serve


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium", required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="jobinja-product-ui-") as directory, sync_playwright() as pw:
        config = settings(Path(directory))
        app = create_app(config)
        with patch.object(openai_provider, "OpenAIEvaluationProvider", SyntheticProvider):
            seed(app, config)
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
    print("Product browser: independent revocation, navigation revalidation and failed refresh verified.")


if __name__ == "__main__":
    main()
