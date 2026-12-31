"""Protected Flask API for applications, reports, and collection runs."""

from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
import hashlib
import base64
import binascii
from io import BytesIO
from hmac import compare_digest
import json
import os
import re
import subprocess
import sys
import tempfile
from threading import Lock
import pymupdf
from pathlib import Path
from statistics import mean

from flask import Flask, abort, jsonify, render_template, request, send_file, url_for

try:
    from openai import OpenAIError
except ImportError:  # OpenAI is optional for local demo mode.
    class OpenAIError(Exception):
        pass
from werkzeug.exceptions import HTTPException

from jobinja.postings import Catalog, identity
from jobinja import operations
from jobinja.provenance import deployment_identity
from jobinja.hr import register_hr, Revisions
from jobinja.workbench import register_workbench, approval_state, approved_postings
from jobinja.collection import collect_and_report
from jobinja.employer_collection import collect_received_resume
from jobinja.application_query import SORT_ORDERS, sort_application_records
from jobinja.evaluation import (EvaluationError, JobRubric, load_rubric_approvals, rubric_approval_reason)
from jobinja.evaluation_access import saved_evaluation_block_reason
from jobinja.gemini import CachedEvaluationProvider, GeminiProvider
from jobinja.health import (
    backup_destination_status, browser_contract_status, browser_runtime_status,
    employer_session_status, hr_rubric_status, n8n_status,
)
from jobinja.jobinja_export import ExportBundle, load_bundle
from jobinja.resume import MAX_RESUME_BYTES, archived_resume_digest, resolve_archived_resume, validate_pdf_document, validate_docx_archive
from jobinja.private_directory import directory_accessible, private_directory
from jobinja.reporting import export_report
from jobinja.publication import publish, publication_destination
from jobinja.scans import ScanOutcome, ScanRuns, summarize_scan
from jobinja.storage import (
    ApplicationRecord, InvalidStore, JsonApplicationStore, JsonWorkflowStore,
    ReviewStage, RunInProgress, WorkflowEntry, WorkflowConflict,
)


def _application_id(record: ApplicationRecord) -> str:
    return hashlib.sha256(json.dumps(record.application.key).encode()).hexdigest()


def _summary(record: ApplicationRecord, *, resume_available: bool, workflow=None) -> dict:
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
        "review_stage": workflow.stage.value if workflow else ReviewStage.NEW.value,
        "workflow_updated_at": workflow.updated_at.isoformat() if workflow and workflow.updated_at else None,
    }


