"""Run the offline pipeline with generated sample resumes."""

import argparse
from datetime import datetime
from functools import partial
import json
from pathlib import Path

from docx import Document
import pymupdf

from jobinja.collection import CollectedApplication, collect_and_report
from jobinja.evaluation import Criterion, JobRubric
from jobinja.storage import Application, JsonApplicationStore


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("data/demo"))
    args = parser.parse_args()
    print(run_demo(args.output_dir))


if __name__ == "__main__":
    main()
