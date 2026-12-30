"""Multi-viewport visual and accessibility acceptance against real local Flask APIs.

Synthetic records, real PDF/DOCX intake and persistence, substituted provider
and scan outcomes only. --observe records pre-fix defects without accepting them.
"""
import argparse
from datetime import UTC, datetime, timedelta
from io import BytesIO
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
from unittest.mock import patch

from flask import abort, request
from playwright.sync_api import expect, sync_playwright

from jobinja import openai_provider
from jobinja.api import create_app
from jobinja.scans import ScanRuns
from jobinja.intake_errors import EmployerAuthenticationRequired
from run_release_acceptance import serve
from test_manual_intake import AUTH, HR, SyntheticProvider, documents, settings

VIEWPORTS = ((1440, 900), (1280, 800), (1024, 768), (768, 1024), (390, 844), (375, 812), (360, 800), (320, 812))
LONG_NAME = "آزمون‌گرِ ساختگی گزارش‌گیری و تحلیل داده (Synthetic Analyst ۱۲۳) test@example.invalid"
LONG_JOB = "کارشناس ارشد گزارش‌گیری، تحلیل داده و پایش کیفیت (Python / SQL) — نسخه آزمایشی ۱۴۰۵"
MODULES = {
    "overview": "#overview-pipeline .pipeline-stage",
    "applicants": "#applicant-rows tr",
    "workbench": "#hr-metrics .hr-metric",
    "jobs": "#job-list .record-item",
    "pipeline": "#pipeline-summary .pipeline-stage",
    "scans": "#scan-history .record-item",
    "evaluations": "#rubric-list .record-item",
    "reports": "#report-list .record-item",
    "system": "#system-grid .system-item",
}


def seed(app, config, *, resumes=None):
    with app.test_client() as client:
        def post(path, payload, headers=AUTH):
            response = client.post(path, headers=headers, json=payload)
            assert response.status_code in (200, 201), (path, response.status_code, response.json)
            return response.json
        job = post("/api/jobs", {"job_title": LONG_JOB, "description": "شرح آزمایشی: Python و SQL، گزارش‌گیری و کیفیت داده."})["posting_key"]
        post("/api/jobs", {"job_title": "موقعیت آزمایشی دوم (QA)", "description": "بدون متقاضی"})
        for name, (filename, data) in zip((LONG_NAME, "Synthetic Applicant B — نمونهٔ دوم"), (resumes or documents()).items()):
            response = client.post(f"/api/jobs/{job}/applicants", headers=AUTH,
                                   data={"name": name, "resume": (BytesIO(data), filename)})
            assert response.status_code == 201, response.json
        post(f"/api/jobs/{job}/rubric", {"version": "v1", "criteria": [
            {"id": "work", "requirement": "Review reporting quality — بررسی کیفیت داده", "weight": 100}
        ]}, HR)
        rubric, = client.get("/api/rubric", headers=AUTH).json["rubrics"]
        decision = {key: rubric[key] for key in ("employer_id", "job_id", "version", "fingerprint", "provider", "model")}
        decision.update(action="approve", authorize_external=True, approved_by="مسئول آزمایشی HR",
                        expires_at=(datetime.now(UTC) + timedelta(days=7)).isoformat())
        post("/api/rubric/decision", decision, HR)
        rows = client.get("/api/applications", headers=AUTH).json["applications"]
        selected = next(row for row in rows if row["candidate_name"] == LONG_NAME)
        post(f"/api/applications/{selected['id']}/retry", {})
        response = client.patch(f"/api/applications/{selected['id']}/workflow", headers=AUTH,
                                json={"stage": "shortlisted", "note": "آزمون‌گرِ ساختگی — (QA) ۱۲۳، test@example.invalid"})
        assert response.status_code == 200
    runs = ScanRuns(config["DATA_DIR"] / "scans.json", source="real")
    def verification():
        raise EmployerAuthenticationRequired()
    for process in (lambda: 0, verification):
        row, started = runs.start(process)
        assert started
        deadline = time.monotonic() + 5
        while runs.get(row["run_id"])["status"] == "running":
            assert time.monotonic() < deadline
            time.sleep(.02)


def symbol_contrast(page, selector):
    """Measure dashboard symbols against their solid card or input backgrounds."""
    return page.locator(selector).evaluate_all("""elements => {
      function luminance(color) {
        const [r,g,b] = color.match(/[0-9.]+/g).map(Number).map(n => n/255)
          .map(c => c <= 0.04045 ? c/12.92 : ((c+0.055)/1.055)**2.4);
        return 0.2126*r + 0.7152*g + 0.0722*b;
      }
      return elements.map(el => {
        let surface = el.parentElement.querySelector('input') || el.parentElement;
        while (getComputedStyle(surface).backgroundColor === 'rgba(0, 0, 0, 0)')
          surface = surface.parentElement;
        const fg = luminance(getComputedStyle(el).color);
        const bg = luminance(getComputedStyle(surface).backgroundColor);
        return (Math.max(fg,bg)+0.05)/(Math.min(fg,bg)+0.05);
      });
    }""")


