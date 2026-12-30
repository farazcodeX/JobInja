"""Authenticated HR operations. Only explicit HR administrators may grant approval."""
from datetime import UTC, datetime
import hashlib
import json
import shutil
from hmac import compare_digest
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from flask import abort, jsonify, request, send_file
from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError
import pymupdf

from jobinja.collection import CollectedApplication, collect_and_report
from jobinja.evaluation import JobRubric, RubricApproval, EvaluationError, load_rubric_approvals, rubric_approval_reason
from jobinja.reporting import export_report
from jobinja.resume import MAX_MANUAL_RESUME_BYTES, archived_resume_digest, resolve_archived_resume, validate_docx_archive, validate_pdf_document
from jobinja.storage import InvalidStore, Application, _lock_file, _reject_redirected_path, write_json
from jobinja.postings import Posting, identity


class Revisions:
    """Versioned criteria overrides bound to an immutable employer and source fingerprint."""

    def __init__(self, path):
        self.path = path

    def read(self):
        path = _reject_redirected_path(self.path)
        if not path.exists():
            return {}
        try:
            rows = json.loads(path.read_bytes())
            if not isinstance(rows, dict):
                raise ValueError()
            return {k: JobRubric.model_validate(v) for k, v in rows.items()}
        except ValueError:
            raise InvalidStore("Invalid rubric revisions.") from None

    @staticmethod
    def key(employer, rubric):
        return json.dumps([employer, rubric.job_id, rubric.fingerprint])

    def apply(self, employer, rubrics):
        revisions = self.read()
        result = {}
        for identifier, original in rubrics.items():
            value = original
            visited = set()
            while employer and value and self.key(employer, value) in revisions:
                if value.fingerprint in visited:
                    raise InvalidStore("Circular rubric revisions.")
                visited.add(value.fingerprint)
                value = revisions[self.key(employer, value)]
                if value.job_id != identifier or value.description != original.description:
                    raise InvalidStore("Changed rubric identity.")
            result[identifier] = value
        return result


def _validate_manual_document(ext, content):
    if not content or len(content) > MAX_MANUAL_RESUME_BYTES:
        abort(400, "Resume must be nonempty and at most 10 MiB.")
    if ext == ".pdf":
        if not content.startswith(b"%PDF-"):
            abort(400, "Resume is not a PDF.")
        try:
            with pymupdf.open(stream=content, filetype="pdf") as doc:
                validate_pdf_document(doc)
        except (ValueError, RuntimeError):
            abort(400, "PDF is damaged, empty, or password protected.")
    elif ext == ".docx":
        try:
            validate_docx_archive(BytesIO(content))
            Document(BytesIO(content))
        except (BadZipFile, PackageNotFoundError, XMLSyntaxError, ValueError, RuntimeError, KeyError, OSError, NotImplementedError, RecursionError):
            abort(400, "DOCX is damaged or unsupported.")
    else:
        abort(400, "Only PDF and DOCX resumes are supported.")


