"""Actual Flask/Chromium Operations Center, no live external services."""
import argparse
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from flask import abort, request
from playwright.sync_api import expect, sync_playwright

from jobinja.api import create_app
from jobinja.demo import create_demo_app
from run_release_acceptance import serve
from test_manual_intake import settings
from browser_visual_acceptance import VIEWPORTS, inspect, fonts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", required=True)
    parser.add_argument("--screenshots", type=Path, required=True)
    parser.add_argument("--axe", type=Path)
    args = parser.parse_args()
    args.screenshots.mkdir(parents=True, exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    measurements, errors, failures, network, audits = [], [], [], [], []

    def check(condition, message):
        if not condition:
            failures.append(message)

    with TemporaryDirectory(prefix="jobinja-ops-browser-") as directory, sync_playwright() as pw:
        root = Path(directory)
        with patch.dict("os.environ", {"JOBINJA_CHROMIUM": args.chromium, "JOBINJA_BROWSER_CHANNEL": "",
                                        "OPENAI_API_KEY": "synthetic-no-call", "JOBINJA_N8N_URL": "https://example.invalid"}):
            cfg = settings(root / "real")
            app = create_app(cfg)
            fault = {"error": False, "delay": False}
            pending, release = Event(), Event()

            @app.before_request
            def controlled_fault():
                if request.path == "/api/operations":
                    if fault["error"]:
                        abort(503)
                    if fault["delay"]:
                        pending.set()
                        assert release.wait(8)

            with pw.chromium.launch(executable_path=args.chromium) as browser:
                for mode, current_app in (("real", app), ("demo", create_demo_app(root / "demo"))):
                    with serve(current_app) as url:
                        context = browser.new_context(locale="fa-IR", reduced_motion="reduce")
                        page = context.new_page()
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        def local_only(route):
                            if route.request.url.startswith(url + "/"):
                                route.continue_()
                            else:
                                network.append(route.request.url.split("?")[0])
                                route.abort()
                        context.route("**/*", local_only)
                        page.goto(url)
                        if mode == "real":
                            page.locator("#token").fill("synthetic-token")
                            page.locator("#token").press("Enter")
                        expect(page.locator("#workspace")).to_be_visible()
                        page.locator('[data-page="system"]').click()
                        expect(page.locator("#system-grid .system-item")).to_have_count(19)
                        expect(page.locator("#system-grid")).to_have_attribute("aria-busy","false")
                        expect(page.locator("#system-title")).to_be_focused()
                        expect(page.locator("#ops-summary .ops-metric").first.locator("strong")).to_contain_text("از")

                        def capture(label, width):
                            page.evaluate("window.scrollTo(0,0)")
                            page.evaluate("() => document.fonts.ready.then(() => true)")
                            page.screenshot(path=args.screenshots / f"{mode}-{width}-{label}.png", full_page=True, animations="disabled")
                            metrics = inspect(page)
                            measurements.append({"mode":mode, "view":label, "width":width, **metrics})
                            check(metrics["documentWidth"] <= width+1, f"{mode} {width} {label}: overflow")
                            for name in ("clipped","small","outside"):
                                check(not metrics[name], f"{mode} {width} {label}: {name} {metrics[name]}")

                        def audit(label):
                            if not args.axe:
                                return
                            page.evaluate(args.axe.read_text(encoding="utf-8"))
                            result = page.evaluate("""async () => {
                              const r=await axe.run({runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}});
                              return {violations:r.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.map(n=>({target:n.target,summary:n.failureSummary}))})),
                                incomplete:r.incomplete.map(v=>({id:v.id,nodes:v.nodes.length})),passes:r.passes.length};
                            }""")
                            audits.append({"mode":mode,"view":label,**result})
                            check(not result["violations"], f"{mode} {label}: axe violations {[v['id'] for v in result['violations']]}")

                        for width,height in (*VIEWPORTS,(320,812)):
                            page.set_viewport_size({"width":width,"height":height})
                            capture("operations",width)
                            if width in (1440,390,320):
                                audit(f"operations-{width}")
                            if width in (768,375):
                                page.locator("#setup-guide summary").click()
                                expect(page.locator("#setup-guide")).to_have_attribute("open","")
                                page.locator('[data-check="browser"] summary').click()
                                capture("expanded-recovery",width)
                                audit(f"expanded-{width}")
                                page.locator('[data-check="browser"] summary').click()
                                page.locator("#setup-guide summary").click()
                            count = page.locator("#system-grid .system-item[data-required='true']").count()
                            page.locator("#ops-filter").select_option("core")
                            expect(page.locator("#system-grid .system-item:visible")).to_have_count(count)
                            if width == 390:
                                capture("core-filter",width)
                            page.locator("#ops-filter").select_option("attention")
                            assert page.locator('#system-grid .system-item[data-state="READY"]:visible').count() == 0
                            page.locator("#ops-filter").select_option("all")
                        cdp = context.new_cdp_session(page)
                        font = fonts(page, cdp, "#system-title")
                        measurements.append({"mode":mode,"font":"heading",**font})
                        check(font["rendered"] and all(f["isCustomFont"] and "Vazirmatn" in f["familyName"]
                              for f in font["rendered"]), f"{mode}: unexpected font fallback")
                        page.set_viewport_size({"width":390,"height":844})
                        with page.expect_download() as downloaded:
                            page.locator("#support-report").click()
                        assert downloaded.value.suggested_filename == "jobinja-support.json"
                        support = json.loads(downloaded.value.path().read_text(encoding="utf-8"))
                        assert support["mode"] == mode and support["network_checked"] is False
                        assert "synthetic-no-call" not in json.dumps(support)
                        assert len(support["checks"]) == 19
                        if mode == "real":
                            # Explicit launch test uses only an isolated offline page.
                            page.once("dialog", lambda dialog: dialog.accept())
                            page.locator("#probe-browser").click()
                            expect(page.locator("#ops-probe-result")).to_have_attribute("data-result","passed",timeout=25000)
                            capture("browser-probe-success",390)
                            # Actual server response delay and fault; no fabricated screenshots.
                            fault["delay"] = True
                            page.locator("#refresh-health").click()
                            assert pending.wait(4)
                            expect(page.locator("#system-grid")).to_have_attribute("aria-busy","true")
                            capture("loading",390)
                            release.set()
                            fault["delay"] = False
                            expect(page.locator("#system-grid .system-item")).to_have_count(19)
                            fault["error"] = True
                            page.locator("#refresh-health").click()
                            expect(page.locator("#system-grid [role=alert]")).to_be_visible()
                            expect(page.locator("#system-grid")).to_have_attribute("aria-busy","false")
                            capture("error",390)
                            fault["error"] = False
                            page.locator("#refresh-health").click()
                            expect(page.locator("#system-grid .system-item")).to_have_count(19)
                            # Corrupt only synthetic state and verify authenticated recovery
                            # remains accessible even when the ordinary dashboard fails.
                            (cfg["DATA_DIR"] / "applications.json").write_bytes(b"corrupt")
                            page.reload()
                            page.locator("#token").fill("synthetic-token")
                            page.locator("#token").press("Enter")
                            expect(page.locator("#page-system")).to_be_visible()
                            expect(page.locator('[data-check="snapshots"]')).to_have_attribute("data-state","BLOCKED")
                            capture("corrupt-store-recovery",390)
                        else:
                            page.once("dialog", lambda dialog: dialog.accept())
                            page.locator("#probe-demo").click()
                            expect(page.locator("#ops-probe-result")).to_have_attribute("data-result","passed",timeout=25000)
                            expect(page.locator("#ops-probe-result")).to_contain_text("جداسازی داده")
                            capture("synthetic-smoke-success",390)
                        context.close()
    check(not network, "external browser requests detected")
    report = {"measurements":measurements, "page_errors":errors,"failures":failures,
              "external_requests":network,"audits":audits}
    (args.screenshots / "operations-measurements.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Operations Center: {len(list(args.screenshots.glob('*.png')))} captures, {len(audits)} axe states, {len(failures)} findings, {len(errors)} page errors")
    for failure in failures:
        print("FINDING:",failure)
    assert not failures and not errors, failures + errors


if __name__ == "__main__":
    main()
