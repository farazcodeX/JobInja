"""Optional Chromium browser checks. All pages, cookies and CVs are synthetic."""

from contextlib import contextmanager
from io import BytesIO
import json
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from docx import Document
from flask import Flask, redirect, request, send_file
from openpyxl import load_workbook
from playwright.sync_api import Error as PlaywrightError
import pymupdf
from werkzeug.serving import make_server

from jobinja.browser_agent import (
    BrowserAccessError, BrowserContract, EmployerBrowser, _browser_error, chromium, open_page,
)
from jobinja.browser_pilot import PilotInput, collect_clicked_resume
from jobinja.employer_collection import EmployerAuthenticationRequired, collect_employer
from jobinja.intake_errors import IncompleteIntake
from jobinja.private_directory import PrivateDirectoryError, private_directory
from jobinja.storage import Checkpoint, JsonApplicationStore


def contract() -> BrowserContract:
    def role(kind, name=None):
        return {"role": kind, "name": name}

    def listing(name, next_name):
        return {
            "ready": role("region", name), "links": role("link"),
            "id_attribute": "data-id", "next": role("link", next_name),
        }

    return BrowserContract.model_validate({
        "protected_url": "/private", "authenticated": role("navigation", "Fixture authenticated"),
        "login_required": role("heading", "Fixture sign in"),
        "challenge": role("heading", "Fixture challenge"),
        "navigation": {
            "postings_link": role("link", "Fixture posting directory"),
            "postings": listing("Fixture postings", "Fixture more postings"),
            "applicants": listing("Fixture applicants", "Fixture more applicants"),
            "download": role("link", "Fixture resume download"),
            "filename_attribute": "data-filename",
            "rubrics": {
                identity: {"job_id": identity, "version": "fixture",
                           "description": "Evaluate fixture reporting work.",
                           "criteria": [{"id": "test", "requirement": "Reporting", "weight": 100}]}
                for identity in ("p1", "p2")
            },
        },
    })


def fixture_app():
    app = Flask(__name__)
    state = {"details": [], "downloads": [], "expire": False, "challenge": False, "links": True}
    nav = '<nav aria-label="Fixture authenticated"><a href="/postings">Fixture posting directory</a></nav>'
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "This synthetic resume describes weekly reporting and data checks.")
        content = pdf.tobytes()
    document = Document()
    document.add_paragraph("This synthetic DOCX describes weekly reporting and data checks.")
    buffer = BytesIO()
    document.save(buffer)
    docx = buffer.getvalue()

    @app.before_request
    def guard():
        if request.path == "/":
            return None
        if state["challenge"] or request.path == state.get("challenge_path"):
            return "<h1>Fixture challenge</h1>", 403
        if state["expire"] or request.cookies.get("fixture-auth") != "fixture-session":
            return redirect("/")
        return None

    @app.route("/", methods=["GET", "POST"])
    def sign_in():
        if request.method == "POST":
            if request.form.get("username") and request.form.get("password") != "fixture-secret":
                return "Denied", 401
            response = redirect("/private")
            response.set_cookie("fixture-auth", "fixture-session", max_age=3600, httponly=True)
            return response
        return "<h1>Fixture sign in</h1><form method=post><input name=username><input type=password name=password><button>Fixture sign in</button></form>"

    @app.get("/private")
    def protected():
        return nav

    @app.get("/postings")
    def postings():
        if request.args.get("page") == "2":
            return nav + '<section aria-label="Fixture postings"><a data-id=p2 href="/posting/p2">Fixture two</a></section>'
        return (
            nav + '<section aria-label="Fixture postings"><a data-id=p1 href="/posting/p1">Fixture one</a></section>'
            '<a href="/postings?page=2">Fixture more postings</a>'
        )

    @app.get("/posting/<posting>")
    def applicants(posting):
        applicant = "a2" if request.args.get("page") == "2" else "a1"
        html = (nav + '<section aria-label="Fixture applicants">'
                f'<a data-id={applicant} href="/detail/{posting}/{applicant}">Synthetic name</a></section>')
        if applicant == "a1":
            html += f'<a href="/posting/{posting}?page=2">Fixture more applicants</a>'
        return html

    @app.get("/detail/<posting>/<applicant>")
    def detail(posting, applicant):
        state["details"].append((posting, applicant))
        if not state["links"]:
            return nav
        suffix = "docx" if applicant == "a2" else "pdf"
        return nav + (
            f'<a data-filename="fixture.{suffix}" href="/cv/{posting}/{applicant}">Fixture resume download</a>'
        )

    @app.get("/cv/<posting>/<applicant>")
    def download(posting, applicant):
        state["downloads"].append((posting, applicant))
        if applicant == "a2":
            return send_file(BytesIO(docx), as_attachment=True, download_name="fixture.docx")
        return send_file(BytesIO(content), as_attachment=True, download_name="fixture.pdf")

    return app, state


