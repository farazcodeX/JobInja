"""Protected Flask API for applications, reports, and collection runs."""

from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
import hashlib
from hmac import compare_digest
import json
import os
from pathlib import Path
from statistics import mean

from flask import Flask, abort, jsonify, render_template, request, send_file, url_for
from openai import OpenAIError
from werkzeug.exceptions import HTTPException

from jobinja.collection import collect_and_report
from jobinja.evaluation import EvaluationError
from jobinja.gemini import GeminiProvider
from jobinja.jobinja_export import load_bundle
from jobinja.openai_provider import OpenAIEvaluationProvider
from jobinja.resume import resolve_archived_resume
from jobinja.scans import ScanOutcome, ScanRuns, summarize_scan
from jobinja.storage import ApplicationRecord, InvalidStore, JsonApplicationStore, RunInProgress


def _application_id(record: ApplicationRecord) -> str:
    return hashlib.sha256(json.dumps(record.application.key).encode()).hexdigest()


def _summary(record: ApplicationRecord, *, resume_available: bool) -> dict:
    application = record.application
    return {
        "id": _application_id(record),
        "candidate_name": application.candidate_name,
        "job_id": application.job_id,
        "job_title": application.job_title,
        "applied_at": application.applied_at.isoformat() if application.applied_at else None,
        "status": record.status,
        "score": record.current_evaluation.score if record.current_evaluation else None,
        "evaluation_status": record.evaluation_status,
        "resume_available": resume_available,
    }


