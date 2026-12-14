"""Chromium and loopback tests for the employer CV adapter. All data is synthetic."""

from contextlib import contextmanager
from io import BytesIO
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from flask import Flask, Response, redirect, request, send_file
from openpyxl import load_workbook
import pymupdf

from browser_employer_fixture import contract, fixture_app, serve
from jobinja.browser_agent import ApplicantPreview, BrowserAccessError, EmployerBrowser, Listing, chromium
from jobinja.employer_collection import collect_employer
from jobinja.intake_errors import EmployerAuthenticationRequired, ResumeDownloadError
from jobinja.scans import summarize_scan
from jobinja.storage import Checkpoint, JsonApplicationStore


RECAPTCHA = '<iframe src="https://google.com/recaptcha/api2/anchor"></iframe>'


class BrowserDownloadTests(unittest.TestCase):
    def setUp(self):
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.data = self.root / "private"
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.config = contract()
        self.config.employer_id = "synthetic-employer"
        self.config.navigation.viewer_document_id = "original-document"
        self.config.navigation.download_verification_paths = ("/sign-in",)
        self.mode = "direct"
        self.hits = []
        self.timeout_ms = 2500
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), "A synthetic application records weekly reporting and data checks.")
            self.pdf = pdf.tobytes()

        cdn = Flask("synthetic-document-cdn")
        self.cdn = self.enterContext(serve(cdn)).replace("127.0.0.1", "localhost")
        self.config.navigation.download_origins = (self.cdn,)

        @cdn.get("/original")
        def cdn_file():
            self.hits.append("cdn")
            if request.cookies.get("fixture-auth") or request.cookies.get("fixture-cdn") != "fixture-document":
                return "", 403
            return Response(self.pdf, mimetype="application/octet-stream")

        app, self.remote = fixture_app()
        self.app = app
        self.panel = self.enterContext(serve(app))

        @app.get("/inline")
        def inline():
            self.hits.append("inline")
            return Response(self.pdf, mimetype="application/pdf", headers={"Content-Disposition": "inline"})

        @app.get("/forward")
        def forward():
            self.hits.append("redirect")
            return redirect(self.cdn + "original", 307)

        def download(posting, applicant):
            self.hits.append((posting, applicant))
            if self.mode == "direct":
                return send_file(BytesIO(self.pdf), mimetype="application/pdf",
                                 download_name="opaque.txt", as_attachment=True)
            if self.mode == "inline":
                return inline()
            if self.mode == "viewer":
                return '<iframe id="original-document" src="/inline"></iframe>'
            if self.mode == "ambiguous-viewer":
                return ('<a id="original-document" href="/inline">One</a>'
                        '<a id="original-document" href="/inline">Two</a>')
            if self.mode == "cdn":
                return redirect("/forward")
            if self.mode == "loop":
                return redirect(request.path)
            if self.mode == "expired":
                return redirect("/sign-in?fixture-private-context")
            if self.mode == "challenge":
                return '<form><input type="password"></form>', 403
            if self.mode == "viewer-recaptcha":
                return RECAPTCHA + '<iframe id="original-document" src="/inline"></iframe>'
            if self.mode == "invalid":
                return Response(b"<html>fixture-private-context</html>", mimetype="application/pdf")
            if self.mode == "truncated":
                return Response(self.pdf[:-12], mimetype="application/pdf")
            if self.mode == "interrupted":
                return Response(self.pdf[:50], mimetype="application/pdf",
                                headers={"Content-Length": str(len(self.pdf))})
            if self.mode == "slow":
                time.sleep(.6)
                return inline()
            if self.mode == "native-slow":
                def chunks():
                    yield self.pdf[:400]
                    time.sleep(1.7)
                    yield self.pdf[400:]

                return Response(chunks(), mimetype="application/pdf", headers={
                    "Content-Disposition": "attachment; filename=opaque.pdf",
                    "Content-Length": str(len(self.pdf)),
                })
            return "fixture-private-context", int(self.mode)

        app.view_functions["download"] = download

    @contextmanager
    def agent(self, *, signed_in=True):
        with chromium(self.state, executable_path=os.getenv("JOBINJA_TEST_CHROMIUM"),
                      headless=True) as (context, page):
            if signed_in:
                context.add_cookies([
                    {"name": "fixture-auth", "value": "fixture-session", "url": self.panel},
                    {"name": "fixture-cdn", "value": "fixture-document", "url": self.cdn},
                ])
            agent = EmployerBrowser(context, page, self.config, panel=self.panel, limit=1,
                                    download_timeout_ms=self.timeout_ms)
            yield agent

    def scan(self):
        with self.agent() as agent:
            report = collect_employer(lambda: agent, data_dir=self.data, employer_id=self.config.employer_id,
                                      rubrics=self.config.navigation.rubrics)
            self.completed_transfers = agent.downloads_completed
        self.assertFalse(list(self.state.glob("browser-downloads-*")))
        self.assertFalse(list(self.data.glob(".employer-*")))
        row, = JsonApplicationStore(self.data / "applications.json").records()
        self.assertEqual(row.application.key, ("jobinja:synthetic-employer", "p1", "a1"))
        return row, report

    def assert_original(self, row):
        self.assertEqual(row.checkpoint, Checkpoint.EXTRACTED)
        path = self.data / "resumes" / row.resume_path
        self.assertEqual(path.read_bytes(), self.pdf)
        with pymupdf.open(path) as original:
            self.assertEqual(original.page_count, 1)
            self.assertFalse(original.is_repaired)

    def assert_failed(self, text):
        row, _ = self.scan()
        self.assertEqual(row.checkpoint, Checkpoint.DISCOVERED)
        self.assertEqual(row.status, "failed")
        self.assertIsNone(row.resume_path)
        self.assertIn(text, row.issue.reason)
        self.assertNotIn("fixture-private-context", row.issue.reason)
        self.assertFalse(list((self.data / "resumes").iterdir()))
        self.assertEqual(self.completed_transfers, 0)
        outcome = summarize_scan((row,), self.data / "resumes", {row.application.key})
        self.assertEqual(outcome.reason_code, "resume_download_failed")
        self.assertEqual(outcome.error, row.issue.reason)

    def test_attachment_without_pdf_filename_and_duplicate_retry(self):
        self.config.navigation.filename_attribute = None
        row, report = self.scan()
        self.assert_original(row)
        self.assertEqual(self.completed_transfers, 1)
        self.assertEqual(self.scan()[0], row)
        self.assertEqual(self.completed_transfers, 0)
        self.assertEqual(self.hits, [("p1", "a1")])
        book = load_workbook(report)
        try:
            self.assertEqual(book.active.max_row, 2)
            self.assertTrue(book.active["C2"].hyperlink.target.endswith(row.resume_path))
        finally:
            book.close()

    def test_missing_archive_is_restored_only_from_matching_original(self):
        row, _ = self.scan()
        saved = self.data / "resumes" / row.resume_path
        saved.unlink()
        self.assert_original(self.scan()[0])
        self.assertEqual(self.hits, [("p1", "a1")] * 2)
        self.assertEqual(len(list((self.data / "resumes").iterdir())), 1)

    def test_corrupted_archive_is_restored_from_matching_original(self):
        row, _ = self.scan()
        saved = self.data / "resumes" / row.resume_path
        saved.write_bytes(b"corrupted archive")

        recovered, report = self.scan()
        self.assert_original(recovered)
        self.assertEqual(recovered, row)
        self.assertEqual(self.hits, [("p1", "a1")] * 2)
        book = load_workbook(report)
        try:
            self.assertEqual(book.active.max_row, 2)
            self.assertTrue(book.active["C2"].hyperlink.target.endswith(row.resume_path))
        finally:
            book.close()

    def _use_row_previews(self, *, mismatch=False):
        spec = self.config.navigation
        self.config.approved_applicants = {"p1": {"a1"}}
        spec.rubrics = {"p1": spec.rubrics["p1"]}
        spec.postings = Listing.model_validate({
            "ready": {"role": "region", "name": "Fixture postings"},
            "links": {"role": "link"}, "id_from_link_path": True,
        })
        spec.applicants = Listing.model_validate({
            "ready": {"css": "table"}, "links": {"css": "tr[data-record]"},
            "id_attribute": "data-record", "title": {"css": ".candidate-name"},
        })
        spec.applicant_preview = ApplicantPreview.model_validate({
            "open": {"css": "a.preview"}, "dialog": {"css": "section[data-endpoint]"},
            "ready": {"css": ".preview-ready"}, "row_target_attribute": "data-target-url",
            "dialog_target_attribute": "data-endpoint",
        })

        def listing(posting):
            target_id = "a2" if mismatch else "a1"
            return (
                '<nav aria-label="Fixture authenticated"><a href="/postings">Employer</a></nav>'
                '<table><tbody><tr data-record="a2" data-target-url="/detail/p1/a2">'
                '<td class="candidate-name">Out-of-scope fixture</td><td><a class="preview" href="#" '
                'onclick="throw Error(\'Out of scope\')">Open</a></td></tr>'
                '<tr data-record="a1" data-target-url="/detail/p1/a1">'
                '<td class="candidate-name">Approved fixture</td><td><a class="preview" href="#" '
                'onclick="document.querySelector(\'section\').hidden=false;return false">Open</a></td>'
                '</tr></tbody></table>'
                f'<section hidden data-endpoint="/detail/p1/{target_id}"><div class="preview-ready">'
                f'<a href="/cv/{posting}/{target_id}" target="_blank">Fixture resume download</a></div></section>'
            )

        self.app.view_functions["applicants"] = listing

    def test_fragment_preview_download_uses_only_the_approved_row(self):
        self._use_row_previews()
        row, report = self.scan()
        self.assert_original(row)
        self.assertEqual(row.application.candidate_name, "Approved fixture")
        self.assertEqual(self.hits, [("p1", "a1")])
        self.assertEqual(self.scan()[0], row)
        self.assertEqual(self.hits, [("p1", "a1")])

    def test_fragment_preview_rejects_a_mismatched_dialog(self):
        self._use_row_previews(mismatch=True)
        with self.agent() as agent:
            posting, = agent.postings(None).items
            with self.assertRaisesRegex(ResumeDownloadError, "does not match"):
                agent.applicants(posting.id, None)
        self.assertEqual(self.hits, [])

    def test_scoped_preview_rejects_a_target_shared_with_an_unapproved_row(self):
        self._use_row_previews(mismatch=True)
        listing = self.app.view_functions["applicants"]

        def shared_target(posting):
            return listing(posting).replace(
                'data-record="a1" data-target-url="/detail/p1/a1"',
                'data-record="a1" data-target-url="/detail/p1/a2"',
            )

        self.app.view_functions["applicants"] = shared_target
        with self.agent() as agent:
            posting, = agent.postings(None).items
            with self.assertRaisesRegex(ResumeDownloadError, "shared by distinct records"):
                agent.applicants(posting.id, None)
        self.assertEqual(self.hits, [])

    def test_preview_rejects_a_changed_target_before_download(self):
        self._use_row_previews()
        listing = self.app.view_functions["applicants"]
        change_target = False

        def changing_listing(posting):
            document = listing(posting)
            if change_target:
                return document.replace("/detail/p1/a1", "/detail/p1/a3").replace(
                    "/cv/p1/a1", "/cv/p1/a3"
                )
            return document

        self.app.view_functions["applicants"] = changing_listing
        with self.agent() as agent:
            posting, = agent.postings(None).items
            applicant, = agent.applicants(posting.id, None).items
            change_target = True
            with self.assertRaisesRegex(ResumeDownloadError, "changed before download"):
                with agent.open_resume(applicant.resume.reference):
                    self.fail("The changed target must be rejected before requesting a CV.")
        self.assertEqual(self.hits, [])

    def _native_button(self):
        self.config.navigation.download = self.config.navigation.download.model_copy(update={"role": "button"})

        def detail(posting, applicant):
            return ('<nav aria-label="Fixture authenticated"><a href="/postings">Employer</a></nav>'
                    f'<button type="button" onclick="location.href=\'/cv/{posting}/{applicant}\'">'
                    'Fixture resume download</button>')

        self.app.view_functions["detail"] = detail

    def test_supported_native_button_download(self):
        self._native_button()
        self.assert_original(self.scan()[0])
        self.assertEqual(self.hits, [("p1", "a1")])

    def test_started_native_download_has_a_completion_deadline(self):
        self._native_button()
        self.mode = "native-slow"
        self.timeout_ms = 750
        self.assert_failed("timed out before it finished")

    def test_direct_inline_pdf(self):
        self.mode = "inline"
        self.assert_original(self.scan()[0])
        self.assertEqual(self.hits, [("p1", "a1"), "inline"])

    def test_html_viewer_to_inline_pdf(self):
        self.mode = "viewer"
        self.assert_original(self.scan()[0])
        self.assertEqual(self.hits, [("p1", "a1"), "inline"])

    def test_redirect_to_cdn_with_origin_scoped_session(self):
        self.mode = "cdn"
        self.assert_original(self.scan()[0])
        self.assertEqual(self.hits, [("p1", "a1"), "redirect", "cdn"])

    def test_unapproved_redirect_is_blocked_before_contacting_cdn(self):
        self.mode = "cdn"
        self.config.navigation.download_origins = ()
        self.assert_failed("unapproved download origin")
        self.assertEqual(self.hits, [("p1", "a1"), "redirect"])

    def test_expired_session_and_challenge_never_save_a_cv(self):
        for mode in ("expired", "challenge", "401"):
            with self.subTest(mode=mode), self.agent() as agent:
                self.mode = mode
                with self.assertRaises(EmployerAuthenticationRequired):
                    collect_employer(lambda: agent, data_dir=self.data, employer_id=self.config.employer_id,
                                     rubrics=self.config.navigation.rubrics)
        row, = JsonApplicationStore(self.data / "applications.json").records()
        self.assertEqual(row.checkpoint, Checkpoint.DISCOVERED)
        self.assertFalse(list((self.data / "resumes").iterdir()))
        self.assertFalse(list(self.state.glob("browser-downloads-*")))

    def test_viewer_recaptcha_stops_before_following_document(self):
        self.mode = "viewer-recaptcha"
        with self.agent() as agent, self.assertRaises(EmployerAuthenticationRequired):
            collect_employer(lambda: agent, data_dir=self.data, employer_id=self.config.employer_id,
                             rubrics=self.config.navigation.rubrics)
        row, = JsonApplicationStore(self.data / "applications.json").records()
        self.assertEqual(row.checkpoint, Checkpoint.DISCOVERED)
        self.assertEqual(self.hits, [("p1", "a1")])
        self.assertFalse(list((self.data / "resumes").iterdir()))

    def test_protected_panel_recaptcha_requires_operator_verification(self):
        self.app.view_functions["protected"] = lambda: (RECAPTCHA, 403)
        with self.agent() as agent:
            agent.page.route("https://google.com/recaptcha/**", lambda route: route.abort())
            with self.assertRaises(EmployerAuthenticationRequired):
                agent.verify_session()
        self.assertFalse(self.hits)

    def test_http_errors_and_partial_content_are_explicit(self):
        for status in (403, 404, 429, 500, 206):
            with self.subTest(status=status):
                self.mode = str(status)
                self.assert_failed(f"HTTP {status}")

    def test_misleading_and_truncated_pdf_are_rejected(self):
        for mode, reason in (("invalid", "PDF signature"), ("truncated", "end marker")):
            with self.subTest(mode=mode):
                self.mode = mode
                self.assert_failed(reason)

    def test_timeout_and_interrupted_content_are_not_archived(self):
        self.timeout_ms = 200
        self.mode = "slow"
        self.assert_failed("timed out")
        self.timeout_ms = 1250
        self.mode = "interrupted"
        row, _ = self.scan()
        self.assertEqual(row.status, "failed")
        self.assertIsNone(row.resume_path)
        self.assertRegex(row.issue.reason, r"interrupted|timed out|incomplete")
        self.assertFalse(list((self.data / "resumes").iterdir()))

    def test_redirect_cycle_and_ambiguous_viewer_are_rejected(self):
        self.mode = "loop"
        self.assert_failed("redirect or viewer chain")
        self.mode = "ambiguous-viewer"
        self.assert_failed("configured viewer")
        self.assertNotIn("inline", self.hits)

    def test_applicant_detail_keeps_the_listing_identifier(self):
        def listing(posting):
            return ('<nav aria-label="Fixture authenticated"><a href="/postings">Employer</a></nav>'
                    '<section aria-label="Fixture applicants">'
                    f'<a data-id="a1" href="/detail/{posting}/a1?application=a1">Synthetic one</a>'
                    '</section>')

        original_detail = self.app.view_functions["detail"]

        def detail(posting, applicant):
            if request.args.get("application") == "a1":
                return redirect(f"/detail/{posting}/{applicant}?application=a2")
            return original_detail(posting, applicant)

        self.app.view_functions.update(applicants=listing, detail=detail)
        with self.agent() as agent:
            posting = agent.postings(None).items[0]
            with self.assertRaisesRegex(ResumeDownloadError, "changed its application identifier"):
                agent.applicants(posting.id, None)
            self.assertFalse(agent.observed_applicants)
        self.assertFalse(self.hits)

    def test_shared_detail_link_cannot_be_used_for_distinct_applicants(self):
        def listing(posting):
            return ('<nav aria-label="Fixture authenticated"><a href="/postings">Employer</a></nav>'
                    '<section aria-label="Fixture applicants">'
                    f'<a data-id="a1" href="/detail/{posting}/a1">Synthetic one</a>'
                    f'<a data-id="a2" href="/detail/{posting}/a1">Synthetic two</a></section>')

        self.app.view_functions["applicants"] = listing
        with self.agent() as agent:
            agent.remaining = None
            posting = agent.postings(None).items[0]
            with self.assertRaisesRegex(BrowserAccessError, "distinct application IDs"):
                agent.applicants(posting.id, None)
        self.assertFalse(self.hits)


if __name__ == "__main__":
    unittest.main()
