"""Run the offline pipeline with generated sample resumes."""

import argparse
from datetime import datetime
import json
from pathlib import Path

from docx import Document
import pymupdf

from jobinja.evaluation import Criterion, JobRubric, evaluate_resume
from jobinja.reporting import export_report
from jobinja.resume import ExtractionStatus, extract_resume
from jobinja.storage import Application, Checkpoint, JsonApplicationStore, ProcessingIssue


class _FixtureProvider:
    name = "fixture"
    model = "offline-demo"

    def __init__(self, evidence: str, summary: str, reason: str) -> None:
        self.evidence = evidence
        self.summary = summary
        self.reason = reason

    def assess(self, instructions: str, input_json: str) -> str:
        criteria = json.loads(input_json)["job_rubric"]["criteria"]
        return json.dumps({
            "summary_fa": self.summary,
            "score_reason_fa": self.reason,
            "criteria": [
                {"criterion_id": item["id"], "status": "met", "evidence": self.evidence}
                for item in criteria
            ],
        }, ensure_ascii=False)


def _write_resume(path: Path, text: str) -> None:
    if path.exists():
        return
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
    resume_root = output_dir / "resumes"
    store = JsonApplicationStore(output_dir / "demo-applications.json")
    with store.run() as run:
        resume_root.mkdir(parents=True, exist_ok=True)
        for job_id, title, name, filename, evidence, summary, reason in fixtures:
            application = Application(
                source="fixture", job_id=job_id, application_id="sample-42",
                candidate_name=name, job_title=title, job_description=title,
                applied_at=datetime.fromisoformat("2026-01-15T10:00:00+03:30"),
            )
            record, _ = run.register(application)
            if record.checkpoint == Checkpoint.DISCOVERED:
                _write_resume(resume_root / filename, evidence)
                record = run.advance(application.key, Checkpoint.DOWNLOADED, resume_path=filename)
            if record.checkpoint == Checkpoint.DOWNLOADED:
                extracted = extract_resume(resume_root / filename)
                if extracted.status != ExtractionStatus.EXTRACTED:
                    run.flag(application.key, ProcessingIssue(
                        status=extracted.status.value, reason=extracted.reason,
                    ))
                    continue
                record = run.advance(
                    application.key, Checkpoint.EXTRACTED, extracted_text=extracted.text,
                )
            if record.checkpoint == Checkpoint.EXTRACTED:
                rubric = JobRubric(
                    job_id=job_id, version="demo-1", description=title,
                    criteria=(Criterion(id=f"{job_id}-experience", requirement=title, weight=100),),
                )
                evaluated = evaluate_resume(
                    record.extracted_text, rubric, _FixtureProvider(evidence, summary, reason)
                )
                run.advance(application.key, Checkpoint.EVALUATED, evaluation=evaluated)

        records = store.records()
        report = export_report(records, output_dir / "report.xlsx", resume_root=resume_root)
        for record in records:
            if record.checkpoint == Checkpoint.EVALUATED and record.issue is None:
                run.advance(record.application.key, Checkpoint.EXPORTED)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("data/demo"))
    args = parser.parse_args()
    print(run_demo(args.output_dir))


if __name__ == "__main__":
    main()
