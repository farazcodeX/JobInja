"""Run or serve the offline demo with generated sample resumes."""

import argparse
from datetime import datetime
from functools import partial
import json
from pathlib import Path

from docx import Document
import pymupdf
from typing import TYPE_CHECKING

from jobinja.collection import CollectedApplication, collect_and_report
from jobinja.evaluation import Criterion, JobRubric
from jobinja.private_directory import private_directory
from jobinja.scans import scan_lock_path
from jobinja.resume import resolve_archived_resume
from jobinja.storage import Application, JsonApplicationStore

if TYPE_CHECKING:
    from flask import Flask


class _FixtureProvider:
    name = "fixture"
    model = "offline-demo"

    def __init__(self, examples: dict[str, tuple[str, str, str]]) -> None:
        self.examples = examples

    def assess(self, instructions: str, input_json: str) -> str:
        rubric = json.loads(input_json)["job_rubric"]
        evidence, summary, reason = self.examples[rubric["job_id"]]
        return json.dumps({
            "summary_fa": summary,
            "score_reason_fa": reason,
            "criteria": [
                {"criterion_id": item["id"], "status": "met", "evidence": evidence}
                for item in rubric["criteria"]
            ],
        }, ensure_ascii=False)


def _write_resume(path: Path, text: str) -> None:
    if path.suffix == ".pdf":
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), text)
            document.save(path)
    else:
        document = Document()
        document.add_paragraph(text)
        document.save(path)


def run_demo(output_dir: Path) -> Path:
    """Generate fixture files, resume any unfinished records, and rebuild the report."""
    output_dir = Path(output_dir).expanduser()
    _check_demo_directory(output_dir)
    output_dir = private_directory(output_dir)
    fixtures = (
        (
            "reporting", "کارشناس گزارش‌گیری", "نمونه یک", "sample-reporting.pdf",
            "Built weekly reporting tools with Python and automated data checks.",
            "متقاضی ابزارهای گزارش‌گیری ساخته است. رزومه به کنترل خودکار داده اشاره دارد.",
            "رزومه تجربه مرتبط در ساخت گزارش با پایتون را مستند می‌کند.",
        ),
        (
            "data", "کارشناس داده", "نمونه دو", "sample-data.docx",
            "Maintained SQL data pipelines and resolved production data issues.",
            "متقاضی خطوط پردازش داده را نگهداری کرده است. رزومه به رفع مشکلات داده اشاره دارد.",
            "رزومه تجربه مرتبط در نگهداری خطوط داده با اس‌کیو‌ال را مستند می‌کند.",
        ),
    )
    items = []
    examples = {}
    for job_id, title, name, filename, evidence, summary, reason in fixtures:
        application = Application(
            source="fixture", job_id=job_id, application_id="sample-42",
            candidate_name=name, job_title=title, job_description=title,
            applied_at=datetime.fromisoformat("2026-01-15T10:00:00+03:30"),
        )
        rubric = JobRubric(
            job_id=job_id, version="demo-1", description=title,
            criteria=(Criterion(id=f"{job_id}-experience", requirement=title, weight=100),),
        )
        items.append(CollectedApplication(
            application, rubric, filename, partial(_write_resume, text=evidence)
        ))
        examples[job_id] = (evidence, summary, reason)

    return collect_and_report(
        items, store=JsonApplicationStore(output_dir / "demo-applications.json"),
        resume_root=output_dir / "resumes", report_path=output_dir / "report.xlsx",
        provider=_FixtureProvider(examples),
    )