def inspect(page):
    return page.evaluate("""() => {
      const shown = el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden';
      const label = el => (el.innerText || el.getAttribute('aria-label') || el.id || el.tagName).trim().slice(0, 100);
      const controls = [...document.querySelectorAll('button, input, select, textarea, summary')].filter(shown);
      const clipped = controls.filter(el => el.tagName === 'BUTTON' && el.scrollWidth > el.clientWidth + 2)
        .map(el => ({label: label(el), client: el.clientWidth, scroll: el.scrollWidth}));
      const small = controls.filter(el => !el.disabled && (el.getBoundingClientRect().width < 24 ||
        el.getBoundingClientRect().height < 24)).map(el => label(el));
      const active = document.querySelector('.app-page:not([hidden])');
      const outside = [...active.querySelectorAll('button, .badge, .record-main, .record-meta, .system-item, .pipeline-stage')]
        .filter(shown).filter(el => { const r = el.getBoundingClientRect(); return r.left < -1 || r.right > innerWidth + 1; })
        .filter(el => !el.closest('.table-wrap')).map(el => label(el)).slice(0, 20);
      const dialog = document.querySelector('dialog[open]');
      const rect = dialog?.getBoundingClientRect();
      return {viewport: [innerWidth, innerHeight], documentWidth: document.documentElement.scrollWidth,
        clipped, small, outside, dialog: rect ? {x:rect.x,y:rect.y,width:rect.width,height:rect.height} : null,
        tableOverflow: [...document.querySelectorAll('.table-wrap')].filter(shown)
          .map(el => ({client:el.clientWidth,scroll:el.scrollWidth})),
        activeFocus: document.activeElement?.outerHTML.slice(0, 180)};
    }""")