def register_hr(app, catalog, store, resume_root, report_path, effective_records, rubric_rows, revisions, runs,
                configured_rubric_context, evaluation_provider, scoped_records, authorize_evaluation):
    def hr_admin():
        secret = app.config.get("HR_APPROVAL_TOKEN")
        if (app.config["DEMO_MODE"] or not secret or secret == app.config["API_TOKEN"]
                or not compare_digest(request.headers.get("X-HR-Token", "").encode(), secret.encode())):
            abort(403, "Separate HR administrator authorization required.")

    @app.post("/api/jobs/<key>/rubric")
    def create_local_rubric(key):
        hr_admin()
        employer = app.config.get("EMPLOYER_ID")
        if not employer or not app.config.get("RUBRIC_APPROVALS"):
            abort(409, "Configure employer identity and a private HR approval registry first.")
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"version", "criteria"}:
            abort(400)
        with runs.exclusive(), catalog.locked() as rows:
            job = rows.get(key)
            if not job or not job["local"] or job["archived"] or job.get("rubric"):
                abort(409, "Use the existing HR rubric revision workflow for configured postings.")
            try:
                rubric = JobRubric(job_id=job["job_id"], description=job["description"], **data)
                updated = Posting.model_validate(job | {"rubric": rubric, "rubric_employer": employer})
            except ValueError:
                abort(400, "Provide a description, unique criteria, and weights totalling 100.")
            rows[key] = updated.model_dump(mode="json")
            write_json(catalog.path, rows)
        return jsonify(status="configured", fingerprint=rubric.fingerprint), 201

    def process_manual(application, ext, content):
        rubrics, employer = configured_rubric_context()
        rubric = rubrics.get(application.job_id)
        block = None
        if not app.config["BROWSER_AI_AUTHORIZED"]:
            block = "External evaluation of CVs awaits explicit HR authorization."
        elif not employer or application.employer_id != employer:
            block = "The applicant has no matching configured employer identity."
        elif not rubric or rubric.description != application.job_description:
            block = "Configure the HR-approved rubric and job description for this posting."
        else:
            model = app.config["GEMINI_MODEL"] or app.config["OPENAI_MODEL"]
            if not model:
                block = "Configure an HR-approved evaluation provider and its credentials."
            else:
                try:
                    block = rubric_approval_reason((rubric,), employer_id=employer,
                        provider="gemini" if app.config["GEMINI_MODEL"] else "openai",
                        model=model, approvals=load_rubric_approvals(app.config["RUBRIC_APPROVALS"]))
                except EvaluationError as error:
                    block = str(error)
        if rubric and rubric.description != application.job_description:
            rubric = None
        provider, block = evaluation_provider(block)
        digest = hashlib.sha256(content).hexdigest()
        item = CollectedApplication(application, rubric, "upload" + ext,
                                   lambda p: p.write_bytes(content), lambda: digest)
        collect_and_report([item], store=store, resume_root=resume_root, report_path=report_path,
                           provider=provider, evaluation_block=block, report_records=effective_records,
                           evaluation_authorizer=authorize_evaluation)
        saved = next(r for r in scoped_records() if r.application.key == application.key)
        return jsonify(status=saved.status, evaluation_status=saved.evaluation_status,
                       application_id=hashlib.sha256(json.dumps(application.key).encode()).hexdigest())

    @app.post("/api/jobs/<key>/applicants")
    def upload(key):
        if app.config["DEMO_MODE"]:
            abort(403)
        request.max_content_length = 12 * 1024 * 1024
        file = request.files.get("resume")
        name = request.form.get("name", "").strip()
        if not file or not 1 <= len(name) <= 150:
            abort(400, "Enter applicant name and select a resume.")
        ext = Path(file.filename).suffix.lower()
        # Browsers may send a generic binary type. Never trust it in place
        # of the document parser, and reject contradictory declarations.
        types = {
            ".pdf": {"application/pdf", "application/x-pdf"},
            ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                      "application/zip", "application/x-zip-compressed"},
        }
        if file.mimetype not in {"", "application/octet-stream"} and file.mimetype not in types.get(ext, ()):
            abort(400, "Resume content type does not match the file extension.")
        content = file.read(MAX_MANUAL_RESUME_BYTES + 1)
        _validate_manual_document(ext, content)
        with runs.exclusive(), catalog.locked() as rows:
            job = rows.get(key)
            if not job or not job["local"] or job["archived"]:
                abort(409, "Resume intake requires an active local posting.")
            digest = hashlib.sha256(content).hexdigest()
            a = Application(source="manual", employer_id=app.config.get("EMPLOYER_ID"),
                            job_id=job["job_id"], application_id=digest,
                            candidate_name=name, job_title=job["job_title"],
                            job_description=job["description"] or None, applied_at=datetime.now(UTC))
            existing = next((r for r in scoped_records() if r.application.key == a.key), None)
            if existing:
                if (existing.migration_conflict or existing.resume_conflict
                        or (existing.evaluation and archived_resume_digest(existing.resume_path) != digest)
                        or existing.application.employer_id != a.employer_id
                        or resolve_archived_resume(resume_root, existing.resume_path)):
                    abort(409, "This resume already exists for the posting. Open the applicant to retry processing.")
                # Only the original bytes can restore a missing or damaged archive.
                # Preserve the saved application identity and any previous evaluation.
                return process_manual(existing.application, ext, content), 200
            return process_manual(a, ext, content), 201

    @app.post("/api/applications/<application_id>/retry")
    def retry_manual(application_id):
        if app.config["DEMO_MODE"]:
            abort(403)
        with runs.exclusive(), catalog.locked() as rows:
            record = next((r for r in scoped_records() if hashlib.sha256(
                json.dumps(r.application.key).encode()).hexdigest() == application_id), None)
            if not record:
                abort(404)
            job = rows.get(identity(record))
            if (record.application.source != "manual" or not job or job["archived"]
                    or record.evaluation or record.migration_conflict or record.resume_conflict):
                abort(409, "Only incomplete manual applications in active postings may retry.")
            path = resolve_archived_resume(resume_root, record.resume_path)
            if not path:
                abort(409, "Original resume is unavailable; HR must restore it before retrying.")
            with path.open("rb") as file:
                content = file.read(MAX_MANUAL_RESUME_BYTES + 1)
            if hashlib.sha256(content).hexdigest() != record.application.application_id:
                abort(409, "Archived original failed integrity verification.")
            _validate_manual_document(path.suffix.lower(), content)
            return process_manual(record.application, path.suffix.lower(), content)

    @app.get("/api/export/bundle")
    def bundle():
        from tempfile import SpooledTemporaryFile, TemporaryDirectory
        records = effective_records()
        if not records:
            abort(404)
        stream = SpooledTemporaryFile(max_size=8000000)
        try:
            with TemporaryDirectory(dir=report_path.parent) as temp, ZipFile(stream, "w", ZIP_DEFLATED) as archive:
                book = Path(temp) / "report.xlsx"
                # Generate relative links from the same directory as the workbook.
                local = book.parent / "resumes"
                local.mkdir()
                for record in records:
                    source = resolve_archived_resume(resume_root, record.resume_path)
                    if source:
                        target = local / source.relative_to(resume_root.resolve())
                        target.parent.mkdir(parents=True, exist_ok=True)
                        if not target.exists():
                            shutil.copyfile(source, target)
                            if resolve_archived_resume(local, record.resume_path) is None:
                                target.unlink()
                                continue
                            archive.write(target, target.relative_to(book.parent).as_posix())
                export_report(records, book, resume_root=local)
                archive.write(book, book.name)
            stream.seek(0)
            return send_file(stream, as_attachment=True, download_name="applications.zip",
                             mimetype="application/zip", conditional=False)
        except Exception:
            stream.close()
            raise

    @app.post("/api/rubric/decision")
    def decision():
        hr_admin()
        path = app.config.get("RUBRIC_APPROVALS")
        if not path:
            abort(403)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or payload.get("action") not in ("approve", "revoke", "revise"):
            abort(400)
        path = _reject_redirected_path(Path(path))
        fields = ("employer_id", "job_id", "version", "fingerprint", "provider", "model")
        with runs.exclusive(), _reject_redirected_path(path.with_name(path.name+".lock")).open("a") as lock:
            _lock_file(lock)
            row = next((r for r in rubric_rows() if all(r.get(k) and r[k] == payload.get(k) for k in fields)), None)
            if not row:
                abort(409)
            try:
                registry = load_rubric_approvals(path) if path.exists() else {}
                key = tuple(row[k] for k in fields)
                now = datetime.now(UTC)
                if payload["action"] == "revise":
                    original = JobRubric(**{k: row[k] for k in ("job_id","description","version","criteria")})
                    revised = JobRubric(job_id=original.job_id, description=original.description,
                                        version=payload.get("next_version"), criteria=payload.get("criteria"))
                    existing = revisions.read()
                    if (revised.version == original.version or
                            revisions.key(row["employer_id"], revised) in existing or
                            any(k[:3] == (row["employer_id"], revised.job_id, revised.version) for k in registry)):
                        abort(409)
                    existing[revisions.key(row["employer_id"], original)] = revised
                    write_json(revisions.path, {k: v.model_dump(mode="json") for k,v in existing.items()})
                    return jsonify(status="revised", fingerprint=revised.fingerprint)
                if payload["action"] == "revoke":
                    if key not in registry:
                        abort(409)
                    entry = RubricApproval(**(registry[key].model_dump() | {"revoked_at": now}))
                else:
                    if payload.get("authorize_external") is not True:
                        abort(400)
                    entry = RubricApproval(**dict(zip(fields, key)), approved_by=payload.get("approved_by"),
                                           approved_at=now, expires_at=payload.get("expires_at"))
                registry[key] = entry
                write_json(path, {"schema_version": 2, "approvals": [
                    a.model_dump(mode="json") for a in registry.values()]})
            except (ValueError, EvaluationError):
                abort(400)
        return jsonify(status="saved")
