"""Employer-scoped HR workbench. Source records, approval and workflow are existing services."""
from collections import Counter
from datetime import UTC, date, datetime

from flask import abort, jsonify, request, send_file

from jobinja.postings import identity
from jobinja.reporting import export_hr_workload
from jobinja.resume import resolve_archived_resume
from jobinja.storage import FINAL_STAGES, ReviewStage, WorkflowEntry, WorkflowConflict, RunInProgress, InvalidStore


def utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def approval_state(app, record, approved_postings):
    if app.config["DEMO_MODE"]:
        return "demo"
    a = record.application
    authorized = not (app.config.get("EMPLOYER_CONTRACT") or {"manual", "jobinja-employer"}.intersection(record.sources)) or app.config["BROWSER_AI_AUTHORIZED"]
    return ("available" if authorized and (a.employer_id,a.job_id) in approved_postings
            and record.evaluation_status != "blocked" else "unavailable")


def approved_postings(rubric_rows):
    return {(x["employer_id"], x["job_id"]) for x in rubric_rows() if x["approval_status"] == "approved"}


def query_parameters(args):
    try:
        page = int(args.get("offset", 0))
        limit = int(args.get("limit", 20))
        sort = args.get("sort", "priority")
        view = args.get("view", "pending")
        stage = args.get("stage", "")
        q = args.get("q", "").strip()
        posting = args.get("posting", "")
        start = date.fromisoformat(args["start"]) if args.get("start") else None
        end = date.fromisoformat(args["end"]) if args.get("end") else None
        if not (0 <= page and 1 <= limit <= 100 and len(q) <= 150 and len(posting) <= 64
                and sort in {"priority", "oldest", "newest"}
                and view in {"all","pending","new","reviewing","attention","decision","approval","completed"}
                and (not stage or stage in ReviewStage._value2member_map_)
                and (not (start and end) or start <= end)):
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        abort(400, "Invalid HR queue filters.")
    return dict(offset=page,limit=limit,sort=sort,view=view,stage=stage,q=q.casefold(),posting=posting,
                start=start,end=end)


def activity_metrics(rows, entries, filters, now):
    """Metrics describe current selected applicants; dates filter only actual activity."""
    counts = Counter(row["review_stage"] for row in rows)
    events = []
    for row in rows:
        for event in entries.get(row["id"], WorkflowEntry()).activity:
            day = utc(event.timestamp).date()
            if (not filters["start"] or day >= filters["start"]) and (not filters["end"] or day <= filters["end"]):
                events.append(event)
    daily = Counter(utc(event.timestamp).date().isoformat() for event in events)
    completed = sum(counts[stage] for stage in FINAL_STAGES)
    return {
        "total": len(rows), "pending": len(rows)-completed, "reviewing": counts["reviewing"],
        "completed": completed, "awaiting_decision": counts["shortlisted"],
        "attention": sum(row["attention"] for row in rows),
        "aging_7_days": sum(row["review_stage"] not in FINAL_STAGES and row["age_days"] is not None
                            and row["age_days"] >= 7 for row in rows),
        "unknown_age_pending": sum(row["review_stage"] not in FINAL_STAGES and row["age_days"] is None for row in rows),
        "decisions_recorded": sum(e.kind in {"decision_recorded","decision_corrected"} for e in events),
        "actions": len(events),
        "stage_counts": {stage.value: counts[stage] for stage in ReviewStage},
        "activity_by_day": dict(sorted(daily.items())),
        "date_basis": "UTC", "activity_start": filters["start"].isoformat() if filters["start"] else None,
        "activity_end_inclusive": filters["end"].isoformat() if filters["end"] else None,
        "as_of": now.isoformat(),
    }


