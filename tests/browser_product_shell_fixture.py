"""Browser fixture for the multi-module JobInja workspace; synthetic API only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium", default="/usr/bin/chromium")
    args = parser.parse_args()
    html = (ROOT / "jobinja/templates/dashboard.html").read_text(encoding="utf-8")
    html = html.replace("{{ url_for('static', filename='dashboard.css') }}", "/dashboard.css")
    html = html.replace("{{ url_for('static', filename='dashboard.js') }}", "/dashboard.js")
    html = html.replace("{{ 'true' if demo_mode else 'false' }}", "true")
    html = re.sub(r"{% if demo_mode %}(.*?){% endif %}", r"\\1", html, flags=re.S)
    html = re.sub(r"{% if not demo_mode %}.*?{% endif %}", "", html, flags=re.S)
    html = re.sub(r"<link[^>]+dashboard\.css[^>]*>", "", html)
    html = re.sub(r"<script[^>]+dashboard\.js[^>]*></script>", "", html)
    css = (ROOT / "jobinja/static/dashboard.css").read_text(encoding="utf-8")
    js = (ROOT / "jobinja/static/dashboard.js").read_text(encoding="utf-8")

    rows = [
        {"id":"synthetic-1","candidate_name":"متقاضی نمونه اول","job_id":"data",
         "job_title":"کارشناس داده","score":86,"status":"evaluated",
         "evaluation_status":"completed","review_stage":"new","applied_at":"2026-12-01T10:00:00+00:00",
         "resume_available":True},
        {"id":"synthetic-2","candidate_name":"متقاضی نمونه دوم","job_id":"reporting",
         "job_title":"کارشناس گزارش‌گیری","score":None,"status":"downloaded",
         "evaluation_status":"blocked","review_stage":"new","applied_at":"2026-12-02T10:00:00+00:00",
         "resume_available":False},
    ]
    fixture_json = json.dumps(rows, ensure_ascii=False)
    mock = r"""
    (() => {
      const rows = __ROWS__;
      const workflowNotes = {};
      window.__jobinjaRequests = [];
      window.fetch = async (input, options = {}) => {
        const url = new URL(String(input), "http://jobinja-fixture.local/");
        const method = String(options.method || "GET").toUpperCase();
        window.__jobinjaRequests.push({path:url.pathname,method});
        let data = null, status = 200, headers = {"Content-Type":"application/json"};
        if (url.pathname === "/api/dashboard") data = {
          total_applications:2, analyzed_applications:1, new_applications:1,
          pending_applications:1, average_score:86, statuses:{evaluated:1,downloaded:1},
          review_stages:{new:2,reviewing:0,shortlisted:0,rejected:0,hired:0,on_hold:0,needs_hr_review:0}
        };
        else if (url.pathname === "/api/applications") {
          // Simulate asynchronous revalidation; authorized rows are deliberately cleared while loading.
          await new Promise(resolve => setTimeout(resolve, 150));
          const q=(url.searchParams.get("q")||"").toLocaleLowerCase();
          const job=(url.searchParams.get("job_title")||"").toLocaleLowerCase();
          const statusFilter=url.searchParams.get("status")||"";
          const reviewStage=url.searchParams.get("review_stage")||"";
          const selected=rows.filter(x=>x.candidate_name.toLocaleLowerCase().includes(q)
            && x.job_title.toLocaleLowerCase().includes(job)
            && (!statusFilter || x.status===statusFilter)
            && (!reviewStage || x.review_stage===reviewStage));
          const limit=Number(url.searchParams.get("limit")||50);
          const offset=Number(url.searchParams.get("offset")||0);
          data={applications:selected.slice(offset,offset+limit),total:selected.length,
            limit,offset,has_more:offset+limit<selected.length,
            job_titles:[...new Set(rows.map(x=>x.job_title))]};
        } else if (url.pathname === "/api/applications/synthetic-1") data = {
          ...rows[0], employer_id:"synthetic-employer",source_application_id:"synthetic-application",
          workflow_note:workflowNotes["synthetic-1"] || "",
          resume_metadata:{file_type:"PDF",size_bytes:1024,archived_at:"2026-12-01T10:00:00Z"},
          job_description:"شرح شغل ساختگی برای آزمون رابط کاربری.",
          evaluation:{summary_fa:"خلاصه ساختگی رزومه است. این متن فقط برای آزمون است.",
            score_reason_fa:"شواهد ساختگی با معیار شغلی مطابقت دارد.",score:86,
            criteria:[{criterion_id:"python",requirement:"Python",status:"met",
              evidence:"Python reporting",points:86}],missing_criterion_ids:[]},
          resume_url:"/api/resumes/synthetic-1"
        };
        else if (url.pathname === "/api/applications/synthetic-1/workflow" && method==="PATCH") {
          const body=JSON.parse(options.body||"{}");
          rows[0].review_stage=body.stage;
          workflowNotes["synthetic-1"]=body.note||"";
          data={application_id:"synthetic-1",stage:body.stage,note:body.note||"",updated_at:"2026-12-20T12:00:00Z"};
        }
        else if (url.pathname === "/api/jobs") data={total:2,jobs:[
          {job_id:"data",job_title:"کارشناس داده",description:"موقعیت آزمایشی داده",applicant_count:1,
           latest_application_at:"2026-12-01T10:00:00+00:00",posting_status:"not_reported",sources:["fixture"]},
          {job_id:"reporting",job_title:"کارشناس گزارش‌گیری",description:"موقعیت آزمایشی گزارش",applicant_count:1,
           latest_application_at:"2026-12-02T10:00:00+00:00",posting_status:"not_reported",sources:["fixture"]}
        ]};
        else if (url.pathname === "/api/pipeline") data={total:2,stages:[
          {stage:"new",count:rows.filter(x=>x.review_stage==="new").length,applications:rows.filter(x=>x.review_stage==="new")},
          ...["reviewing","shortlisted","rejected","hired","on_hold","needs_hr_review"].map(stage=>({
            stage,count:rows.filter(x=>x.review_stage===stage).length,applications:rows.filter(x=>x.review_stage===stage)
          }))
        ]};
        else if (url.pathname === "/api/scan/status") data={status:"idle"};
        else if (url.pathname === "/api/scans") data={scans:[{
          run_id:"synthetic-run-01",status:"completed",source:"demo",
          started_at:"2026-12-01T10:00:00Z",finished_at:"2026-12-01T10:01:00Z",
          applications_with_issues:0
        }]};
        else if (url.pathname === "/api/scans/synthetic-run-01") data={
          run_id:"synthetic-run-01",status:"completed",source:"demo",
          started_at:"2026-12-01T10:00:00Z",finished_at:"2026-12-01T10:01:00Z",
          applications_with_issues:0,collection_counts:{discovered:2,downloaded:2,evaluated:2}
        };
        else if (url.pathname === "/api/evaluations") data={evaluations:rows.map(x=>({...x,
          evaluation_reason:x.evaluation_status==="blocked"?"تأیید HR موجود نیست.":null,
          rubric_version:x.evaluation_status==="completed"?"demo-1":null,
          provider:x.evaluation_status==="completed"?"fixture":null,model:"offline-demo"}))};
        else if (url.pathname === "/api/rubric") data={rubrics:[{
          job_id:"data",version:"demo-1",fingerprint:"a".repeat(64),description:"Rubric نمونه",
          approval_status:"blocked",approval_reason:"Rubric نمایشی است و تأیید واقعی ندارد.",
          criteria:[{id:"python",requirement:"تجربه پایتون",weight:100}]
        }]};
        else if (url.pathname === "/api/reports") data={reports:[{
          name:"report.xlsx",size_bytes:12000,created_at:"2026-12-01T10:00:00Z",
          download_url:"/api/export"
        }]};
        else if (url.pathname === "/api/operations") data={mode:"demo",schema_version:1,
          checked_at:"2026-12-01T10:00:00Z",network_checked:false,python:[3,13,0],platform:"linux",packages:[],
          checks:[
            ["runtime","READY","runtime_supported"],["dependencies","READY","dependencies_match"],
            ["storage","READY","private_accessible"],["snapshots","READY","snapshot_valid"],
            ["archive","READY","private_accessible"],["pdf","NOT_VERIFIED","document_probe_required"],
            ["docx","NOT_VERIFIED","document_probe_required"],["excel","NOT_VERIFIED","document_probe_required"],
            ["browser","NOT_VERIFIED","browser_installed_unverified"],
            ...["employer","session","provider","rubric","approval","external_authorization",
              "share","n8n","backup","restore"].map(id=>[id,"DISABLED","demo_isolated"])
          ].map(([id,state,reason],index)=>({id,state,reason,required:index<8,category:"application"}))};
        else if (url.pathname === "/api/reports/generate" && method==="POST")
          {data={status:"completed",application_count:2};status=201;}
        else if (url.pathname === "/api/scan" && method==="POST")
          {data={run_id:"synthetic-run-02",status:"completed",applications_with_issues:0};status=202;}
        else if (url.pathname === "/api/export" && method==="HEAD") data=null;
        else if (url.pathname === "/api/export" && method==="GET") {
          data=null; headers={"Content-Type":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"};
        } else if (url.pathname.startsWith("/api/resumes/")) {
          data=null; headers={"Content-Type":"application/pdf"};
        } else {data={error:"fixture route not found"};status=404;}
        const body=(method==="HEAD" || data===null)?null:JSON.stringify(data);
        return new Response(body,{status,headers});
      };
    })();
    """.replace("__ROWS__", fixture_json)

    failures = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=args.chromium, args=["--no-sandbox"])
        try:
            for width, height in ((1440,900),(1280,800),(768,1024),(375,812)):
                page=browser.new_page(viewport={"width":width,"height":height})
                page.set_content(html,wait_until="domcontentloaded")
                page.evaluate(mock)
                page.add_style_tag(content=css)
                page.add_script_tag(content=js)
                try:
                    page.keyboard.press("Tab")
                    assert page.locator(".skip-link").evaluate("(el) => el === document.activeElement"), "skip link is not first in keyboard order"
                    page.keyboard.press("Enter")
                    assert page.evaluate("document.activeElement.id") == "main-content", "skip link did not focus main content"
                    page.locator("#workspace").wait_for(state="visible",timeout=5000)
                    page.locator("#applicant-rows tr").nth(1).wait_for(state="attached",timeout=5000)
                    assert page.locator("#demo-banner").is_visible(), "demo banner missing"
                    assert page.locator("#overview-pipeline .pipeline-stage").count()==7, "dashboard HR pipeline summary missing"
                    page.locator("#scan").click()
                    page.wait_for_function(
                        "() => document.querySelector('#run-state').textContent.includes('موفق')",
                        timeout=3000,
                    )
                    assert any(x["path"]=="/api/scan" and x["method"]=="POST"
                               for x in page.evaluate("window.__jobinjaRequests")), "synthetic scan did not run"
                    page.locator('[data-page="applicants"]').click()
                    expect(page.locator("#applicant-rows tr")).to_have_count(2, timeout=5000)
                    assert page.locator("#applicant-rows tr").first.locator("td").count()==7, "recruitment stage column missing"
                    assert page.locator('[data-page="applicants"]').get_attribute("aria-current") == "page"
                    assert page.url.endswith("#applicants"), "navigation state was not added to browser history"
                    page.locator('[data-page="jobs"]').click()
                    page.locator("#job-list .record-item").nth(1).wait_for(timeout=3000)
                    assert "وضعیت آگهی از منبع دریافت نشده" in page.locator("#job-list").inner_text(), "unknown posting status was not disclosed"
                    page.locator('[data-page="pipeline"]').click()
                    page.locator("#pipeline-summary .pipeline-stage").first.wait_for(timeout=3000)
                    assert page.locator("#pipeline-list .record-item").count()==2, "pipeline applicants missing"
                    page.locator('[data-page="applicants"]').click()
                    page.locator("#applicant-rows button").first.click()
                    page.locator("#details[open]").wait_for(state="visible")
                    page.locator('.workflow-editor select').select_option("shortlisted")
                    page.locator('.workflow-editor textarea').fill("برای مصاحبه فنی")
                    page.locator('.workflow-editor button.primary').click()
                    page.wait_for_function(
                        "() => document.querySelector('#notice').textContent.includes('ذخیره شد')",
                        timeout=3000,
                    )
                    assert page.locator('.workflow-editor select').input_value()=="shortlisted", "workflow stage was not refreshed"
                    assert page.locator('.workflow-editor textarea').input_value()=="برای مصاحبه فنی", "workflow note was not persisted in detail response"
                    assert any(x["path"].endswith("/workflow") and x["method"]=="PATCH" for x in page.evaluate("window.__jobinjaRequests")), "workflow update did not reach the API"
                    page.locator("#details form button").click()
                    page.locator('[data-page="scans"]').click()
                    assert page.url.endswith("#scans"), "second navigation state was not recorded"
                    page.locator("#scan-history .record-item button").first.click()
                    page.locator("#details[open]").wait_for(state="visible")
                    assert "جزئیات اجرای اسکن" in page.locator("#detail-title").inner_text(), "scan detail dialog did not open"
                    page.wait_for_function(
                        "() => document.querySelector('#detail-body').textContent.includes('synthetic-run-01')",
                        timeout=3000,
                    )
                    assert "synthetic-run-01" in page.locator("#detail-body").inner_text(), "scan run ID missing from detail dialog"
                    page.locator("#details form button").click()
                    page.evaluate("history.back()")
                    page.wait_for_function("location.hash === '#applicants'")
                    assert page.locator("#page-applicants").is_visible(), "browser back did not restore the previous module"
                    page.locator("#applicant-rows button").first.click()
                    page.locator("#details[open]").wait_for(state="visible")
                    page.wait_for_function(
                        "() => document.querySelector('#detail-title').textContent.includes('متقاضی نمونه اول')",
                        timeout=3000,
                    )
                    assert "متقاضی نمونه اول" in page.locator("#detail-title").inner_text(), "detail modal did not load"
                    page.locator("#details form button").click()
                    page.locator('[data-page="scans"]').click()
                    page.locator("#scan-history .record-item .badge").wait_for(timeout=3000)
                    page.locator('[data-page="evaluations"]').click()
                    page.locator("#rubric-list .record-item").wait_for(timeout=3000)
                    page.locator('[data-page="reports"]').click()
                    page.locator("#report-list .record-item").wait_for(timeout=3000)
                    page.locator("#generate-report").click()
                    page.wait_for_function(
                        "() => document.querySelector('#notice').textContent.includes('گزارش اکسل')",
                        timeout=3000,
                    )
                    assert "گزارش اکسل" in page.locator("#notice").inner_text(), "report generation feedback missing"
                    page.locator('[data-page="system"]').click()
                    page.locator("#system-grid .system-item").nth(18).wait_for(timeout=3000)
                    assert page.locator("#system-grid").locator(".system-item").count()==19, "system status missing"
                    assert page.locator("#system-grid").get_attribute("aria-busy") == "false", "system status remained busy"
                    assert page.locator('[data-check="browser"]').get_attribute("data-state")=="NOT_VERIFIED"
                    page.locator("#ops-filter").select_option("core")
                    assert page.locator("#system-grid .system-item:visible").count()==8
                    page.locator("#ops-filter").select_option("all")
                    overflow=page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                    if overflow>0: failures.append(f"{width}x{height}: horizontal overflow {overflow}px")
                    assert not any(not item["path"].startswith("/api/") for item in page.evaluate("window.__jobinjaRequests"))
                    print(f"PASS {width}x{height}: modules, applicant and scan detail dialogs, report action, and no overflow")
                except Exception as exc:
                    failures.append(f"{width}x{height}: {exc}")
                    print(f"FAIL {width}x{height}: {exc!r}")
                finally:
                    page.close()
        finally:
            browser.close()
    if failures:
        print("Failures:", failures)
        return 1
    print("All synthetic browser product-shell checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