def create_app(
    config: dict | None = None,
    *,
    store: JsonApplicationStore | None = None,
    scan: Callable[[], int] | None = None,
) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(
        HR_APPROVAL_TOKEN=os.getenv("JOBINJA_HR_APPROVAL_TOKEN"),
        API_TOKEN=os.getenv("JOBINJA_API_TOKEN"),
        DEMO_MODE=False,
        DATA_DIR=os.getenv("JOBINJA_DATA_DIR", "data/jobinja"),
        SCAN_STORE_NAME=os.getenv("JOBINJA_SCAN_STORE_NAME", "scans.json"),
        WORKFLOW_STORE_NAME=os.getenv("JOBINJA_WORKFLOW_STORE_NAME", "workflow.json"),
        EMPLOYER_CONTRACT=os.getenv("JOBINJA_EMPLOYER_CONTRACT"),
        BROWSER_STATE=os.getenv("JOBINJA_BROWSER_STATE"),
        HR_SHARE=os.getenv("JOBINJA_HR_SHARE"),
        MANIFEST=os.getenv("JOBINJA_MANIFEST"),
        EMPLOYER_ID=os.getenv("JOBINJA_EMPLOYER_ID"),
        LEGACY_EMPLOYER_ID=os.getenv("JOBINJA_LEGACY_EMPLOYER_ID"),
        GEMINI_MODEL=os.getenv("JOBINJA_GEMINI_MODEL"),
        GEMINI_CACHE_MAX_ENTRIES=os.getenv("JOBINJA_GEMINI_CACHE_MAX_ENTRIES", "1000"),
        OPENAI_MODEL=os.getenv("JOBINJA_OPENAI_MODEL"),
        BROWSER_AI_AUTHORIZED=os.getenv("JOBINJA_BROWSER_AI_AUTHORIZED") == "1",
        RUBRIC_APPROVALS=os.getenv("JOBINJA_RUBRIC_APPROVALS"),
    )
    if config:
        app.config.update(config)

    if app.config["DEMO_MODE"]:
        app.config["GEMINI_CACHE_MAX_ENTRIES"] = 1000
    else:
        raw_limit = app.config["GEMINI_CACHE_MAX_ENTRIES"]
        try:
            if type(raw_limit) not in (str, int) or int(raw_limit) < 0:
                raise ValueError
            app.config["GEMINI_CACHE_MAX_ENTRIES"] = int(raw_limit)
        except ValueError:
            raise RuntimeError("JOBINJA_GEMINI_CACHE_MAX_ENTRIES must be a nonnegative integer.") from None

    token = app.config["API_TOKEN"]
    if not app.config["DEMO_MODE"] and (not isinstance(token, str) or not token.strip()):
        raise RuntimeError("Set JOBINJA_API_TOKEN before starting the API.")
    expected = f"Bearer {token}".encode() if isinstance(token, str) and token.strip() else None

    configured_data_dir = Path(app.config["DATA_DIR"])
    try:
        data_dir = private_directory(configured_data_dir)
    except ValueError:
        raise RuntimeError("JOBINJA_DATA_DIR must be a private per-user directory without redirected path components.") from None
    if store is None:
        store = JsonApplicationStore(data_dir / "applications.json",
                                     legacy_employer_id=app.config["LEGACY_EMPLOYER_ID"])
    if not app.config["DEMO_MODE"] and any((data_dir / name).exists() for name in (
            "demo-applications.json", "demo-jobs.json", "demo-workflow.json", "demo-scans.json")):
        raise RuntimeError("Choose a data directory outside Demo Mode.")
    revisions = Revisions(data_dir / "rubric-revisions.json")
    catalog = Catalog(data_dir / ("demo-jobs.json" if app.config["DEMO_MODE"] else "jobs.json"))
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
    # A configured employer instance cannot silently reuse another employer's private store.
    if not app.config["DEMO_MODE"] and not app.config["EMPLOYER_ID"] and (contract or manifest):
        try:
            source = Path(contract or manifest)
            if not source.is_symlink() and not source.is_junction():
                identifier = json.loads(source.read_text(encoding="utf-8")).get("employer_id")
                if isinstance(identifier, str) and identifier.strip():
                    app.config["EMPLOYER_ID"] = identifier.strip()
        except (OSError, ValueError, AttributeError):
            pass  # The intake worker reports missing or invalid source configuration.

    def scoped_records():
        records = store.records()
        if app.config["DEMO_MODE"] and any(
            r.application.source != "fixture" or set(r.sources) != {"fixture"}
            or (r.evaluation is not None and r.evaluation.provider != "fixture") for r in records
        ):
            raise InvalidStore("Demo Mode refuses non-fixture application data.")
        scope = app.config["EMPLOYER_ID"] if not app.config["DEMO_MODE"] else None
        if scope and any((r.application.key[0].startswith("jobinja:")
                          and r.application.key[0] != f"jobinja:{scope}")
                         or (r.application.source == "manual" and r.application.employer_id
                             and r.application.employer_id != scope) for r in records):
            raise InvalidStore("Use a separate private data directory for each configured employer.")
        return records

    if app.config["DEMO_MODE"]:
        # Direct factory callers must not make authenticated data public or
        # accidentally use an actual employer manifest/provider in demo mode.
        scoped_records()
        if any(app.config.get(k) for k in ("MANIFEST", "EMPLOYER_CONTRACT", "BROWSER_STATE",
                                          "HR_SHARE", "GEMINI_MODEL", "OPENAI_MODEL")):
            raise RuntimeError("Demo Mode requires isolated synthetic configuration.")

    reserved = {"rubric-revisions.json", "jobs.json", "demo-jobs.json", "applications.json", "demo-applications.json"}
    if not app.config["DEMO_MODE"]:
        reserved.update({"demo-scans.json", "demo-workflow.json"})
    scan_store_name = app.config["SCAN_STORE_NAME"]
    workflow_store_name = app.config["WORKFLOW_STORE_NAME"]
    for name in (scan_store_name, workflow_store_name):
        if (not isinstance(name, str) or name.casefold() in reserved
                or not re.fullmatch(r'[^/\\:<>"|?*\x00-\x1f]+\.json', name)
                or re.match(r'(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9]) *\.', name)):
            raise RuntimeError("Unsafe or reserved store filename. Use a local JSON filename.")
    if workflow_store_name.casefold() == scan_store_name.casefold():
        raise RuntimeError("Scan and workflow store filenames must be distinct.")
    runs = ScanRuns(
        data_dir / scan_store_name, source="demo" if app.config["DEMO_MODE"] else "real",
    )
    workflow_store = JsonWorkflowStore(data_dir / workflow_store_name)
    # Validate mode isolation and recover any orphaned worker before serving requests.
    runs.history(limit=1)

    def evaluation_provider(block):
        """Use one provider initialization path for browser scans and received originals."""
        if block is not None:
            return None, block
        if gemini:
            try:
                provider = GeminiProvider(gemini)
                if all(hasattr(provider, name) for name in ("name", "model", "assess")):
                    provider = CachedEvaluationProvider(
                        provider, data_dir / "gemini-evaluation-cache.sqlite3",
                        max_entries=app.config["GEMINI_CACHE_MAX_ENTRIES"],
                    )
                return provider, None
            except EvaluationError:
                return None, "Configure GEMINI_API_KEY and the HR-approved Gemini model, then rerun the scan."
        if model:
            try:
                from jobinja.openai_provider import OpenAIEvaluationProvider
                return OpenAIEvaluationProvider(model), None
            except ImportError:
                return None, "Install the pinned OpenAI SDK and configure the approved model before evaluation."
            except (OpenAIError, EvaluationError):
                return None, "Configure OPENAI_API_KEY and the approved OpenAI model, then rerun the scan."
        return None, "Configure an HR-approved evaluation provider and its credentials."

    def process_scan(*, resume: bool = False) -> ScanOutcome:
        scoped_records()
        provider = None
        block = None
        bundle_items = None
        approved_set = None
        selected_provider = "gemini" if gemini else "openai" if model else None
        selected_model = gemini or model

        if contract and not app.config["BROWSER_AI_AUTHORIZED"]:
            block = "External evaluation of employer CVs awaits explicit HR authorization."
        elif selected_provider is None:
            block = "Configure an HR-approved evaluation provider and its credentials."
        else:
            try:
                approvals = load_rubric_approvals(app.config["RUBRIC_APPROVALS"])
                approval_employer_id = app.config["EMPLOYER_ID"]
                if contract:
                    contract_path = Path(contract)
                    if contract_path.is_symlink() or contract_path.is_junction() or not contract_path.is_file():
                        raise EvaluationError("The employer contract is missing or redirected.")
                    contract_document = json.loads(contract_path.read_text(encoding="utf-8"))
                    contract_employer_id = contract_document.get("employer_id")
                    if approval_employer_id and contract_employer_id and approval_employer_id != contract_employer_id:
                        block = "The employer contract identity differs from the configured account."
                    approval_employer_id = contract_employer_id or approval_employer_id
                    navigation = contract_document.get("navigation") or {}
                    rubric_rows = navigation.get("rubrics") or {}
                    rubrics = tuple(JobRubric.model_validate(row) for row in rubric_rows.values())
                else:
                    manifest_path = Path(manifest)
                    if manifest_path.is_symlink() or manifest_path.is_junction() or not manifest_path.is_file():
                        raise EvaluationError("The application manifest is missing or redirected.")
                    bundle = ExportBundle.model_validate_json(manifest_path.read_text(encoding="utf-8"))
                    if (approval_employer_id and bundle.employer_id
                            and approval_employer_id != bundle.employer_id):
                        block = "The manifest employer identity differs from the configured account."
                    approval_employer_id = bundle.employer_id or approval_employer_id
                    bundle_items = load_bundle(manifest_path, employer_id=approval_employer_id)
                    rubrics = tuple(item.rubric for item in bundle_items if item.rubric is not None)
                if block is None:
                    approved_set = revisions.apply(approval_employer_id, {r.job_id:r for r in rubrics})
                    if bundle_items is not None:
                        bundle_items = tuple(replace(item, rubric=approved_set.get(item.application.job_id))
                                             if item.rubric else item for item in bundle_items)
                    block = rubric_approval_reason(
                        tuple(approved_set.values()), employer_id=approval_employer_id,
                        provider=selected_provider, model=selected_model, approvals=approvals,
                    )
            except EvaluationError as error:
                block = str(error)
            except (OSError, ValueError, TypeError, AttributeError):
                # Contract and approval parsing failures must never fall through to external evaluation.
                block = "The configured rubric or approval registry could not be validated. Evaluation remains blocked."

        provider, block = evaluation_provider(block)

        if contract:
            from jobinja.daily import run_daily
            return run_daily(
                data_dir, contract, app.config["BROWSER_STATE"], provider, app.config["HR_SHARE"],
                employer_id=app.config["EMPLOYER_ID"], legacy_employer_id=app.config["LEGACY_EMPLOYER_ID"],
                resume=resume, evaluation_block=block, rubric_snapshot=approved_set,
                report_records=approved_records, evaluation_authorizer=authorize_evaluation,
            )
        if bundle_items is None:
            bundle_items = load_bundle(Path(manifest), employer_id=app.config["EMPLOYER_ID"])
        seen = set()
        share = app.config["HR_SHARE"]
        collect_and_report(
            bundle_items, store=store, resume_root=resume_root, report_path=report_path,
            provider=provider, evaluation_block=block, hr_share=Path(share) if share else None, seen=seen,
            report_records=approved_records, evaluation_authorizer=authorize_evaluation,
        )
        return summarize_scan(approved_records(), resume_root, seen)

    def find_record(application_id: str) -> ApplicationRecord:
        for record in scoped_records():
            if _application_id(record) == application_id:
                return record
        abort(404, "Application not found.")


    def configured_rubric_context() -> tuple[dict[str, JobRubric], str | None]:
        """Load current job rubrics and employer scope without touching CV files."""
        result: dict[str, JobRubric] = {}
        employer_id = app.config["EMPLOYER_ID"]
        try:
            if contract:
                contract_path = Path(contract)
                if contract_path.is_symlink() or contract_path.is_junction() or not contract_path.is_file():
                    return {}, employer_id
                document = json.loads(contract_path.read_text(encoding="utf-8"))
                contract_employer_id = document.get("employer_id")
                if employer_id and contract_employer_id and employer_id != contract_employer_id:
                    return {}, employer_id
                employer_id = employer_id or contract_employer_id
                rows = (document.get("navigation") or {}).get("rubrics") or {}
                for row in rows.values():
                    rubric = JobRubric.model_validate(row)
                    result[rubric.job_id] = rubric
            elif manifest:
                manifest_path = Path(manifest)
                if manifest_path.is_symlink() or manifest_path.is_junction() or not manifest_path.is_file():
                    return {}, employer_id
                bundle = ExportBundle.model_validate_json(manifest_path.read_text(encoding="utf-8"))
                if bundle.employer_id and employer_id and bundle.employer_id != employer_id:
                    return {}, employer_id
                employer_id = employer_id or bundle.employer_id
                for posting in bundle.postings:
                    if posting.rubric is not None:
                        result[posting.rubric.job_id] = posting.rubric
        except Exception:
            return {}, employer_id
        # Local posting rubrics are explicitly bound to a configured employer, never inferred
        # from a Jobinja application or an unauthenticated posting edit.
        for row in catalog.read().values():
            if row.get("rubric") and row.get("rubric_employer") == employer_id and employer_id:
                rubric = JobRubric.model_validate(row["rubric"])
                if rubric.job_id in result:
                    return {}, employer_id  # A conflicting identity must remain blocked.
                result[rubric.job_id] = rubric
        return revisions.apply(employer_id, result), employer_id

    def authorize_evaluation(record, rubric, provider):
        """Revalidate the complete current binding at each provider boundary."""
        if app.config["DEMO_MODE"]:
            return "External evaluation is disabled in Demo Mode."
        application = record.application
        if (contract or record.requires_external_authorization) and not app.config["BROWSER_AI_AUTHORIZED"]:
            return "External evaluation of CVs awaits explicit HR authorization."
        selected = ("gemini" if gemini else "openai" if model else None, gemini or model)
        if (provider.name, provider.model) != selected:
            return "The actual evaluation provider/model does not match the approved configuration."
        try:
            rubrics, employer = configured_rubric_context()
            current = rubrics.get(application.job_id)
            if not employer or employer != application.employer_id or current != rubric:
                return "The employer or posting rubric changed; evaluation remains blocked."
            return rubric_approval_reason((current,), employer_id=employer, provider=provider.name,
                model=provider.model, approvals=load_rubric_approvals(app.config["RUBRIC_APPROVALS"]))
        except (EvaluationError, InvalidStore, OSError, ValueError):
            return "The current HR rubric or approval registry is invalid; evaluation remains blocked."

    def effective_record(
        record: ApplicationRecord, *, rubrics: dict[str, JobRubric] | None = None,
        approvals: dict | None = None, active_employer_id: str | None = None,
        approval_registry_error: bool = False,
    ) -> ApplicationRecord:
        """Hide saved scores unless their exact current approval remains valid."""
        if app.config["DEMO_MODE"] or record.evaluation is None or record.migration_conflict:
            return record
        if rubrics is None:
            current_rubrics, configured_employer = configured_rubric_context()
        else:
            current_rubrics = rubrics
            configured_employer = active_employer_id or app.config["EMPLOYER_ID"]
        current_approvals = approvals
        if current_approvals is None:
            try:
                current_approvals = load_rubric_approvals(app.config["RUBRIC_APPROVALS"])
                registry_error = False
            except EvaluationError:
                current_approvals = {}
                registry_error = True
        else:
            registry_error = approval_registry_error
        reason = saved_evaluation_block_reason(
            record, rubrics=current_rubrics, approvals=current_approvals,
            active_provider="gemini" if gemini else "openai" if model else None,
            active_model=gemini or model, active_employer_id=configured_employer,
            approval_registry_error=registry_error,
        )
        if (contract or record.requires_external_authorization) and not app.config["BROWSER_AI_AUTHORIZED"]:
            reason = "External evaluation of employer CVs awaits explicit HR authorization."
        if reason != record.evaluation_blocked_reason:
            return record.model_copy(update={"evaluation_blocked_reason": reason})
        return record

    def effective_records():
        rows = catalog.read()
        return tuple(catalog.display(r, rows) for r in approved_records())

    def approved_records() -> tuple[ApplicationRecord, ...]:
        records = scoped_records()
        if app.config["DEMO_MODE"] or not any(record.evaluation for record in records):
            return records
        rubrics, configured_employer = configured_rubric_context()
        try:
            approvals = load_rubric_approvals(app.config["RUBRIC_APPROVALS"])
            registry_error = False
        except EvaluationError:
            approvals = {}
            registry_error = True
        return tuple(effective_record(
            record, rubrics=rubrics, approvals=approvals,
            active_employer_id=configured_employer, approval_registry_error=registry_error,
        ) for record in records)

    def application_summary(
        record: ApplicationRecord, *, resume_available: bool,
        workflow_entries: dict[str, WorkflowEntry] | None = None,
    ) -> dict:
        entries = workflow_store.entries() if workflow_entries is None else workflow_entries
        return _summary(
            record, resume_available=resume_available,
            workflow=entries.get(_application_id(record), WorkflowEntry()),
        )

    def rubric_status_rows() -> list[dict]:
        if app.config["DEMO_MODE"]:
            return [{
                "job_id": job_id, "employer_id": "synthetic-employer",
                "version": "demo-1",
                "fingerprint": hashlib.sha256(f"jobinja-demo:{job_id}:demo-1".encode()).hexdigest(),
                "description": f"Rubric ساختگی برای موقعیت {title}",
                "criteria": [{"id": f"{job_id}-experience", "requirement": title, "weight": 100}],
                "provider": "fixture", "model": "offline-demo",
                "approval_status": "not_used_in_demo",
                "approval_reason": "این Rubric فقط برای نمایش است و تأیید واقعی HR محسوب نمی‌شود.",
                "approved_by": None, "approved_at": None, "expires_at": None, "revoked_at": None,
            } for job_id, title in (
                ("reporting", "کارشناس گزارش‌گیری"), ("data", "کارشناس داده")
            )]
        rubrics, configured_employer = configured_rubric_context()
        provider_name = "gemini" if gemini else "openai" if model else None
        selected_model = gemini or model
        try:
            approvals = load_rubric_approvals(app.config["RUBRIC_APPROVALS"])
        except EvaluationError:
            approvals = {}
            registry_error = True
        else:
            registry_error = False
        rows = []
        for rubric in rubrics.values():
            reason = ("The HR approval registry is invalid." if registry_error else
                      "No evaluation provider/model is configured." if not provider_name else
                      rubric_approval_reason(
                          (rubric,), employer_id=configured_employer, provider=provider_name,
                          model=selected_model, approvals=approvals,
                      ))
            approval = approvals.get((configured_employer, rubric.job_id, rubric.version,
                                      rubric.fingerprint, provider_name, selected_model)) if (
                                          provider_name and configured_employer
                                      ) else None
            rows.append({
                "job_id": rubric.job_id, "employer_id": configured_employer, "version": rubric.version,
                "fingerprint": rubric.fingerprint, "description": rubric.description,
                "criteria": [item.model_dump() for item in rubric.criteria],
                "provider": provider_name, "model": selected_model,
                "can_manage": bool(configured_employer and provider_name and app.config.get("HR_APPROVAL_TOKEN")
                    and app.config["RUBRIC_APPROVALS"] and app.config["HR_APPROVAL_TOKEN"] != token),
                "approval_status": "approved" if reason is None else "blocked",
                "approval_reason": reason,
                "approved_by": approval.approved_by if approval else None,
                "approved_at": approval.approved_at.isoformat() if approval else None,
                "expires_at": approval.expires_at.isoformat() if approval and approval.expires_at else None,
                "revoked_at": approval.revoked_at.isoformat() if approval and approval.revoked_at else None,
            })
        return rows

    @app.errorhandler(RunInProgress)
    def busy(error):
        return jsonify(error="درخواست دیگری در حال ذخیره است"), 409

    @app.before_request
    def authorize():
        if not request.path.startswith("/api/"):
            return None
        if app.config["DEMO_MODE"]:
            if request.remote_addr in {"127.0.0.1", "::1"}:
                return None
            return jsonify(error="Demo Mode is available only through the local loopback interface."), 403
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
        return render_template("dashboard.html", demo_mode=bool(app.config["DEMO_MODE"]))

    @app.get("/favicon.ico")
    def icon_probe():
        return "", 204

    @app.get("/healthz")
    def liveness():
        return jsonify(status="alive")

    @app.get("/api/system/provenance")
    def system_provenance():
        return jsonify(deployment_identity(demo=bool(app.config["DEMO_MODE"])))

    @app.get("/api/readiness")
    def readiness():
        # Optional external integrations never determine basic application liveness.
        scoped_records()
        catalog.read()
        workflow_store.entries()
        runs.validate_snapshot()
        revisions.read()
        ready = (directory_accessible(data_dir) and not resume_root.is_symlink()
                 and not resume_root.is_junction()
                 and (not resume_root.exists() or directory_accessible(resume_root)))
        return jsonify(status="ready" if ready else "unavailable"), 200 if ready else 503

    @app.get("/api/dashboard")
    def dashboard():
        records = effective_records()
        workflow_entries = workflow_store.entries()
        review_stages = {stage.value: 0 for stage in ReviewStage}
        for record in records:
            workflow = workflow_entries.get(_application_id(record), WorkflowEntry())
            review_stages[workflow.stage.value] += 1
        scores = [item.current_evaluation.score for item in records if item.current_evaluation]
        statuses = Counter(item.status for item in records)
        return jsonify(
            posting_count=len(catalog.listing(records)),
            total_applications=len(records),
            analyzed_applications=len(scores),
            new_applications=statuses["discovered"] + statuses["downloaded"],
            pending_applications=sum(item.current_evaluation is None for item in records),
            average_score=round(mean(scores), 2) if scores else None,
            statuses=dict(statuses),
            review_stages=review_stages,
        )

    @app.get("/api/applications")
    def applications():
        query = request.args.get("q", "").strip().casefold()
        posting = request.args.get("posting_key")
        job_id = request.args.get("job_id")
        job_title = request.args.get("job_title", "").strip().casefold()
        status = request.args.get("status")
        review_stage = request.args.get("review_stage")
        if review_stage is not None and review_stage not in {stage.value for stage in ReviewStage}:
            abort(400, "Unsupported recruitment review stage.")
        order = request.args.get("sort") or "date_desc"
        if order not in SORT_ORDERS:
            abort(400, "Use date_asc, date_desc, score_asc, or score_desc to sort applications.")
        try:
            limit = int(request.args.get("limit", "50"))
            offset = int(request.args.get("offset", "0"))
        except ValueError:
            abort(400, "Use integer limit and offset values.")
        if not 1 <= limit <= 100 or offset < 0:
            abort(400, "Limit must be 1–100 and offset must be non-negative.")
        records = effective_records()
        workflow_entries = workflow_store.entries()
        filtered = [
            record for record in records
            if query in record.application.candidate_name.casefold()
            and (not posting or identity(record) == posting)
            and (job_id is None or record.application.job_id == job_id)
            and job_title in record.application.job_title.casefold()
            and (status is None or record.status == status)
            and (review_stage is None or workflow_entries.get(
                _application_id(record), WorkflowEntry(),
            ).stage.value == review_stage)
        ]
        filtered = list(sort_application_records(filtered, order))
        total = len(filtered)
        page_records = filtered[offset:offset + limit]
        items = [
            application_summary(
                record, resume_available=resolve_archived_resume(resume_root, record.resume_path) is not None,
                workflow_entries=workflow_entries,
            )
            for record in page_records
        ]
        job_titles = sorted({record.application.job_title for record in records}, key=str.casefold)
        choices = {identity(r): r.application.job_title for r in records}
        return jsonify(posting_choices=choices, applications=items, total=total, limit=limit, offset=offset,
                       has_more=offset + len(items) < total, job_titles=job_titles)

    @app.get("/api/applications/<application_id>")
    def application_details(application_id):
        record = catalog.display(effective_record(find_record(application_id)), catalog.read())
        workflow = workflow_store.get(application_id)
        path = resolve_archived_resume(resume_root, record.resume_path)
        resume_metadata = None
        if path is not None:
            try:
                saved = path.stat()
            except FileNotFoundError:
                path = None
            else:
                resume_metadata = {
                    "filename": Path(record.resume_path).name,
                    "file_type": path.suffix[1:].upper(),
                    "size_bytes": saved.st_size,
                    "archived_at": datetime.fromtimestamp(saved.st_mtime, UTC).isoformat(),
                }
                if path.suffix.lower() == ".pdf":
                    resume_metadata["page_count"] = None
                    try:
                        if saved.st_size <= MAX_RESUME_BYTES:
                            with pymupdf.open(path) as document:
                                validate_pdf_document(document)
                                resume_metadata["page_count"] = document.page_count
                    except (ValueError, RuntimeError, OSError):
                        resume_metadata["page_count"] = None
        issue = record.review_issue
        evaluation = record.current_evaluation
        local_job = catalog.read().get(identity(record))
        retry_available = bool(not app.config["DEMO_MODE"] and path is not None
            and record.application.source == "manual" and local_job and not local_job["archived"]
            and not record.evaluation and not record.migration_conflict and not record.resume_conflict)
        return jsonify(
            **application_summary(record, resume_available=path is not None,
                                  workflow_entries={application_id: workflow}),
            workflow_note=workflow.note,
            workflow_revision=workflow.revision,
            workflow_history=[step.model_dump(mode="json") for step in reversed(workflow.history)],
            employer_id=record.application.employer_id,
            source_application_id=record.application.application_id,
            resume_metadata=resume_metadata,
            extracted_characters=len(record.extracted_text or ""),
            retry_available=retry_available,
            job_description=record.application.job_description,
            evaluation=evaluation.model_dump(mode="json", exclude={"application_key", "rubric_fingerprint"})
            if evaluation else None,
            strengths=[item.model_dump(mode="json") for item in evaluation.strengths] if evaluation else [],
            weaknesses=[item.model_dump(mode="json") for item in evaluation.weaknesses] if evaluation else [],
            evaluation_reason=record.evaluation_reason,
            rubric_approval=next((row for row in rubric_status_rows()
                                  if row["job_id"] == record.application.job_id and (app.config["DEMO_MODE"] or row["employer_id"] == record.application.employer_id)), None),
            intake_methods=record.intake_methods,
            issue=issue.model_dump() if issue else None,
            resume_url=url_for("download_resume", application_id=application_id)
            if path is not None else None,
        )

    catalog.register(app, store, scoped_records)
    register_hr(app, catalog, store, resume_root, report_path, effective_records, rubric_status_rows, revisions, runs,
                configured_rubric_context, evaluation_provider, scoped_records, authorize_evaluation)
    register_workbench(app, workflow_store, effective_records, find_record, effective_record,
                       _application_id, rubric_status_rows, resume_root)

    @app.get("/api/pipeline")
    def recruitment_pipeline():
        records = effective_records()
        workflow_entries = workflow_store.entries()
        grouped: dict[ReviewStage, list[dict]] = {stage: [] for stage in ReviewStage}
        for record in records:
            application_id = _application_id(record)
            workflow = workflow_entries.get(application_id, WorkflowEntry())
            grouped[workflow.stage].append(application_summary(
                record,
                resume_available=resolve_archived_resume(resume_root, record.resume_path) is not None,
                workflow_entries=workflow_entries,
            ))
        stages = [{
            "stage": stage.value,
            "count": len(grouped[stage]),
            "applications": grouped[stage],
        } for stage in ReviewStage]
        return jsonify(stages=stages, total=len(records))

    @app.patch("/api/applications/<application_id>/workflow")
    def update_application_workflow(application_id):
        record = find_record(application_id)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or set(payload) - {"stage", "note", "revision", "reopen"} or "stage" not in payload:
            abort(400, "Provide a recruitment stage and an optional note.")
        if payload.get("note") is not None and not isinstance(payload.get("note"), str):
            abort(400, "Workflow note must be text.")
        try:
            visible = effective_record(record)
            entry = workflow_store.update(application_id, payload["stage"], payload.get("note"),
                expected_revision=payload.get("revision"), posting_id=identity(record),
                actor_scope="demo" if app.config["DEMO_MODE"] else "workspace",
                evaluation_state="demo" if app.config["DEMO_MODE"] else visible.evaluation_status,
                approval_state=approval_state(app,visible,approved_postings(rubric_status_rows)),
                reopen=payload.get("reopen", False), preserve_note="note" not in payload)
        except ValueError as error:
            abort(400, str(error))
        except (WorkflowConflict, RunInProgress):
            abort(409, "Review changed; refresh before saving.")
        return jsonify(
            application_id=_application_id(record),
            stage=entry.stage.value,
            updated_at=entry.updated_at.isoformat() if entry.updated_at else None,
            note=entry.note, revision=entry.revision,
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

    @app.post("/api/employer/intake")
    def receive_employer_resume():
        """Receive the original from a trusted employer downloader, never a public upload."""
        if app.config["DEMO_MODE"]:
            abort(403)
        if not (contract or manifest):
            abort(503, "Configure an employer posting scope first.")
        # The portable webhook uses bounded JSON, while original browser handoffs
        # retain their existing multipart contract. Both enter the same worker.
        request.max_content_length = 21 * 1024 * 1024
        from jobinja.storage import Application
        from pydantic import ValidationError

        keys = ("employer_id", "job_id", "application_id", "candidate_name", "job_title")
        if request.is_json:
            limit = 8 * 1024 * 1024
            request.max_content_length = 12 * 1024 * 1024
            fields = request.get_json()
            if not isinstance(fields, dict) or set(fields) - {*keys, "applied_at", "filename", "resume_base64"}:
                abort(400, "Invalid intake payload.")
            if any(not isinstance(fields.get(key), str) for key in (*keys, "filename", "resume_base64")):
                abort(400, "Invalid intake fields.")
            if any(not 0 < len(fields[key].strip()) <= 512
                   or re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", fields[key]) for key in keys):
                abort(400, "Invalid intake fields.")
            applied = fields.get("applied_at")
            if applied is not None:
                if (not isinstance(applied, str) or len(applied) > 64
                        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T[^\s]+", applied)):
                    abort(400, "Invalid application date.")
                try:
                    datetime.fromisoformat(applied)
                except ValueError:
                    abort(400, "Invalid application date.")
            encoded = fields["resume_base64"]
            if len(encoded) > 4 * ((limit + 2) // 3):
                abort(413, "Original exceeds the JSON intake limit of 8 MiB.")
            try:
                content = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error):
                abort(400, "Invalid original encoding.")
            if len(content) > limit:
                abort(413, "Original exceeds the JSON intake limit of 8 MiB.")
            if not content or base64.b64encode(content).decode("ascii") != encoded:
                abort(400, "Invalid original encoding.")
            filename = fields["filename"]
            if (not 0 < len(filename) <= 255 or filename != filename.strip()
                    or re.search(r'[\\/<>:"|?*\x00-\x1f\x7f\ud800-\udfff]', filename)
                    or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])",
                                    filename.split(".", 1)[0].rstrip(" "))):
                abort(400, "Invalid original filename.")
        else:
            fields = request.form
            upload = request.files.get("resume")
            if upload is None:
                abort(400, "Provide the original CV.")
            filename = upload.filename or ""
            content = upload.stream.read(20 * 1024 * 1024 + 1)

        employer, posting, applicant, name, title = (fields.get(key, "").strip() for key in keys)
        if not all(0 < len(value) <= 512 for value in (employer, posting, applicant, name, title)):
            abort(400, "Provide employer, posting and application identifiers and names.")
        suffix = Path(filename).suffix.lower()
        if suffix not in {".pdf", ".docx"}:
            abort(400, "Only PDF and DOCX originals are supported.")
        if not content or len(content) > 20 * 1024 * 1024:
            abort(413, "The original CV is empty or exceeds 20 MiB.")

        def scoped_application():
            # Server configuration is authoritative. Never trust a client-supplied rubric or approval.
            configured_employer = app.config["EMPLOYER_ID"]
            if contract:
                from jobinja.browser_agent import BrowserContract
                document = BrowserContract.model_validate_json(Path(contract).read_bytes())
                source_employer = document.employer_id
                navigation = document.navigation
                if navigation is None or posting not in navigation.approved_rubrics:
                    raise ValueError("Posting unavailable.")
                scope = document.approved_applicants
                if scope is not None and applicant not in scope.get(posting, set()):
                    raise ValueError("Application unavailable.")
                description = navigation.job_description(posting)
                original = navigation.rubrics.get(posting)
            else:
                bundle = ExportBundle.model_validate_json(Path(manifest).read_bytes())
                source_employer = bundle.employer_id
                configured_posting = next((p for p in bundle.postings if p.posting_id == posting), None)
                if configured_posting is None:
                    raise ValueError("Posting unavailable.")
                description = configured_posting.job_description
                original = configured_posting.rubric
            if (not (configured_employer or source_employer)
                    or any(value and value != employer for value in (configured_employer, source_employer))):
                raise ValueError("Employer identity differs.")
            rubric = revisions.apply(employer, {posting: original})[posting] if original else None
            application = Application(source="jobinja-employer", employer_id=employer,
                                      job_id=posting, application_id=applicant, candidate_name=name,
                                      job_title=title, job_description=description,
                                      applied_at=requested_applied_at)
            return application, rubric

        try:
            requested_applied_at = fields.get("applied_at") or None
            scoped_application()
        except (ValueError, OSError, ValidationError, InvalidStore):
            abort(403, "The employer, posting or application is outside the configured intake scope.")

        # Reject malformed JSON originals before creating a run or applicant.
        # The worker still applies the existing complete archival/extraction checks.
        if request.is_json:
            # Do not parse a second original while the serialized worker is active.
            with runs.exclusive():
                try:
                    if suffix == ".pdf":
                        if not content.startswith(b"%PDF-") or not content[-1024:].rstrip().endswith(b"%%EOF"):
                            raise ValueError("Invalid PDF envelope")
                        with pymupdf.open(stream=content, filetype="pdf") as document:
                            validate_pdf_document(document)
                    else:
                        validate_docx_archive(BytesIO(content))
                        from docx import Document
                        Document(BytesIO(content))
                except Exception:
                    abort(400, "The original CV failed document validation.")

        def process_received():
            scoped_records()
            application, rubric = scoped_application()
            block = None
            if not app.config["BROWSER_AI_AUTHORIZED"]:
                block = "External evaluation of employer CVs awaits explicit HR authorization."
            elif rubric is None:
                block = "Configure the HR-approved rubric and job description for this posting."
            elif gemini or model:
                try:
                    block = rubric_approval_reason(
                        [rubric], employer_id=employer, provider="gemini" if gemini else "openai",
                        model=gemini or model, approvals=load_rubric_approvals(app.config["RUBRIC_APPROVALS"]),
                    )
                except EvaluationError as error:
                    block = str(error)
            provider, block = evaluation_provider(block)
            seen = set()
            collect_received_resume(
                application, rubric, suffix, content, data_dir=data_dir, provider=provider,
                evaluation_block=block, store=store,
                seen=seen, report_records=approved_records, evaluation_authorizer=authorize_evaluation,
            )
            return summarize_scan(approved_records(), resume_root, seen)

        try:
            run, started = runs.start(process_received)
        except RunInProgress:
            abort(503, "Intake is busy. Retry the original download handoff.")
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
        if report_path.is_symlink() or report_path.is_junction():
            abort(404, "Report not available.")
        safe_records = effective_records()
        if not safe_records:
            abort(404, "Report not available.")
        if request.method == "HEAD":
            return "", 200
        with runs.exclusive():
            safe_records = effective_records()
            if not safe_records:
                abort(404, "Report not available.")
            export_report(safe_records, report_path, resume_root=resume_root)
            if not report_path.is_file():
                abort(404, "Report not available.")
            try:
                return send_file(report_path, as_attachment=True, conditional=False)
            except FileNotFoundError:
                abort(404, "Report not available.")

    @app.get("/api/scans")
    def scan_history():
        try:
            return jsonify(scans=runs.history(limit=50))
        except InvalidStore:
            abort(503, "Scan history is temporarily unavailable.")

    @app.get("/api/scans/<run_id>")
    def scan_details(run_id):
        try:
            run = runs.get(run_id)
        except InvalidStore:
            abort(503, "Scan history is temporarily unavailable.")
        if run is None:
            abort(404, "Scan run not found.")
        return jsonify(run)

    @app.get("/api/evaluations")
    def evaluations():
        records = effective_records()
        workflow_entries = workflow_store.entries()
        return jsonify(evaluations=[{
            **application_summary(record, resume_available=resolve_archived_resume(
                resume_root, record.resume_path) is not None, workflow_entries=workflow_entries),
            "evaluation_reason": record.evaluation_reason,
            "rubric_version": record.current_evaluation.rubric_version if record.current_evaluation else None,
            "provider": record.current_evaluation.provider if record.current_evaluation else None,
            "model": record.current_evaluation.model if record.current_evaluation else None,
        } for record in records])

    @app.get("/api/rubric")
    def rubric_status():
        return jsonify(rubrics=rubric_status_rows())

    @app.get("/api/reports")
    def reports():
        if report_path.is_symlink() or report_path.is_junction():
            return jsonify(reports=[])
        safe_records = effective_records()
        if not safe_records:
            return jsonify(reports=[])
        if not report_path.is_file():
            return jsonify(reports=[])
        saved = report_path.stat()
        return jsonify(reports=[{
            "name": "report.xlsx", "size_bytes": saved.st_size,
            "created_at": datetime.fromtimestamp(saved.st_mtime, UTC).isoformat(),
            "download_url": url_for("download_export"),
        }])

    @app.post("/api/reports/generate")
    def generate_report():
        if report_path.is_symlink() or report_path.is_junction():
            abort(404, "Report destination is unavailable.")
        with runs.exclusive():
            safe_records = effective_records()
            if not safe_records:
                abort(409, "There are no application records to include in a report.")
            export_report(safe_records, report_path, resume_root=resume_root)
            share = app.config["HR_SHARE"] if not app.config["DEMO_MODE"] else None
            if share:
                try:
                    root = publication_destination(data_dir, Path(share), app.config["BROWSER_STATE"])
                    publish(data_dir, root, safe_records)
                except (OSError, ValueError):
                    abort(503, "The private report was generated, but HR share publication failed.")
        return jsonify(status="completed", application_count=len(safe_records), shared=bool(share)), 201

    # New operations surface is independent of the legacy health API. It does
    # not run scans, evaluate CVs, publish reports or acquire business write locks.
    diagnostics_gate = Lock()

    def operating_report():
        def validate_stores():
            scoped_records()
            catalog.read()
            workflow_store.entries()
            revisions.read()
            runs.validate_snapshot()
        return operations.report(
            app.config, data_dir,
            store_paths=(store.path, catalog.path, workflow_store.path,
                         data_dir / scan_store_name, revisions.path),
            validate_stores=validate_stores, rubric_context=configured_rubric_context,
            rubric_rows=rubric_status_rows,
        )

    @app.get("/api/operations")
    def operations_status():
        return jsonify(operating_report())

    @app.get("/api/operations/support")
    def operations_support():
        response = jsonify(operations.support_report(operating_report()))
        response.headers["Content-Disposition"] = 'attachment; filename="jobinja-support.json"'
        return response

    @app.post("/api/operations/probe/<kind>")
    def operations_probe(kind):
        if kind not in {"browser", "demo"}:
            abort(404)
        consent = request.get_json(silent=True)
        if not isinstance(consent, dict) or set(consent) != {"confirm"} or consent["confirm"] is not True:
            abort(400, "Explicit local diagnostic confirmation required.")
        if not diagnostics_gate.acquire(blocking=False):
            return jsonify(error="Diagnostic already running."), 409
        try:
            # Remove live credentials and configuration from the isolated worker.
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("JOBINJA_", "OPENAI_", "GEMINI_"))}
            if kind == "browser":
                for name in ("JOBINJA_CHROMIUM", "JOBINJA_BROWSER_CHANNEL"):
                    if os.getenv(name):
                        env[name] = os.environ[name]
            with tempfile.TemporaryDirectory(prefix="jobinja-ops-worker-") as scratch:
                try:
                    command = [sys.executable, "-m", "jobinja.operations",
                               "--browser-check" if kind == "browser" else "--demo-smoke",
                               "--scratch", scratch]
                    result = subprocess.run(command, env=env, capture_output=True,
                                            timeout=20, check=False)
                    parsed = json.loads(result.stdout)
                    passed = result.returncode == 0 and parsed.get("passed") is True
                    # Reconstruct a completely fixed response; subprocess stdout
                    # and stderr are never returned even if the worker fails.
                    keys = ("pdf", "docx", "persistence", "duplicates", "excel", "history", "isolation", "browser_reporting")
                    checks = {key: parsed.get("checks", {}).get(key) is True for key in keys} if kind == "demo" else {}
                    if kind == "demo":
                        passed &= all(checks.values())
                    reason = "completed" if passed else "failed"
                except subprocess.TimeoutExpired:
                    passed, reason, checks = False, "timeout", {}
                except (OSError, ValueError, TypeError, AttributeError):
                    passed, reason, checks = False, "failed", {}
            return jsonify(passed=bool(passed), reason=reason, checks=checks,
                           checked_at=datetime.now(UTC).isoformat()), 200 if passed else 503
        finally:
            diagnostics_gate.release()

    @app.get("/api/system/health")
    def system_health():
        data_ok = directory_accessible(data_dir)
        resume_exists = resume_root.is_dir() and not resume_root.is_symlink() and not resume_root.is_junction()
        resume_ok = directory_accessible(resume_root) if resume_exists else False
        if app.config["DEMO_MODE"]:
            return jsonify(mode="demo", services={
                "flask": {"status": "available"},
                "storage": {"status": "available" if data_ok else "unavailable"},
                "cv_archive": {"status": "available" if resume_ok else "unavailable" if resume_exists else "not_created"},
                "evaluation_provider": {"status": "not_used_in_demo"},
                "hr_rubric": {"status": "not_used_in_demo"},
                "browser_contract": {"status": "not_used_in_demo"},
                "browser_runtime": {"status": "not_used_in_demo"},
                "employer_session": {"status": "not_used_in_demo"},
                "backup_destination": {"status": "not_used_in_demo"},
                "hr_share": {"status": "not_used_in_demo"},
                "n8n": {"status": "not_used_in_demo"},
            })
        share_status = "not_configured"
        if app.config["HR_SHARE"]:
            try:
                share = publication_destination(data_dir, Path(app.config["HR_SHARE"]), app.config["BROWSER_STATE"])
                share_status = "requires_verification" if directory_accessible(share) else "unavailable"
            except (OSError, ValueError):
                share_status = "unavailable"
        provider_configured = bool((gemini and os.getenv("GEMINI_API_KEY"))
                                   or (model and os.getenv("OPENAI_API_KEY")))
        rubric_status = hr_rubric_status(rubric_status_rows())
        return jsonify(mode="real",
                       services={
                           "flask": {"status": "available"},
                           "storage": {"status": "available" if data_ok else "unavailable"},
                           "cv_archive": {"status": "available" if resume_ok else "unavailable" if resume_exists else "not_created"},
                           "evaluation_provider": {"status": "configured" if provider_configured else "not_configured",
                               "provider": "gemini" if gemini else "openai" if model else None,
                               "model": None},  # Do not echo arbitrary operator-supplied configuration.
                           "hr_rubric": {"status": rubric_status},
                           "browser_contract": {"status": browser_contract_status(contract)},
                           "browser_runtime": {"status": browser_runtime_status(
                               os.getenv("JOBINJA_CHROMIUM"), os.getenv("JOBINJA_BROWSER_CHANNEL")
                           )},
                           "employer_session": {"status": employer_session_status(app.config["BROWSER_STATE"])},
                           "backup_destination": {"status": backup_destination_status(os.getenv("JOBINJA_BACKUP_DIR"))},
                           "hr_share": {"status": share_status},
                           "n8n": {"status": n8n_status(os.getenv("JOBINJA_N8N_URL"))},
                       })

    @app.get("/api/resumes/<application_id>")
    def download_resume(application_id):
        record = catalog.display(effective_record(find_record(application_id)), catalog.read())
        path = resolve_archived_resume(resume_root, record.resume_path)
        if path is None:
            abort(404, "Resume not available.")
        try:
            digest = archived_resume_digest(record.resume_path)
            if digest is not None:
                # Serve the verified bytes even if a concurrent writer replaces the path.
                with path.open("rb") as source:
                    content = source.read(MAX_RESUME_BYTES + 1)
                if (not 0 < len(content) <= MAX_RESUME_BYTES
                        or hashlib.sha256(content).hexdigest() != digest):
                    abort(404, "Resume not available.")
                return send_file(BytesIO(content), download_name=path.name, as_attachment=True, conditional=False)
            return send_file(path, as_attachment=True, conditional=False)
        except FileNotFoundError:
            abort(404, "Resume not available.")

    return app