def register_workbench(app, store, effective_records, find_record, effective_record,
                       application_id, rubric_rows, resume_root):
    actor = "demo" if app.config["DEMO_MODE"] else "workspace"

    def context(filters):
        records = effective_records()
        entries = store.entries()
        now = datetime.now(UTC)
        approvals = approved_postings(rubric_rows)
        rows = []
        choices = {}
        for record in records:
            a = record.application
            key, posting = application_id(record), identity(record)
            choices[posting] = a.job_title
            workflow = entries.get(key, WorkflowEntry())
            stage = workflow.stage.value
            if any(event.posting_id not in (None,posting) for event in workflow.activity):
                raise InvalidStore("Review posting identity has changed.")
            approval = approval_state(app,record,approvals)
            available = resolve_archived_resume(resume_root, record.resume_path) is not None
            reasons = []
            if stage == "needs_hr_review":
                reasons.append("hr_required")
            if not available:
                reasons.append("original_missing")
            if not record.extracted_text:
                reasons.append("extraction_missing")
            if record.review_issue:
                reasons.append("processing_issue")
            if approval == "unavailable":
                reasons.append("approval_unavailable")
            attention = bool(reasons) and stage not in FINAL_STAGES
            basis = workflow.updated_at or a.applied_at
            age = max(0, (now - utc(basis)).days) if basis is not None else None
            view = filters["view"]
            if ((filters["posting"] and posting != filters["posting"])
                or (filters["stage"] and stage != filters["stage"])
                or (filters["q"] and not any(filters["q"] in value.casefold()
                                             for value in (a.candidate_name, a.job_title, key)))
                or (view == "pending" and stage in FINAL_STAGES)
                or (view == "new" and stage != "new")
                or (view == "reviewing" and stage != "reviewing")
                or (view == "attention" and not attention)
                or (view == "decision" and stage != "shortlisted")
                or (view == "approval" and approval != "unavailable")
                or (view == "completed" and stage not in FINAL_STAGES)):
                continue
            rows.append({"id":key,"posting_id":posting,"candidate_name":a.candidate_name,
                         "job_title":a.job_title,"review_stage":stage,"applied_at":a.applied_at.isoformat() if a.applied_at else None,
                         "age_days":age,"age_basis":"stage_updated" if workflow.updated_at else "applied_at" if a.applied_at else None,
                         "attention":attention,"reasons":reasons,"approval_state":approval,
                         "evaluation_status":record.evaluation_status,
                         "score":record.current_evaluation.score if record.current_evaluation and approval != "unavailable" else None,
                         "resume_available":available,
                         "revision":workflow.revision,"note_count":len(workflow.notes)})
        priorities = {"needs_hr_review":0,"reviewing":2,"shortlisted":3,"new":4,"on_hold":5,"rejected":6,"hired":6}
        def order(row):
            moment = row["applied_at"]
            timestamp = utc(datetime.fromisoformat(moment)).timestamp() if moment else 0
            if filters["sort"] == "oldest":
                return (moment is None,timestamp,row["id"])
            if filters["sort"] == "newest":
                return (moment is None,-timestamp,row["id"])
            priority = priorities[row["review_stage"]]
            if row["attention"] and priority > 1:
                priority = 1
            return (priority,row["age_days"] is None,-(row["age_days"] or 0),row["id"])
        rows.sort(key=order)
        return rows, entries, choices, now

    @app.get("/api/hr/queue")
    def queue():
        filters = query_parameters(request.args)
        rows, entries, choices, now = context(filters)
        offset, limit = filters["offset"], filters["limit"]
        return jsonify(applications=rows[offset:offset+limit], total=len(rows),offset=offset,limit=limit,
                       posting_choices=choices, metrics=activity_metrics(rows,entries,filters,now))

    @app.get("/api/hr/review/<key>")
    def review(key):
        record = find_record(key)
        filters = query_parameters(request.args)
        rows, entries, _, _ = context(filters)
        ids = [row["id"] for row in rows]
        index = ids.index(key) if key in ids else None
        entry = entries.get(key, WorkflowEntry())
        # Extracted text is the existing persisted extraction, not generated
        # evidence, and has no page-level provenance in this storage model.
        excerpt = record.extracted_text or ""
        return jsonify(revision=entry.revision, notes=[n.model_dump(mode="json") | {"can_edit":n.actor_scope == actor}
                                                       for n in entry.notes],
                       activity=[e.model_dump(mode="json") for e in reversed(entry.activity)],
                       legacy_history_count=entry.legacy_history_count if entry.revision else len(entry.history)+int(entry.updated_at is not None),
                       extracted_text=excerpt[:100000], extracted_truncated=len(excerpt)>100000,
                       position=index+1 if index is not None else None,total=len(ids),
                       previous_id=ids[index-1] if index is not None and index>0 else None,
                       next_id=ids[index+1] if index is not None and index+1<len(ids) else None,
                       actor_scope=actor)

    @app.post("/api/hr/review/<key>/notes")
    @app.patch("/api/hr/review/<key>/notes/<note_id>")
    @app.delete("/api/hr/review/<key>/notes/<note_id>")
    def note_action(key, note_id=None):
        record = effective_record(find_record(key))
        payload = request.get_json(silent=True)
        action = {"POST":"create","PATCH":"edit","DELETE":"remove"}[request.method]
        expected = {"revision"} if action == "remove" else {"revision","text"}
        if not isinstance(payload,dict) or set(payload) != expected:
            abort(400,"Review revision and valid note data are required.")
        try:
            entry = store.update_note(key,action,expected_revision=payload["revision"],
                posting_id=identity(record),actor_scope=actor,
                evaluation_state="demo" if actor=="demo" else record.evaluation_status,
                approval_state=approval_state(app,record,approved_postings(rubric_rows)),
                note_id=note_id,text=payload.get("text"))
        except (WorkflowConflict,RunInProgress):
            abort(409,"Review changed; refresh before saving.")
        except KeyError:
            abort(404,"Note not found.")
        except PermissionError:
            abort(403,"Note modification is not authorized.")
        except ValueError:
            abort(400,"Invalid note or review revision.")
        return jsonify(revision=entry.revision,
                       notes=[n.model_dump(mode="json") | {"can_edit":n.actor_scope==actor} for n in entry.notes]), 201 if action=="create" else 200

    @app.get("/api/hr/report")
    def report():
        filters = query_parameters(request.args)
        rows, entries, _, now = context(filters)
        metrics = activity_metrics(rows,entries,filters,now)
        stream = export_hr_workload(rows,metrics)
        return send_file(stream,as_attachment=True,download_name="hr-workload.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                         conditional=False)