def fonts(page, cdp, selector):
    cdp.send("DOM.enable")
    cdp.send("CSS.enable")
    root = cdp.send("DOM.getDocument")["root"]["nodeId"]
    node = cdp.send("DOM.querySelector", {"nodeId": root, "selector": selector})["nodeId"]
    used = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": node})["fonts"]
    style = page.locator(selector).evaluate("""el => {
      const s=getComputedStyle(el); return {fontFamily:s.fontFamily,fontSize:s.fontSize,
        lineHeight:s.lineHeight,direction:s.direction,unicodeBidi:s.unicodeBidi,text:el.innerText};
    }""")
    return {"style": style, "rendered": used}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", required=True)
    parser.add_argument("--screenshots", type=Path, required=True)
    parser.add_argument("--observe", action="store_true")
    parser.add_argument("--axe", type=Path, help="Optional local axe-core script for WCAG audit")
    args = parser.parse_args()
    args.screenshots.mkdir(parents=True, exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    findings, failures, errors, audits, network = [], [], [], [], []
    def check(condition, message):
        if not condition:
            failures.append(message)

    with TemporaryDirectory(prefix="jobinja-visual-acceptance-") as tmp, sync_playwright() as pw:
        config = settings(Path(tmp))
        SyntheticProvider.calls = 0
        app = create_app(config)
        fault = {"jobs": False}
        delay, entered = Event(), Event()
        delay.set()

        @app.before_request
        def synthetic_fault():
            if request.path == "/api/jobs" and request.method == "GET":
                if fault["jobs"]:
                    abort(503)
                if not delay.is_set():
                    entered.set()
                    assert delay.wait(10)

        with patch.object(openai_provider, "OpenAIEvaluationProvider", SyntheticProvider):
            seed(app, config)
            assert SyntheticProvider.calls == 1
            with serve(app) as url, pw.chromium.launch(executable_path=args.chromium) as browser:
                context = browser.new_context(locale="fa-IR", reduced_motion="reduce")
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                cdp = context.new_cdp_session(page)
                def local_only(route):
                    if route.request.url.startswith(url + "/"):
                        route.continue_()
                    else:
                        network.append(route.request.url.split("?")[0])
                        route.abort()
                context.route("**/*", local_only)
                def audit(label):
                    if not args.axe:
                        return
                    page.evaluate(args.axe.read_text(encoding="utf-8"))
                    result = page.evaluate("""async () => {
                      const r = await axe.run({runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}});
                      return {violations:r.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.map(n=>({target:n.target,summary:n.failureSummary}))})),
                        incomplete:r.incomplete.map(v=>({id:v.id,nodes:v.nodes.length})),passes:r.passes.length};
                    }""")
                    audits.append({"view":label,**result})
                    check(not result["violations"], f"axe {label}: {[v['id'] for v in result['violations']]}")
                page.goto(url)
                audit("login")
                page.locator("#token").fill("synthetic-token")
                page.locator("#token").press("Enter")
                expect(page.locator("#total")).to_have_text("۲")
                def capture(label, width, full=True):
                    page.evaluate("() => document.fonts.ready.then(() => true)")
                    page.screenshot(path=args.screenshots / f"{width}-{label}.png", full_page=full, animations="disabled")
                    metrics = inspect(page)
                    findings.append({"view": label, "width": width, **metrics})
                    check(metrics["documentWidth"] <= width + 1, f"{width} {label}: page overflow")
                    check(not metrics["clipped"], f"{width} {label}: clipped buttons {metrics['clipped']}")
                    check(not metrics["outside"], f"{width} {label}: outside viewport {metrics['outside']}")
                    check(not metrics["small"], f"{width} {label}: small targets {metrics['small']}")
                    if d := metrics["dialog"]:
                        check(d["x"] >= -1 and d["y"] >= -1 and d["x"] + d["width"] <= width + 1
                              and d["y"] + d["height"] <= metrics["viewport"][1] + 1, f"{width} {label}: dialog outside")
                def go(module):
                    page.locator(f'[data-page="{module}"]').click()
                    expect(page.locator(f"#page-{module}")).to_be_visible()
                    expect(page.locator(MODULES[module]).first).to_be_visible()
                    check(page.locator(f"#page-{module} h1").evaluate("(el) => el === document.activeElement"),
                          f"{module}: navigation did not focus page heading")
                    page.evaluate("window.scrollTo(0,0)")
                for width, height in VIEWPORTS:
                    page.set_viewport_size({"width":width,"height":height})
                    for module in MODULES:
                        go(module)
                        capture(module, width)
                        if width == 1440:
                            audit(module)
                            if module in ("overview", "applicants"):
                                selector = ".quick-links button > b" if module == "overview" else ".input-wrap > span"
                                ratios = symbol_contrast(page, selector)
                                check(ratios and min(ratios) >= 4.5, f"{module}: low symbol contrast {ratios}")
                        if module == "overview":
                            sizes = page.locator("#page-title, .metrics dt, .metrics .metric-caption").evaluate_all(
                                "els => els.map(el => parseFloat(getComputedStyle(el).fontSize))")
                            check(28 <= sizes[0] <= 32 and min(sizes[1:]) >= 12, f"{width}: typography scale {sizes}")
                            check(page.locator(".nav-item .glyph").count() == len(MODULES), "missing navigation icon")
                        if module == "applicants":
                            if width == 1440:
                                headings = symbol_contrast(page, "#page-applicants thead th")
                                check(headings and min(headings) >= 4.5, f"header contrast {headings}")
                                findings.append({"table_header_contrast": min(headings)})
                            check(page.locator("#result-count").is_visible(), f"{width}: result count hidden")
                            check(not inspect(page)["tableOverflow"] or all(x["client"] >= x["scroll"]-1 for x in inspect(page)["tableOverflow"]),
                                  f"{width}: applicant table horizontal overflow")
                            name = page.locator("#applicant-rows .candidate-name").filter(has_text=LONG_NAME)
                            check(name.count() == 1, "long mixed-script applicant not found")
                            if width == 1440:
                                for label, selector in (("candidate", "#applicant-rows tr:nth-child(2) .candidate-name"),
                                                        ("heading", "#page-applicants h1")):
                                    result = fonts(page, cdp, selector)
                                    findings.append({"font": label, **result})
                                    check(result["rendered"] and all(f["isCustomFont"] and "Vazirmatn" in f["familyName"]
                                          for f in result["rendered"]), f"{label}: intended font not rendering all glyphs")
                            button = page.locator("#applicant-rows tr").filter(has_text=LONG_NAME).get_by_role("button")
                            button.click()
                            expect(page.locator("#detail-title")).to_have_text(LONG_NAME)
                            expect(page.locator(".workflow-editor textarea")).to_be_visible()
                            capture("applicant-detail", width, False)
                            if width == 1440:
                                audit("applicant-detail")
                            page.keyboard.press("Tab")
                            check(page.locator("#details").evaluate("(el) => el.contains(document.activeElement)"),
                                  f"{width}: dialog keyboard focus escaped")
                            page.keyboard.press("Escape")
                            expect(page.locator("#details")).to_be_hidden()
                            check(button.evaluate("(el) => el === document.activeElement"), f"{width}: detail focus not restored")
                        elif module == "jobs":
                            page.locator("#job-list .record-item").filter(has_text=LONG_JOB).get_by_role("button", name="ثبت متقاضی").click()
                            expect(page.locator("#manage")).to_be_visible()
                            capture("intake-dialog", width, False)
                            if width == 390:
                                audit("intake-dialog-mobile")
                            page.keyboard.press("Escape")
                            expect(page.locator("#manage")).to_be_hidden()
                        elif module == "scans":
                            page.locator("#scan-history .record-item").first.get_by_role("button").click()
                            expect(page.locator("#details")).to_be_visible()
                            expect(page.locator("#detail-body")).to_contain_text("وضعیت")
                            capture("scan-detail", width, False)
                            page.keyboard.press("Escape")
                        elif module == "evaluations":
                            page.locator("#rubric-list").get_by_role("button", name="لغو تأیید").click()
                            expect(page.locator("#manage")).to_be_visible()
                            capture("approval-dialog", width, False)
                            page.keyboard.press("Escape")
                # Actual Flask empty response, delayed request, and controlled 503.
                page.set_viewport_size({"width":390,"height":844})
                go("applicants")
                page.locator("#filter-name").fill("no-match-visual-test")
                expect(page.locator("#list-message")).to_be_visible()
                capture("empty-applicants", 390)
                page.locator("#clear-filters").click()
                expect(page.locator("#applicant-rows tr")).to_have_count(2)
                delay.clear()
                try:
                    page.locator('[data-page="jobs"]').click()
                    assert entered.wait(5)
                    expect(page.locator("#job-list")).to_contain_text("در حال بارگذاری")
                    capture("loading-jobs", 390)
                finally:
                    delay.set()
                expect(page.locator("#job-list .record-item").first).to_be_visible()
                fault["jobs"] = True
                page.locator("#refresh-jobs").click()
                expect(page.locator("#job-list")).to_contain_text("دریافت اطلاعات ناموفق بود")
                expect(page.locator("#job-list")).to_have_attribute("aria-busy","false")
                capture("error-jobs", 390)
                fault["jobs"] = False
                page.locator("#refresh-jobs").click()
                expect(page.locator("#job-list .record-item").first).to_be_visible()
                # Render representative Persian/Arabic variants, digits, ZWNJ, punctuation,
                # mixed Latin and diacritics in the real app's inherited styling.
                go("overview")
                page.evaluate("""() => {
                  const panel = document.createElement('section'); panel.id='font-probe';
                  panel.className='panel-card'; panel.lang='fa'; panel.dir='rtl';
                  for (const [id,text] of Object.entries({
                    persian:'پژوهش‌گرِ فارسی: کیک، گچ، چای، ژاله، می‌روم',
                    arabic:'العَرَبِيَّة: ك ي ة أ إ ؤ ئ',
                    numerals:'۰۱۲۳۴۵۶۷۸۹ / ٠١٢٣٤٥٦٧٨٩ / 0123456789',
                    mixed:'آزمون‌گر (Python ۱۲۳) test@example.invalid؛ (کیفیت؟)',
                    marks:'مُحَمَّدٌ، قُرآن، تَحْلِیلْ، نمونهٔ فارسی'
                  })) {
                    let p=document.createElement('p'); p.id='probe-'+id; p.textContent=text; panel.append(p);
                  }
                  document.querySelector('#page-overview').prepend(panel);
                }""")
                page.evaluate("() => document.fonts.ready.then(() => true)")
                for label in ("persian","arabic","numerals","mixed","marks"):
                    result = fonts(page, cdp, "#probe-"+label)
                    findings.append({"font":label,**result})
                    check(result["rendered"] and all(f["isCustomFont"] and "Vazirmatn" in f["familyName"]
                          for f in result["rendered"]), f"{label}: unexpected glyph fallback")
                capture("persian-font-probe",390)
                page.evaluate("document.querySelector('#font-probe').remove()")
                page.set_viewport_size({"width":320,"height":812})
                go("applicants")
                capture("reflow-320",320)
                audit("applicants-320")
                # Keyboard-first access, zoom-equivalent reflow, no external traffic.
                page.reload()
                page.keyboard.press("Tab")
                check(page.locator(".skip-link").evaluate("(el) => el === document.activeElement"), "skip link is not first")
                page.keyboard.press("Enter")
                check(page.locator("#main-content").evaluate("(el) => el === document.activeElement"), "skip link focus")
                context.close()
    check(not network, "External network requests detected")
    report = {"measurements": findings, "failures": failures, "page_errors": errors, "audits":audits,
              "external_requests":network}
    (args.screenshots / "measurements.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Captured {len(list(args.screenshots.glob('*.png')))} screenshots; {len(failures)} measured findings; {len(errors)} page errors")
    for failure in failures:
        print(f"FINDING: {failure}")
    if not args.observe:
        assert not failures and not errors, report["failures"] + errors


if __name__ == "__main__":
    main()
