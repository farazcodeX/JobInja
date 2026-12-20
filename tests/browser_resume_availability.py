"""Run the optional Chromium check with PYTHONPATH=. and Playwright installed."""

import argparse
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import Browser, expect, sync_playwright
from werkzeug.serving import make_server

from jobinja.demo import create_demo_app, run_demo


CANDIDATE = "جزئیات نمونه یک، کارشناس گزارش‌گیری"
UNAVAILABLE = "فایل رزومه در دسترس نیست."
TOKEN = "synthetic-browser-check"


def check_viewport(browser: Browser, url: str, archive: Path, width: int, height: int) -> None:
    page = browser.new_page(
        viewport={"width": width, "height": height}, is_mobile=width == 375, accept_downloads=True,
    )
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text)
            if message.type == "error" and "404" not in message.text else None)
    dialog = page.get_by_role("dialog")
    candidate = page.get_by_role("button", name=CANDIDATE)
    download = dialog.get_by_role("button", name="دریافت رزومه")
    held = archive.with_suffix(".held")

    def sign_in():
        expect(page.locator("#demo-banner")).to_be_visible()
        page.locator('[data-page="applicants"]').click()
        expect(page.locator("#applicant-rows tr")).to_have_count(2)
        assert page.locator("html").get_attribute("dir") == "rtl"
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")

    def check_unavailable():
        expect(dialog.get_by_text(UNAVAILABLE)).to_be_visible()
        expect(download).to_have_count(0)

    try:
        archive.rename(held)
        page.goto(url)
        sign_in()
        candidate.click()
        check_unavailable()

        held.rename(archive)
        page.reload()
        sign_in()
        candidate.click()
        expect(dialog).to_contain_text("متقاضی ابزارهای گزارش‌گیری")
        expect(download).to_be_visible()

        archive.rename(held)
        with page.expect_response(lambda response: "/api/resumes/" in response.url) as reply:
            download.click()
        assert reply.value.status == 404
        check_unavailable()

        held.rename(archive)
        page.keyboard.press("Escape")
        expect(dialog).not_to_be_visible()
        candidate.click()
        with page.expect_download() as downloaded:
            download.click()
        assert downloaded.value.path().read_bytes() == archive.read_bytes()
        page.keyboard.press("Escape")
        expect(dialog).not_to_be_visible()

        page.locator('[data-page="overview"]').click()
        page.locator("#scan").click()
        expect(page.locator("#notice")).to_contain_text("پایان یافت")
        expect(page.locator("#applicant-rows tr")).to_have_count(2)
        assert not errors, errors
    finally:
        if held.exists():
            held.rename(archive)
        page.close()
    print(f"{width} x {height}: availability, 404, restoration, download, rescan, and layout passed.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", help="Path to system Chromium, if using it")
    args = parser.parse_args()
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with TemporaryDirectory(prefix="jobinja-browser-") as directory:
        root = Path(directory)
        run_demo(root)
        archive, = (root / "resumes").glob("*.pdf")
        with patch.dict(os.environ, {"JOBINJA_API_TOKEN": TOKEN}):
            app = create_demo_app(root)
        server = make_server("127.0.0.1", 0, app, threaded=True)
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/"
            with sync_playwright() as playwright:
                with playwright.chromium.launch(executable_path=args.chromium) as browser:
                    for width, height in ((1440, 900), (768, 1024), (375, 812)):
                        check_viewport(browser, url, archive, width, height)
        finally:
            server.shutdown()
            worker.join()
            server.server_close()


if __name__ == "__main__":
    main()