@contextmanager
def serve(app):
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def approved(path, rubrics, model, provider="openai", *, approved_by="Synthetic HR"):
    path.write_text(json.dumps({"schema_version": 2, "approvals": [
        dict(employer_id="synthetic-employer", job_id=r.job_id, version=r.version,
             fingerprint=r.fingerprint, provider=provider, model=model,
             approved_by=approved_by, approved_at="2026-01-01T10:00:00Z")
        for r in rubrics]}))
    path.chmod(0o600)
    return path

class BrowserFixtureTests(unittest.TestCase):
    def setUp(self):
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        scratch = self.enterContext(TemporaryDirectory(prefix="jobinja-browser-fixture-"))
        self.state = private_directory(Path(scratch) / "state")
        app, self.remote = fixture_app()
        self.panel = self.enterContext(serve(app))
        self.config = contract()

    def browser(self):
        return chromium(self.state, executable_path=os.getenv("JOBINJA_TEST_CHROMIUM"), headless=True)

    def signed_in_profile(self):
        with self.browser() as (context, page):
            open_page(page, self.panel)
            page.get_by_role("button", name="Fixture sign in").click()
            EmployerBrowser(context, page, self.config, panel=self.panel).verify_session()

    def collect(self, limit=None):
        with self.browser() as (context, page):
            agent = EmployerBrowser(context, page, self.config, panel=self.panel, limit=limit)
            agent.verify_session()
            data_dir = self.state / "data"
            workbook = collect_employer(lambda: agent, data_dir=data_dir, rubrics=self.config.navigation.rubrics)
        records = JsonApplicationStore(data_dir / "applications.json").records()
        return workbook, records

    def test_authentication_requires_protected_marker_and_detects_expiry(self):
        with self.browser() as (context, page):
            agent = EmployerBrowser(context, page, self.config, panel=self.panel)
            with self.assertRaises(EmployerAuthenticationRequired):
                agent.verify_session()
        self.signed_in_profile()
        with self.browser() as (context, page):
            agent = EmployerBrowser(context, page, self.config, panel=self.panel)
            agent.verify_session()  # A fresh Chromium context reused the fixture's persisted cookie.
            self.remote["expire"] = True
            with self.assertRaises(EmployerAuthenticationRequired):
                agent.verify_session()
            with self.assertRaises(EmployerAuthenticationRequired):
                agent.sign_in(lambda: (None, None))
            self.remote["challenge"] = True
            with self.assertRaises(EmployerAuthenticationRequired):
                agent.verify_session()

    def test_collector_downloads_only_one_and_deduplicates(self):
        self.signed_in_profile()
        workbook, records = self.collect(limit=1)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].checkpoint, Checkpoint.EXTRACTED)
        self.assertEqual(set(self.remote["details"]), {("p1", "a1")})
        self.assertEqual(self.remote["downloads"], [("p1", "a1")])
        self.assertEqual(len(self.collect(limit=1)[1]), 1)
        book = load_workbook(workbook)
        try:
            self.assertEqual(book.active.max_row, 2)
            self.assertIsNotNone(book.active["C2"].hyperlink)
        finally:
            book.close()
        self.assertFalse(list(self.state.glob("browser-downloads-*")))

    def test_password_and_csv(self):
        import csv
        from jobinja.reporting import export_cv_csv

        with self.browser() as (context, page):
            agent = EmployerBrowser(context, page, self.config, panel=self.panel)
            agent.sign_in(lambda: ("fixture", "fixture-secret"))
            agent.sign_in(lambda: self.fail("Reused session requested credentials"))
        for _ in range(2):
            _, records = self.collect()
            path = export_cv_csv(records, self.state / "data")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(row["resume_text"] and (path.parent / row["original_file"]).is_file()
                            for row in rows))

    def test_daily_api_to_shared_workbook(self):
        import csv
        import json
        import time
        from functools import partial
        from unittest.mock import patch
        from jobinja.api import create_app

        class Provider:
            name, model = "openai", "fixture"

            def assess(self, instructions, input_json):
                return json.dumps({
                    "summary_fa": "رزومه بررسی شد. تجربه مرتبط ذکر شده است.",
                    "score_reason_fa": "شواهد مرتبط وجود دارد.",
                    "criteria": [{"criterion_id": "test", "status": "met",
                                  "evidence": json.loads(input_json)["resume_text"][:30].strip()}],
                })

        config = self.state / "contract.json"
        config.write_text(self.config.model_dump_json())
        shared = self.state / "hr"
        shared.mkdir()
        data = self.state / "private"
        client = create_app(dict(API_TOKEN="fixture", DATA_DIR=data, MANIFEST=None,
                                 EMPLOYER_ID="synthetic-employer", EMPLOYER_CONTRACT=config, BROWSER_STATE=self.state / "browser",
                                 HR_SHARE=shared, GEMINI_MODEL=None, RUBRIC_APPROVALS=approved(self.state / "approval.json", self.config.navigation.rubrics.values(), "fixture"), OPENAI_MODEL="fixture",
                                 BROWSER_AI_AUTHORIZED=True)).test_client()
        headers = {"Authorization": "Bearer fixture"}
        env = dict(JOBINJA_USERNAME="fixture", JOBINJA_PASSWORD="fixture-secret",
                   JOBINJA_CHROMIUM=os.getenv("JOBINJA_TEST_CHROMIUM", ""))
        with patch.dict(os.environ, env), patch("jobinja.daily.EmployerBrowser",
                partial(EmployerBrowser, panel=self.panel)), patch(
                "jobinja.openai_provider.OpenAIEvaluationProvider", return_value=Provider()):
            binary = os.getenv("JOBINJA_TEST_N8N")
            if binary:
                from release_n8n import LocalN8n
                url = self.enterContext(serve(client.application)).rstrip("/")
                runtime = LocalN8n(binary, self.state / "n8n", url, "fixture")
                runtime.verify_schedule()
                runtime.install()
                for _ in range(2):
                    runtime.execute("completed")
                    saved = JsonApplicationStore(data / "applications.json").records()
                    self.assertEqual(len(saved), 4)
                    self.assertTrue(all(r.evaluation and r.evaluation.score == 100 for r in saved))
                    self.assertTrue((shared / "report.xlsx").is_file())
            for _ in range(2):
                response = client.post("/api/scan", headers=headers)
                self.assertEqual(response.status_code, 202)
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    result = client.get(response.headers["Location"], headers=headers).get_json()
                    if result["status"] != "running":
                        break
                    time.sleep(.1)
                self.assertEqual(result["status"], "completed", result)
        with (data / "applications.csv").open(encoding="utf-8-sig") as stream:
            self.assertEqual(len(list(csv.DictReader(stream))), 4)
        self.assertEqual({p.name for p in shared.iterdir()}, {"report.xlsx", "resumes"})
        book = load_workbook(shared / "report.xlsx")
        try:
            from urllib.parse import unquote
            self.assertEqual(book.active.max_row, 5)
            for row in list(book.active.rows)[1:]:
                self.assertEqual(row[4].value, 100)
                self.assertTrue((shared / unquote(row[2].hyperlink.target)).is_file())
        finally:
            book.close()

    def test_acceptance_scope_only_opens_approved_applicant(self):
        from unittest.mock import patch
        from functools import partial
        from jobinja.daily import run_daily

        config = self.config.model_dump(mode="json")
        config["navigation"]["rubrics"].pop("p2")
        config["approved_applicants"] = {"p1": ["a2"]}
        config = BrowserContract.model_validate(config)
        path = self.state / "scoped-contract.json"
        path.write_text(config.model_dump_json(), encoding="utf-8")
        self.signed_in_profile()
        data = self.state / "scoped-data"
        shared = self.state.parent / "scoped-shared"
        shared.mkdir()
        with patch.dict(os.environ, {"JOBINJA_CHROMIUM": os.getenv("JOBINJA_TEST_CHROMIUM", "")}), patch(
            "jobinja.daily.EmployerBrowser", partial(EmployerBrowser, panel=self.panel)
        ):
            for attempt in range(2):
                result = run_daily(data, path, self.state, shared=shared)
                self.assertEqual(result.applications_with_issues, 1)
                self.assertEqual(result.collection_counts, {
                    "discovered": 1, "transfers_completed": 1 - attempt,
                    "reused": attempt, "download_issues": 0,
                })
            records = JsonApplicationStore(data / "applications.json").records()
            self.assertEqual([(r.application.job_id, r.application.application_id) for r in records],
                             [("p1", "a2")])
            self.assertEqual(set(self.remote["downloads"]), {("p1", "a2")})
            self.assertEqual(set(self.remote["details"]), {("p1", "a2")})
            initial_report = (shared / "report.xlsx").read_bytes()
            # A fresh store excludes prior data when testing a missing selection.
            config.approved_applicants = {"p1": {"missing-id"}}
            path.write_text(config.model_dump_json(), encoding="utf-8")
            with self.assertRaisesRegex(IncompleteIntake, "approved applications"):
                run_daily(self.state / "empty", path, self.state, shared=shared)
            self.assertEqual((shared / "report.xlsx").read_bytes(), initial_report)

            config.approved_applicants = {"p1": {"a2"}}
            config.navigation.posting_descriptions = {"p1": config.navigation.rubrics.pop("p1").description}
            path.write_text(config.model_dump_json(), encoding="utf-8")
            outcome = run_daily(data, path, self.state, shared=shared)
            self.assertEqual(outcome.reason_code, "evaluation_blocked")
            blocked, = JsonApplicationStore(data / "applications.json").records()
            self.assertEqual(blocked.evaluation_status, "blocked")
            self.assertIsNone(blocked.current_evaluation)

    def test_api_resumes_browser_after_verification_and_manifest_deduplicates(self):
        import json
        import time
        from functools import partial
        from unittest.mock import patch
        from jobinja.api import create_app

        class Provider:
            name, model = "openai", "fixture"
            calls = 0

            def assess(self, instructions, input_json):
                self.calls += 1
                return json.dumps({
                    "summary_fa": "رزومه بررسی شد. تجربه مرتبط ذکر شده است.",
                    "score_reason_fa": "شواهد مرتبط وجود دارد.",
                    "criteria": [{"criterion_id": "test", "status": "met",
                                  "evidence": json.loads(input_json)["resume_text"][:30].strip()}],
                })

        def scan(client):
            headers = {"Authorization": "Bearer fixture"}
            start = client.post("/api/scan", headers=headers)
            self.assertEqual(start.status_code, 202)
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                result = client.get(start.headers["Location"], headers=headers).get_json()
                if result["status"] != "running":
                    return result
                time.sleep(.05)
            self.fail("Synthetic scan did not finish.")

        self.signed_in_profile()
        data = self.state / "resume-data"
        shared = self.state.parent / "resume-hr"
        shared.mkdir()
        contract_path = self.state / "resume-contract.json"
        contract_path.write_text(self.config.model_dump_json(), encoding="utf-8")
        config = dict(API_TOKEN="fixture", DATA_DIR=data, EMPLOYER_ID="synthetic-employer",
                      HR_SHARE=shared, GEMINI_MODEL=None, RUBRIC_APPROVALS=approved(self.state / "approval.json", self.config.navigation.rubrics.values(), "fixture"), OPENAI_MODEL="fixture")
        browser_config = config | {"EMPLOYER_CONTRACT": contract_path, "BROWSER_STATE": self.state,
                                   "BROWSER_AI_AUTHORIZED": True}
        provider = Provider()
        self.remote["challenge_path"] = "/detail/p1/a2"
        with patch.dict(os.environ, {"JOBINJA_CHROMIUM": os.getenv("JOBINJA_TEST_CHROMIUM", "")}), patch(
            "jobinja.daily.EmployerBrowser", partial(EmployerBrowser, panel=self.panel)
        ), patch("jobinja.openai_provider.OpenAIEvaluationProvider", return_value=provider):
            interrupted = scan(create_app(browser_config).test_client())
            self.assertEqual(interrupted["status"], "verification_required")
            self.assertEqual(provider.calls, 1)
            self.assertEqual(self.remote["downloads"], [("p1", "a1")])
            self.assertTrue((data / "report.xlsx").is_file())
            self.assertFalse((shared / "report.xlsx").exists())
            self.remote.pop("challenge_path")
            resumed = scan(create_app(browser_config).test_client())
            self.assertEqual(resumed["resumed_from"], interrupted["run_id"])
            self.assertEqual(resumed["status"], "completed")
            self.assertEqual(provider.calls, 4)
            self.assertEqual(self.remote["downloads"].count(("p1", "a1")), 1)

            store = JsonApplicationStore(data / "applications.json")
            before = {row.application.key: row for row in store.records()}
            manifest = data / "synthetic-manifest.json"
            manifest.write_text(json.dumps({
                "employer_id": "synthetic-employer",
                "postings": [{
                    "title": f"Synthetic {job}", "rubric": rubric.model_dump(mode="json"),
                    "applications": [{
                        "application_id": app, "candidate_name": row.application.candidate_name,
                        "resume_path": f"resumes/{row.resume_path}",
                    } for (_, post, app), row in before.items() if post == job],
                } for job, rubric in self.config.navigation.rubrics.items()],
            }), encoding="utf-8")
            # Approval of a rubric does not grant authorization for browser CVs.
            restricted = create_app(config | {"MANIFEST": manifest, "BROWSER_AI_AUTHORIZED": False}).test_client()
            blocked = scan(restricted)
            self.assertEqual(blocked["status"], "partial")
            self.assertEqual(blocked["reason_code"], "evaluation_blocked")
            self.assertEqual(provider.calls, 4)
            redacted = load_workbook(shared / "report.xlsx")
            try:
                self.assertEqual(redacted.active.max_row, 5)
                self.assertTrue(all(redacted.active.cell(i, 5).value is None for i in range(2, 6)))
            finally:
                redacted.close()
            manifest_client = create_app(config | {"MANIFEST": manifest, "BROWSER_AI_AUTHORIZED": True}).test_client()
            for _ in range(2):
                self.assertEqual(scan(manifest_client)["status"], "completed")
            self.assertEqual(provider.calls, 4)
            after = {row.application.key: row for row in store.records()}
            self.assertEqual(after.keys(), before.keys())
            self.assertTrue(all(row.intake_methods == ("browser", "manifest") for row in after.values()))
            report = load_workbook(shared / "report.xlsx")
            try:
                self.assertEqual(report.active.max_row, 5)
                self.assertTrue(all(report.active.cell(i, 5).value is not None for i in range(2, 6)))
            finally:
                report.close()

    def test_paginates_postings_and_applicants(self):
        self.signed_in_profile()
        _, records = self.collect()
        self.assertEqual({(r.application.job_id, r.application.application_id) for r in records}, {
            ("p1", "a1"), ("p1", "a2"), ("p2", "a1"), ("p2", "a2"),
        })
        self.assertEqual({Path(r.resume_path).suffix for r in records}, {".pdf", ".docx"})
        self.assertTrue(all(r.checkpoint == Checkpoint.EXTRACTED for r in records))

    def test_missing_action_keeps_retryable_applicant(self):
        self.signed_in_profile()
        self.remote["links"] = False
        _, records = self.collect(limit=1)
        record, = records
        self.assertEqual(record.checkpoint, Checkpoint.DISCOVERED)
        self.assertIsNone(record.resume_path)
        self.assertFalse(self.remote["downloads"])

    def test_rejects_external_protected_url_and_symlink_profile(self):
        with self.browser() as (context, page):
            bad = self.config.model_copy(update={"protected_url": "https://example.invalid/private"})
            with self.assertRaises(BrowserAccessError):
                EmployerBrowser(context, page, bad, panel=self.panel)
        link = self.state / "symlink"
        link.symlink_to(self.state / "browser-profile", target_is_directory=True)
        with self.assertRaises(PrivateDirectoryError):
            private_directory(link)



    def test_operator_click_extracts_and_deduplicates_without_ui_contract(self):
        self.signed_in_profile()
        data_dir = self.state / "pilot-data"
        selection = PilotInput(
            rubric=self.config.navigation.rubrics["p1"],
            job_title="Fixture one",
            application_id="a1",
        )
        for _ in range(2):
            with self.browser() as (_, page):
                open_page(page, self.panel + "detail/p1/a1")
                workbook = collect_clicked_resume(
                    page, selection=selection, data_dir=data_dir, panel=self.panel,
                    arm=page.get_by_role("link", name="Fixture resume download").click,
                )
        record, = JsonApplicationStore(data_dir / "applications.json").records()
        self.assertEqual(record.checkpoint, Checkpoint.EXTRACTED)
        self.assertIsNone(record.evaluation)
        self.assertEqual(record.application.key, ("jobinja:legacy-single-employer", "p1", "a1"))
        self.assertEqual(self.remote["downloads"], [("p1", "a1")] * 2)
        book = load_workbook(workbook)
        try:
            self.assertEqual(book.active.max_row, 2)
            self.assertIsNotNone(book.active["C2"].hyperlink)
        finally:
            book.close()

    def test_browser_errors_redact_private_context(self):
        error = _browser_error(PlaywrightError("net::ERR_TUNNEL_CONNECTION_FAILED fixture-private-value"))
        self.assertIn("proxy failure", str(error))
        self.assertNotIn("fixture-private-value", str(error))


if __name__ == "__main__":
    unittest.main()