def create_app(
    config: dict | None = None,
    *,
    store: JsonApplicationStore | None = None,
    scan: Callable[[], int] | None = None,
) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(
        API_TOKEN=os.getenv("JOBINJA_API_TOKEN"),
        DATA_DIR=os.getenv("JOBINJA_DATA_DIR", "data/jobinja"),
        EMPLOYER_CONTRACT=os.getenv("JOBINJA_EMPLOYER_CONTRACT"),
        BROWSER_STATE=os.getenv("JOBINJA_BROWSER_STATE"),
        HR_SHARE=os.getenv("JOBINJA_HR_SHARE"),
        MANIFEST=os.getenv("JOBINJA_MANIFEST"),
        EMPLOYER_ID=os.getenv("JOBINJA_EMPLOYER_ID"),
        LEGACY_EMPLOYER_ID=os.getenv("JOBINJA_LEGACY_EMPLOYER_ID"),
        GEMINI_MODEL=os.getenv("JOBINJA_GEMINI_MODEL"),
        OPENAI_MODEL=os.getenv("JOBINJA_OPENAI_MODEL"),
        BROWSER_AI_AUTHORIZED=os.getenv("JOBINJA_BROWSER_AI_AUTHORIZED") == "1",
    )
    if config:
        app.config.update(config)

    token = app.config["API_TOKEN"]
    if not isinstance(token, str) or not token.strip():
        raise RuntimeError("Set JOBINJA_API_TOKEN before starting the API.")
    expected = f"Bearer {token}".encode()

    data_dir = Path(app.config["DATA_DIR"]).resolve()
    if store is None:
        store = JsonApplicationStore(data_dir / "applications.json",
                                     legacy_employer_id=app.config["LEGACY_EMPLOYER_ID"])
    resume_root = data_dir / "resumes"
    report_path = data_dir / "report.xlsx"
    manifest = app.config["MANIFEST"]
    model = app.config["OPENAI_MODEL"]
    gemini = app.config["GEMINI_MODEL"]
    if gemini and model:
        raise RuntimeError("Select only one evaluation provider.")
    contract = app.config["EMPLOYER_CONTRACT"]
    if contract and (manifest or not app.config["BROWSER_STATE"]):
        raise RuntimeError("Employer mode requires JOBINJA_BROWSER_STATE and no JOBINJA_MANIFEST.")
    runs = ScanRuns(data_dir / "scans.json")

    def process_scan(*, resume: bool = False) -> ScanOutcome:
        provider = None
        block = None
        if contract and not app.config["BROWSER_AI_AUTHORIZED"]:
            block = "External evaluation of employer CVs awaits explicit HR authorization."
        elif gemini:
            try:
                provider = GeminiProvider(gemini)
            except EvaluationError:
                block = "Configure GEMINI_API_KEY and the approved Gemini model, then rerun the scan."
        elif model:
            try:
                provider = OpenAIEvaluationProvider(model)
            except OpenAIError:
                block = "Configure OPENAI_API_KEY and the approved OpenAI model, then rerun the scan."
        else:
            block = "Configure an HR-approved evaluation provider and its credentials."
        if contract:
            from jobinja.daily import run_daily
            return run_daily(
                data_dir, contract, app.config["BROWSER_STATE"], provider, app.config["HR_SHARE"],
                employer_id=app.config["EMPLOYER_ID"], legacy_employer_id=app.config["LEGACY_EMPLOYER_ID"],
                resume=resume, evaluation_block=block,
            )
        seen = set()
        share = app.config["HR_SHARE"]
        collect_and_report(
            load_bundle(Path(manifest), employer_id=app.config["EMPLOYER_ID"]),
            store=store, resume_root=resume_root, report_path=report_path,
            provider=provider, evaluation_block=block, hr_share=Path(share) if share else None, seen=seen,
        )
        return summarize_scan(store.records(), resume_root, seen)

    def find_record(application_id: str) -> ApplicationRecord:
        for record in store.records():
            if _application_id(record) == application_id:
                return record
        abort(404, "Application not found.")

    @app.before_request
    def authorize():
        if not request.path.startswith("/api/"):
            return None
        if not compare_digest(request.headers.get("Authorization", "").encode(), expected):
            response = jsonify(error="Bearer authentication required.")
            response.headers["WWW-Authenticate"] = "Bearer"
            return response, 401
        return None

    @app.after_request
    def protect_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        response = error.get_response()
        response.set_data(app.json.dumps({"error": error.description}))
        response.mimetype = "application/json"
        return response

    @app.errorhandler(InvalidStore)
    @app.errorhandler(OSError)
    def storage_error(error):
        return jsonify(error="Application data is temporarily unavailable."), 503

    @app.get("/")
    def dashboard_page():
        return render_template("dashboard.html")

    @app.get("/favicon.ico")
    def icon_probe():
        return "", 204

    @app.get("/api/dashboard")
    def dashboard():
        records = store.records()
        scores = [item.current_evaluation.score for item in records if item.current_evaluation]
        statuses = Counter(item.status for item in records)
        return jsonify(
            total_applications=len(records),
            analyzed_applications=len(scores),
            new_applications=statuses["discovered"] + statuses["downloaded"],
            pending_applications=sum(item.current_evaluation is None for item in records),
            average_score=round(mean(scores), 2) if scores else None,
            statuses=dict(statuses),
        )

    @app.get("/api/applications")
    def applications():
        query = request.args.get("q", "").strip().casefold()
        job_id = request.args.get("job_id")
        job_title = request.args.get("job_title", "").strip().casefold()
        status = request.args.get("status")
        order = request.args.get("sort")
        if order not in (None, "score_asc", "score_desc"):
            abort(400, "Use score_asc or score_desc to sort by score.")
        items = [
            _summary(
                record, resume_available=resolve_archived_resume(resume_root, record.resume_path) is not None
            )
            for record in store.records()
            if query in record.application.candidate_name.casefold()
            and (job_id is None or record.application.job_id == job_id)
            and job_title in record.application.job_title.casefold()
            and (status is None or record.status == status)
        ]
        if order:
            scored = [item for item in items if item["score"] is not None]
            scored.sort(key=lambda item: item["score"], reverse=order == "score_desc")
            items = scored + [item for item in items if item["score"] is None]
        return jsonify(applications=items, total=len(items))

    @app.get("/api/applications/<application_id>")
    def application_details(application_id):
        record = find_record(application_id)
        path = resolve_archived_resume(resume_root, record.resume_path)
        resume_metadata = None
        if path is not None:
            try:
                saved = path.stat()
            except FileNotFoundError:
                path = None
            else:
                resume_metadata = {
                    "file_type": path.suffix[1:].upper(),
                    "size_bytes": saved.st_size,
                    "archived_at": datetime.fromtimestamp(saved.st_mtime, UTC).isoformat(),
                }
        issue = record.review_issue
        evaluation = record.current_evaluation
        return jsonify(
            **_summary(record, resume_available=path is not None),
            employer_id=record.application.employer_id,
            source_application_id=record.application.application_id,
            resume_metadata=resume_metadata,
            job_description=record.application.job_description,
            evaluation=evaluation.model_dump(mode="json", exclude={"application_key", "rubric_fingerprint"})
            if evaluation else None,
            evaluation_reason=record.evaluation_reason,
            intake_methods=record.intake_methods,
            issue=issue.model_dump() if issue else None,
            resume_url=url_for("download_resume", application_id=application_id)
            if path is not None else None,
        )

    @app.post("/api/scan")
    def start_scan():
        if scan is None and not manifest and not contract:
            abort(503, "Configure a manifest or an approved employer browser contract before starting a scan.")
        try:
            run, started = runs.start(
                scan if scan is not None else process_scan,
                resume=None if scan is not None else lambda: process_scan(resume=True),
            )
        except RunInProgress:
            abort(503, "A scan is starting. Check scan status before retrying.")
        response = jsonify(run)
        response.headers["Location"] = url_for("scan_status", run_id=run["run_id"])
        return response, 202 if started else (503 if run["status"] == "failed" else 409)

    @app.get("/api/scan/status")
    def scan_status():
        run_id = request.args.get("run_id")
        run = runs.get(run_id)
        if run is None:
            if run_id is not None:
                abort(404, "Scan run not found.")
            return jsonify(status="idle")
        return jsonify(run)

    @app.get("/api/export")
    def download_export():
        if report_path.is_symlink() or not report_path.is_file():
            abort(404, "Report not available.")
        try:
            return send_file(report_path, as_attachment=True, conditional=False)
        except FileNotFoundError:
            abort(404, "Report not available.")

    @app.get("/api/resumes/<application_id>")
    def download_resume(application_id):
        record = find_record(application_id)
        path = resolve_archived_resume(resume_root, record.resume_path)
        if path is None:
            abort(404, "Resume not available.")
        try:
            return send_file(path, as_attachment=True, conditional=False)
        except FileNotFoundError:
            abort(404, "Resume not available.")

    return app
