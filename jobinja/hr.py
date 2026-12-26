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

from jobinja.collection import CollectedApplication, collect_and_report
from jobinja.evaluation import JobRubric, RubricApproval, EvaluationError, load_rubric_approvals
from jobinja.reporting import export_report
from jobinja.resume import resolve_archived_resume
from jobinja.storage import InvalidStore, Application, _lock_file, _reject_redirected_path, write_json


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


def register_hr(app, catalog, store, resume_root, report_path, effective_records, rubric_rows, revisions, runs):
    @app.post("/api/jobs/<key>/applicants")
    def upload(key):
        if app.config["DEMO_MODE"]:
            abort(403)
        request.max_content_length = 12 * 1024 * 1024
        file = request.files.get("resume")
        name = request.form.get("name", "").strip()
        if not file or not 1 <= len(name) <= 150:
            abort(400)
        ext = Path(file.filename).suffix.lower()
        content = file.read()
        if ext == ".docx":
            try:
                with ZipFile(BytesIO(content)) as doc:
                    if ("word/document.xml" not in doc.namelist() or len(doc.infolist()) > 2000
                            or sum(i.file_size for i in doc.infolist()) > 50000000):
                        abort(400)
            except BadZipFile:
                abort(400)
        elif ext != ".pdf" or not content.startswith(b"%PDF-"):
            abort(400)
        with runs.exclusive(), catalog.locked() as rows:
            job = rows.get(key)
            if not job or not job["local"] or job["archived"]:
                abort(409)
            digest = hashlib.sha256(content).hexdigest()
            a = Application(source="manual", job_id=job["job_id"], application_id=digest,
                            candidate_name=name, job_title=job["job_title"],
                            job_description=job["description"] or None, applied_at=datetime.now(UTC))
            if any(r.application.key == a.key for r in store.records()):
                abort(409)
            _reject_redirected_path(resume_root)
            item = CollectedApplication(a, None, "upload" + ext, lambda p: p.write_bytes(content))
            collect_and_report([item], store=store, resume_root=resume_root, report_path=report_path,
                               report_records=effective_records)
        return jsonify(status="saved"), 201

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
        secret = app.config.get("HR_APPROVAL_TOKEN")
        path = app.config.get("RUBRIC_APPROVALS")
        if (app.config["DEMO_MODE"] or not secret or secret == app.config["API_TOKEN"] or not path
                or not compare_digest(request.headers.get("X-HR-Token", "").encode(), secret.encode())):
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