def _check_demo_directory(output_dir: Path) -> None:
    """Refuse to mix synthetic fixtures with any recognizable real-mode data."""
    output_dir = output_dir.expanduser()
    if output_dir.is_symlink() or output_dir.is_junction():
        raise ValueError("The demo directory must not be a symbolic link or junction.")
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError("The demo output path must be a dedicated directory.")
    for name in ("applications.json", "applications.json.lock", "scans.json", "scans.json.lock",
                 "workflow.json", "workflow.json.lock",
                 "gemini-evaluation-cache.sqlite3", ".env", "browser-state", "employer-profile"):
        candidate = output_dir / name
        if candidate.exists() or candidate.is_symlink() or candidate.is_junction():
            raise ValueError("Choose an isolated demo directory; real-mode data or session material was found.")
    for name in ("demo-applications.json", "resumes", "report.xlsx"):
        candidate = output_dir / name
        if candidate.is_symlink() or candidate.is_junction():
            raise ValueError("Demo Mode refuses redirected storage paths.")
    if output_dir.exists():
        allowed = {
            "demo-applications.json", "demo-applications.json.lock",
            "demo-scans.json", "demo-scans.json.lock", scan_lock_path(Path("demo-scans.json")).name, "demo-jobs.json", "demo-jobs.json.lock",
            "demo-workflow.json", "demo-workflow.json.lock", "resumes", "report.xlsx",
        }
        unexpected = {child.name for child in output_dir.iterdir()} - allowed
        if unexpected:
            raise ValueError("Unrecognized files exist in the demo directory; choose a new isolated directory.")
    fixture_store = output_dir / "demo-applications.json"
    if fixture_store.exists():
        records = JsonApplicationStore(fixture_store).records()
        if any(record.application.source != "fixture" for record in records):
            raise ValueError("Demo Mode refuses a store containing non-fixture application records.")
        archive = output_dir / "resumes"
        expected = {
            resolved for record in records
            if (resolved := resolve_archived_resume(archive, record.resume_path)) is not None
        }
        if archive.exists():
            for child in archive.rglob("*"):
                if child.is_symlink() or child.is_junction():
                    raise ValueError("Demo Mode refuses redirected resume files.")
                if child.is_file() and child.resolve() not in expected:
                    raise ValueError("Demo Mode found an unreferenced file in the synthetic CV archive.")
    elif (output_dir / "resumes").exists() or (output_dir / "report.xlsx").exists():
        raise ValueError("Unrecognized files exist in the demo directory; choose a new isolated directory.")
    if (output_dir / "resumes").exists() and not (output_dir / "resumes").is_dir():
        raise ValueError("The demo resume archive must be a directory.")


def create_demo_app(output_dir: Path) -> "Flask":
    """Serve isolated synthetic records on loopback without external services or secrets."""
    from flask import Flask
    from jobinja.api import create_app

    output_dir = Path(output_dir).expanduser()
    _check_demo_directory(output_dir)
    output_dir = private_directory(output_dir)
    run_demo(output_dir)
    store = JsonApplicationStore(output_dir / "demo-applications.json")

    def scan_demo() -> int:
        run_demo(output_dir)
        return sum(record.review_issue is not None for record in store.records())

    return create_app(
        {
            "DATA_DIR": output_dir, "SCAN_STORE_NAME": "demo-scans.json",
            "WORKFLOW_STORE_NAME": "demo-workflow.json",
            "API_TOKEN": None, "DEMO_MODE": True,
            "MANIFEST": None, "EMPLOYER_CONTRACT": None, "BROWSER_STATE": None,
            "HR_SHARE": None, "EMPLOYER_ID": None, "LEGACY_EMPLOYER_ID": None,
            "OPENAI_MODEL": None, "GEMINI_MODEL": None,
            "BROWSER_AI_AUTHORIZED": False, "RUBRIC_APPROVALS": None,
        },
        store=store, scan=scan_demo,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("data/demo"))
    parser.add_argument("--serve", action="store_true", help="Serve the dashboard on loopback")
    parser.add_argument("--port", type=int, default=3000, help="Local port for --serve")
    args = parser.parse_args()
    if args.serve:
        app = create_demo_app(args.output_dir)
        print(f"JobInja Demo Mode is ready at http://127.0.0.1:{args.port}")
        print("Synthetic records only. No Jobinja, Gemini, or n8n requests will be made.")
        app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False)
    else:
        print(run_demo(args.output_dir))


if __name__ == "__main__":
    main()
