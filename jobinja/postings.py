"""Private HR overrides. Imported posting identity and source metadata stay immutable."""
from contextlib import contextmanager
from datetime import UTC
import hashlib
import json
from uuid import uuid4

from flask import abort, jsonify, request
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator

from jobinja.evaluation import JobRubric

from jobinja.storage import InvalidStore, _lock_file, _reject_redirected_path, write_json


def posting_key(scope, job_id):
    return hashlib.sha256(json.dumps([scope, job_id]).encode()).hexdigest()


def identity(record):
    return posting_key(*record.application.key[:2])


class Posting(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    job_id: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    job_title: str = Field(min_length=1, max_length=200)
    description: str = Field(max_length=4000, default="")
    archived: bool = False
    local: bool = False
    rubric: JobRubric | None = None
    rubric_employer: str | None = None

    @model_validator(mode="after")
    def validate_rubric(self):
        if self.rubric is not None and (not self.local or not self.rubric_employer
                or (self.rubric.job_id, self.rubric.description) != (self.job_id, self.description)):
            raise ValueError("Rubric must match the local posting and configured employer.")
        return self


class Catalog:
    def __init__(self, path):
        self.path = path

    def read(self):
        path = _reject_redirected_path(self.path)
        if not path.exists():
            return {}
        try:
            rows = TypeAdapter(dict[str, Posting]).validate_json(path.read_bytes())
            if any(k != posting_key(v.scope, v.job_id) for k, v in rows.items()):
                raise InvalidStore("Posting identity mismatch.")
            return {k: v.model_dump(mode="json") for k, v in rows.items()}
        except ValueError:
            raise InvalidStore("Invalid posting metadata.") from None

    @contextmanager
    def locked(self):
        with _reject_redirected_path(self.path.with_suffix(".json.lock")).open("a") as lock:
            _lock_file(lock)
            yield self.read()

    def display(self, record, rows):
        row = rows.get(identity(record))
        if not row:
            return record
        app = record.application.model_copy(update={"job_title": row["job_title"],
                                                     "job_description": row["description"]})
        return record.model_copy(update={"application": app})

    def listing(self, records):
        rows = self.read()
        result = {k: dict(v, posting_key=k, applicant_count=0, latest_application_at=None,
                          sources=[], posting_status="active" if v["local"] and not v["archived"] else "archived" if v["local"] else "not_reported", last_synced_at=None)
                  for k, v in rows.items()}
        times = {}
        for record in records:
            a = record.application
            key = identity(record)
            row = result.setdefault(key, dict(posting_key=key, job_id=a.job_id, job_title=a.job_title,
                description=a.job_description, archived=False, local=False, applicant_count=0,
                latest_application_at=None, sources=[], posting_status="not_reported", last_synced_at=None))
            if key not in rows and not row["description"]:
                row["description"] = a.job_description
            row["applicant_count"] += 1
            row["sources"] = sorted(set(row["sources"]).union(record.sources))
            if a.applied_at:
                date = a.applied_at
                normalized = date if date.tzinfo else date.replace(tzinfo=UTC)
                if key not in times or normalized > times[key]:
                    times[key] = normalized
                    row["latest_application_at"] = date.isoformat()
        for row in result.values():
            row.pop("scope", None)
            row.pop("rubric_employer", None)
            row["rubric_configured"] = bool(row.pop("rubric", None))
        return sorted(result.values(), key=lambda row: (row["archived"], row["job_title"].casefold(), row["posting_key"]))

    def register(self, app, store, scoped_records=None):
        records = scoped_records or store.records
        @app.get("/api/jobs")
        def job_postings():
            rows = self.listing(records())
            return jsonify(jobs=rows, total=len(rows))

        @app.post("/api/jobs")
        @app.route("/api/jobs/<key>", methods=["PATCH", "DELETE"])
        def manage_job(key=None):
            data = {} if request.method == "DELETE" else request.get_json(silent=True)
            if not isinstance(data, dict) or set(data) - {"job_title", "description", "archived"}:
                abort(400)
            if "archived" in data and type(data["archived"]) is not bool:
                abort(400)
            with self.locked() as rows:
                if key is None:
                    scope = "fixture" if app.config["DEMO_MODE"] else "manual"
                    identifier = "local-" + uuid4().hex
                    key = posting_key(scope, identifier)
                    item = dict(scope=scope, job_id=identifier, local=True)
                else:
                    record = next((r for r in records() if identity(r) == key), None)
                    item = rows.get(key)
                    if not item and record:
                        a = record.application
                        item = dict(scope=a.key[0], job_id=a.job_id, job_title=a.job_title,
                                    description=a.job_description or "")
                    if not item:
                        abort(404)
                if request.method == "DELETE":
                    if record or not item.get("local"):
                        abort(409, "Archive postings with applicants or imported records.")
                    del rows[key]
                else:
                    try:
                        if isinstance(data.get("description"), str) and data["description"].strip() != item.get("description"):
                            item = item | {"rubric": None, "rubric_employer": None}
                        rows[key] = Posting.model_validate(item | data).model_dump(mode="json")
                    except ValidationError:
                        abort(400)
                write_json(self.path, rows)
            return jsonify(posting_key=key), 201 if request.method == "POST" else 200
