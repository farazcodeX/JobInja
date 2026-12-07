"""Import a local, normalized bundle prepared from an authorized export."""

import argparse
from datetime import datetime
from functools import partial
import os
from pathlib import Path
import shutil

from openai import OpenAIError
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
    job_id: NonEmpty | None = None
    description: NonEmpty | None = None
    rubric: JobRubric | None = None
    applications: list[ExportedApplication]

    @model_validator(mode="after")
    def posting_configuration(self) -> "ExportedPosting":
        if self.rubric is None:
            if self.job_id is None:
                raise ValueError("A posting without a rubric still requires its job_id.")
        elif (self.job_id not in (None, self.rubric.job_id)
              or self.description not in (None, self.rubric.description)):
            raise ValueError("The rubric must match the posting and job description.")
        return self

    @property
    def posting_id(self) -> str:
        return self.rubric.job_id if self.rubric else self.job_id

    @property
    def job_description(self) -> str | None:
        return self.rubric.description if self.rubric else self.description


class ExportBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employer_id: NonEmpty | None = None
    postings: list[ExportedPosting]

    @model_validator(mode="after")
    def unique_postings(self) -> "ExportBundle":
        if len({posting.posting_id for posting in self.postings}) != len(self.postings):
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
                job_id=posting.posting_id,
                application_id=entry.application_id, candidate_name=entry.candidate_name,
                job_title=posting.title, job_description=posting.job_description,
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
    parser.add_argument("--hr-share", type=Path, default=os.getenv("JOBINJA_HR_SHARE") or None)
    args = parser.parse_args()

    try:
        items = load_bundle(args.manifest, employer_id=args.employer_id)
    except (OSError, ValueError):
        parser.error("Could not read the bundle. Check its schema and local resume paths.")

    provider = None
    block = None
    if args.openai_model:
        try:
            provider = OpenAIEvaluationProvider(args.openai_model)
        except OpenAIError:
            block = "Configure OPENAI_API_KEY and the approved OpenAI model, then rerun the import."
    try:
        report = collect_and_report(
            items, store=JsonApplicationStore(args.output_dir / "applications.json",
                                       legacy_employer_id=os.getenv("JOBINJA_LEGACY_EMPLOYER_ID")),
            resume_root=args.output_dir / "resumes", report_path=args.output_dir / "report.xlsx",
            provider=provider, evaluation_block=block, hr_share=args.hr_share,
        )
    except RunInProgress:
        parser.exit(1, "An import is already running.\n")
    except (OSError, InvalidStore, ValueError):
        parser.exit(1, "Import interrupted. Check the saved records, local files, and job descriptions.\n")
    print(report)


if __name__ == "__main__":
    main()
