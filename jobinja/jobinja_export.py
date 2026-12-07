"""Import a local, normalized bundle prepared from an authorized export."""

import argparse
from datetime import datetime
from functools import partial
import os
from pathlib import Path
import shutil

from pydantic import BaseModel, ConfigDict, model_validator

from jobinja.collection import CollectedApplication, collect_and_report, file_digest
from jobinja.evaluation import JobRubric, NonEmpty
from jobinja.openai_provider import OpenAIEvaluationProvider
from jobinja.storage import Application, InvalidStore, JsonApplicationStore, RunInProgress


class ExportedApplication(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    application_id: NonEmpty
    candidate_name: NonEmpty
    resume_path: NonEmpty
    applied_at: datetime | None = None


class ExportedPosting(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: NonEmpty
    rubric: JobRubric
    applications: list[ExportedApplication]


class ExportBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employer_id: NonEmpty | None = None
    postings: list[ExportedPosting]

    @model_validator(mode="after")
    def unique_postings(self) -> "ExportBundle":
        if len({posting.rubric.job_id for posting in self.postings}) != len(self.postings):
            raise ValueError("Each posting ID must have a single job description and rubric.")
        return self


def load_bundle(manifest: Path, *, employer_id: str | None = None) -> tuple[CollectedApplication, ...]:
    """Parse the local manifest and bind each original to its posting."""
    root = manifest.parent.resolve()
    bundle = ExportBundle.model_validate_json(manifest.read_text(encoding="utf-8"))
    if bundle.employer_id and employer_id and bundle.employer_id != employer_id:
        raise ValueError("Manifest employer ID differs from the configured account.")
    results = []
    for posting in bundle.postings:
        for entry in posting.applications:
            relative = Path(entry.resume_path)
            try:
                original = (root / relative).resolve()
            except (OSError, RuntimeError, ValueError):
                raise ValueError("Invalid resume path in export bundle.") from None
            if relative.is_absolute() or not original.is_relative_to(root):
                raise ValueError("Resume paths must stay inside the export bundle directory.")

            application = Application(
                source="jobinja", employer_id=bundle.employer_id or employer_id,
                job_id=posting.rubric.job_id,
                application_id=entry.application_id, candidate_name=entry.candidate_name,
                job_title=posting.title, job_description=posting.rubric.description,
                applied_at=entry.applied_at,
            )
            results.append(CollectedApplication(
                application, posting.rubric, relative.name, partial(shutil.copyfile, original),
                resume_digest=partial(file_digest, original),
            ))
    return tuple(results)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("data/jobinja"))
    parser.add_argument("--employer-id", default=os.getenv("JOBINJA_EMPLOYER_ID"))
    parser.add_argument("--openai-model", help="Enable evaluation with an approved OpenAI model")
    args = parser.parse_args()
    if args.openai_model and not os.getenv("OPENAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY securely before enabling evaluation.")

    try:
        items = load_bundle(args.manifest, employer_id=args.employer_id)
    except (OSError, ValueError):
        parser.error("Could not read the bundle. Check its schema and local resume paths.")

    provider = OpenAIEvaluationProvider(args.openai_model) if args.openai_model else None
    try:
        report = collect_and_report(
            items, store=JsonApplicationStore(args.output_dir / "applications.json",
                                       legacy_employer_id=os.getenv("JOBINJA_LEGACY_EMPLOYER_ID")),
            resume_root=args.output_dir / "resumes", report_path=args.output_dir / "report.xlsx",
            provider=provider,
        )
    except RunInProgress:
        parser.exit(1, "An import is already running.\n")
    except (OSError, InvalidStore, ValueError):
        parser.exit(1, "Import interrupted. Check the saved records, local files, and job descriptions.\n")
    print(report)


if __name__ == "__main__":
    main()
