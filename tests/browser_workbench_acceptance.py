"""Actual RTL Flask workbench, all required viewport sizes, no external requests."""
import argparse
from io import BytesIO
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from flask import abort, request
from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright

from jobinja import openai_provider
from jobinja.api import create_app
from jobinja.demo import create_demo_app
from test_manual_intake import settings, AUTH, SyntheticProvider
from browser_visual_acceptance import VIEWPORTS, inspect, fonts, seed
from run_release_acceptance import serve


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--chromium",required=True)
    parser.add_argument("--screenshots",type=Path,required=True)
    parser.add_argument("--axe",type=Path)
    args=parser.parse_args()
    args.screenshots.mkdir(parents=True,exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    measurements,audits,errors,failures,external=[],[],[],[],[]
    def check(ok,msg):
        if not ok: failures.append(msg)
    with TemporaryDirectory(prefix="jobinja-hr-browser-") as directory,sync_playwright() as pw:
        root=Path(directory)
        with patch.object(openai_provider,"OpenAIEvaluationProvider",SyntheticProvider):
            app=create_app(settings(root/"real"))
            fault={"mode":""}
            pending,release=Event(),Event()
            @app.before_request
            def fixture_fault():
                if request.path=="/api/hr/queue":
                    if fault["mode"]=="delay":
                        pending.set();assert release.wait(8)
                    elif fault["mode"]=="error": abort(503)
            seed(app,settings(root/"real"))
            with pw.chromium.launch(executable_path=args.chromium) as browser:
                for mode,current_app in (("real",app),("demo",create_demo_app(root/"demo"))):
                    with serve(current_app) as url:
                        context=browser.new_context(locale="fa-IR",reduced_motion="reduce",accept_downloads=True)
                        page=context.new_page()
                        page.on("pageerror",lambda e: errors.append(str(e)))
                        page.on("dialog",lambda d:d.accept())
                        def local_only(route):
                            if route.request.url.startswith(url+"/"):route.continue_()
                            else:external.append(route.request.url.split("?")[0]);route.abort()
                        context.route("**/*",local_only)
                        page.goto(url)
                        if mode=="real":
                            page.locator("#token").fill("synthetic-token")
                            page.locator("#token").press("Enter")
                        expect(page.locator("#workspace")).to_be_visible()
                        page.locator('[data-page="workbench"]').click()
                        expect(page.locator("#hr-title")).to_be_focused()
                        expect(page.locator("#hr-queue .hr-queue-item")).to_have_count(2)
                        page.locator("#hr-view").select_option("all")
                        page.locator("#hr-filters button[type=submit]").click()
                        expect(page.locator("#hr-queue .hr-queue-item")).to_have_count(2)
                        def capture(label,width):
                            page.evaluate("window.scrollTo(0,0)")
                            page.evaluate("() => document.fonts.ready.then(() => true)")
                            page.screenshot(path=args.screenshots/f"{mode}-{width}-{label}.png",full_page=True,animations="disabled")
                            result=inspect(page);measurements.append({"mode":mode,"view":label,**result})
                            check(result["documentWidth"]<=width+1,f"{mode} {width} {label}: overflow")
                            for name in ("clipped","small","outside"):
                                check(not result[name],f"{mode} {width} {label}: {name} {result[name]}")
                            if result["dialog"]:
                                rect=result["dialog"]
                                check(rect["x"]>=-1 and rect["x"]+rect["width"]<=width+1,f"{mode} {width} dialog clipped")
                        def audit(label):
                            if not args.axe:return
                            page.evaluate(args.axe.read_text(encoding="utf-8"))
                            result=page.evaluate("""async () => {const a=await axe.run({runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}});
                            return {violations:a.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>({target:n.target,summary:n.failureSummary}))})),incomplete:a.incomplete.map(v=>({id:v.id,nodes:v.nodes.length})),passes:a.passes.length};}""")
                            audits.append({"mode":mode,"view":label,**result});check(not result["violations"],f"{mode} {label} axe {result['violations']}")
                        for width,height in (*VIEWPORTS,(320,812)):
                            page.set_viewport_size({"width":width,"height":height})
                            capture("queue",width)
                            if width in (1440,390,320):audit(f"queue-{width}")
                            page.locator("#hr-queue .hr-open").first.click()
                            expect(page.locator("#hr-note-text")).to_be_visible()
                            capture("review",width)
                            if width in (1440,390,320):audit(f"review-{width}")
                            page.locator("#hr-review-return").click()
                            expect(page.locator("#details")).not_to_be_visible()
                            expect(page.locator("#hr-queue .hr-open")).to_have_count(2)
                        cdp=context.new_cdp_session(page)
                        font=fonts(page,cdp,"#hr-title");measurements.append({"mode":mode,"font":font})
                        check(any(f["familyName"]=="Vazirmatn" and f["glyphCount"]>0 for f in font["rendered"]),f"{mode}: no rendered Persian font")
                        page.set_viewport_size({"width":390,"height":844})
                        page.locator("#hr-advanced summary").click()
                        filter_id = "#hr-stage" if mode=="real" else "#hr-posting"
                        if mode=="real": page.locator(filter_id).select_option("shortlisted")
                        else: page.locator(filter_id).select_option(index=1)
                        page.locator("#hr-filters button[type=submit]").click()
                        expect(page.locator("#hr-queue .hr-queue-item")).to_have_count(1)
                        capture("filtered",390)
                        page.locator("#hr-queue .hr-open").click()
                        expect(page.locator("#hr-review-next")).to_be_disabled()
                        expect(page.locator("#hr-review-prev")).to_be_disabled()
                        page.locator("#hr-review-return").click()
                        expect(page.locator("#hr-queue .hr-open")).to_have_count(1)
                        expect(page.locator(filter_id)).not_to_have_value("")
                        page.locator("#hr-advanced summary").click()
                        page.locator("#hr-clear").click()
                        expect(page.locator("#hr-queue .hr-open")).to_have_count(2)
                        page.locator("#hr-view").select_option("all")
                        page.locator("#hr-filters button[type=submit]").click()
                        expect(page.locator("#hr-queue .hr-open")).to_have_count(2)
                        card=page.locator("#hr-queue .hr-queue-item").first
                        key=card.get_attribute("data-application-id")
                        card.locator("button").click()
                        expect(page.locator("#hr-note-text")).to_be_visible()
                        with page.expect_download() as downloaded:
                            page.get_by_role("button",name="دریافت اصل رزومه").click()
                        assert downloaded.value.path().stat().st_size>100
                        page.get_by_text("پیش‌نمایش متن استخراج‌شده از رزومه",exact=True).click()
                        expect(page.locator(".hr-extracted")).to_be_visible()
                        page.locator(".hr-extracted").scroll_into_view_if_needed();capture("extracted-preview",390)
                        page.get_by_text("پیش‌نمایش متن استخراج‌شده از رزومه",exact=True).click()
                        page.locator("#hr-note-text").fill("<img src=x onerror=alert(1)> یادداشت ساختگی")
                        page.locator("#hr-note-save").click()
                        expect(page.locator(".hr-note p").first).to_contain_text("<img src=x")
                        assert page.locator(".hr-note img").count()==0
                        page.locator(".hr-note").first.scroll_into_view_if_needed();capture("notes",390)
                        expect(page.locator(".hr-timeline")).to_contain_text("ثبت یادداشت")
                        page.locator(".hr-note button",has_text="ویرایش").click()
                        page.locator("#hr-note-text").fill("یادداشت آزمایشی اصلاح‌شده")
                        page.locator("#hr-note-save").click()
                        expect(page.locator(".hr-note p").first).to_contain_text("اصلاح‌شده")
                        page.locator(".hr-note button",has_text="حذف").click()
                        expect(page.locator(".hr-note")).to_have_count(0)
                        expect(page.locator(".hr-timeline")).to_contain_text("حذف یادداشت")
                        page.locator("#details select[name=review_stage]").select_option("reviewing")
                        page.get_by_role("button",name="ذخیره مرحله استخدام").click()
                        expect(page.locator(".hr-timeline")).to_contain_text("تغییر مرحله")
                        page.locator(".hr-timeline").scroll_into_view_if_needed();capture("activity",390)
                        # Independent concurrent actor changes the revision; the UI
                        # must show conflict without discarding the user's draft.
                        with current_app.test_client() as api:
                            state=api.get("/api/hr/review/"+key,headers=AUTH).json
                            assert api.post(f"/api/hr/review/{key}/notes",headers=AUTH,
                                            json={"revision":state["revision"],"text":"synthetic concurrent"}).status_code==201
                        page.locator("#hr-note-text").fill("متن ذخیره نشده")
                        page.locator("#hr-note-save").click()
                        expect(page.locator("#hr-note-feedback")).to_contain_text("تغییر")
                        page.locator("#hr-note-feedback").scroll_into_view_if_needed()
                        expect(page.locator("#hr-note-text")).to_have_value("متن ذخیره نشده")
                        capture("conflict",390)
                        page.get_by_role("button",name="دریافت آخرین وضعیت").click()
                        expect(page.locator(".hr-note p").first).to_contain_text("synthetic concurrent")
                        # Active queue order can change following stage mutation;
                        # prove navigation in the current authoritative order.
                        if page.locator("#hr-review-next").is_enabled():
                            page.locator("#hr-review-next").click()
                            expect(page.locator("#hr-review-prev")).to_be_enabled()
                            page.locator("#hr-review-prev").click()
                        else:
                            page.locator("#hr-review-prev").click()
                            expect(page.locator("#hr-review-next")).to_be_enabled()
                            page.locator("#hr-review-next").click()
                        expect(page.locator("#hr-note-text")).to_be_visible()
                        page.locator("#hr-review-return").click()
                        expect(page.locator("#hr-queue .hr-open")).to_have_count(2)
                        page.locator("#hr-workload summary").click()
                        expect(page.locator("#hr-activity-metrics")).to_be_visible()
                        with page.expect_download() as report:
                            page.locator("#hr-export").click()
                        book=load_workbook(BytesIO(report.value.path().read_bytes()))
                        assert book["صف بررسی"].max_row==3
                        book.close()
                        capture("workload",390);audit("workload")
                        page.locator("#hr-search").fill("no-synthetic-match")
                        page.locator("#hr-filters button[type=submit]").click()
                        expect(page.locator("#hr-queue")).to_contain_text("متقاضی مطابق")
                        capture("empty",390)
                        page.locator("#hr-clear").click()
                        expect(page.locator("#hr-queue .hr-open")).to_have_count(2)
                        if mode=="real":
                            fault["mode"]="delay"; release.clear(); pending.clear()
                            page.locator("#hr-refresh").click()
                            assert pending.wait(4)
                            expect(page.locator("#hr-queue")).to_have_attribute("aria-busy","true")
                            capture("loading",390)
                            release.set();fault["mode"]=""
                            expect(page.locator("#hr-queue .hr-open")).to_have_count(2)
                            fault["mode"]="error";page.locator("#hr-refresh").click()
                            expect(page.locator("#hr-queue [role=alert]")).to_be_visible()
                            capture("error",390)
                            fault["mode"]="";page.locator("#hr-refresh").click()
                            expect(page.locator("#hr-queue .hr-open")).to_have_count(2)
                            # Unauthorized external HTTP client must be refused.
                            assert page.request.get(url+"/api/hr/queue").status==401
                            page.locator("#logout").click()
                            expect(page.locator("#gate")).to_be_visible()
                            page.screenshot(path=args.screenshots/"real-390-signed-out.png")
                        context.close()
    result={"measurements":measurements,"audits":audits,"page_errors":errors,"failures":failures,"external_requests":external}
    (args.screenshots/"workbench-measurements.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"HR Workbench: {len(list(args.screenshots.glob('*.png')))} captures, {len(audits)} axe states, {len(failures)} findings, {len(errors)} page errors")
    assert not (errors or failures or external),result

if __name__=="__main__":
    main()
