"""Import a local, normalized bundle prepared from an authorized export."""

import argparse
import errno
from datetime import datetime
from functools import partial
import os
from pathlib import Path
import shutil

from pydantic import BaseModel, ConfigDict, model_validator

from jobinja.collection import CollectedApplication, collect_and_report, file_digest
from jobinja.evaluation import (
    EvaluationError, JobRubric, NO_PROVIDER_EVALUATION_BLOCK, NonEmpty,
    load_rubric_approvals, rubric_approval_reason,
)
from jobinja.private_directory import private_directory
from jobinja.evaluation_access import saved_evaluation_block_reason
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
            if relative.is_absolute():
                raise ValueError("Resume paths must stay inside the export bundle directory.")
            candidate = root / relative
            try:
                candidate.stat()
            except OSError as error:
                # Missing originals remain a recoverable intake state; loops and other
                # filesystem errors are invalid manifest paths.
                if error.errno != errno.ENOENT:
                    raise ValueError("Invalid resume path in export bundle.") from None
            try:
                original = candidate.resolve()
            except (OSError, RuntimeError, ValueError):
                raise ValueError("Invalid resume path in export bundle.") from None
            if not original.is_relative_to(root):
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


def manifest_evaluation_block(
    items, model: str | None, approvals_path: str | None, *, employer_id: str | None = None,
) -> str | None:
    """Require an active provider and exact employer-scoped HR approval."""
    if not model:
        return NO_PROVIDER_EVALUATION_BLOCK
    try:
        approvals = load_rubric_approvals(approvals_path)
    except EvaluationError as error:
        return str(error)
    rubrics = tuple(item.rubric for item in items if item.rubric is not None)
    if employer_id is None:
        identities = {item.application.employer_id for item in items}
        employer_id = next(iter(identities)) if len(identities) == 1 else None
    return rubric_approval_reason(
        rubrics, employer_id=employer_id, provider="openai", model=model, approvals=approvals,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("data/jobinja"))
    parser.add_argument("--employer-id", default=os.getenv("JOBINJA_EMPLOYER_ID"))
    parser.add_argument("--openai-model", help="Enable evaluation with an approved OpenAI model")
    parser.add_argument("--hr-share", type=Path, default=os.getenv("JOBINJA_HR_SHARE") or None)
    args = parser.parse_args()

    try:
        data_dir = private_directory(args.output_dir)
    except ValueError:
        parser.error("The output directory must be a private per-user directory without redirected paths.")

    try:
        items = load_bundle(args.manifest, employer_id=args.employer_id)
    except (OSError, ValueError):
        parser.error("Could not read the bundle. Check its schema and local resume paths.")

    provider = None
    block = manifest_evaluation_block(
        items, args.openai_model, os.getenv("JOBINJA_RUBRIC_APPROVALS"),
        employer_id=args.employer_id,
    )
    if args.openai_model and block is None:
        try:
            from openai import OpenAIError
            from jobinja.openai_provider import OpenAIEvaluationProvider
            provider = OpenAIEvaluationProvider(args.openai_model)
        except ImportError:
            block = "Install the pinned OpenAI SDK and configure the approved model before evaluation."
        except OpenAIError:
            block = "Configure OPENAI_API_KEY and the approved OpenAI model, then rerun the import."
    store = JsonApplicationStore(data_dir / "applications.json",
                                 legacy_employer_id=os.getenv("JOBINJA_LEGACY_EMPLOYER_ID"))

    def source_block(record):
        if record.requires_external_authorization and os.getenv("JOBINJA_BROWSER_AI_AUTHORIZED") != "1":
            return "External evaluation of CVs awaits explicit HR authorization."
        return None

    def authorize_evaluation(record, rubric, actual_provider):
        if reason := source_block(record):
            return reason
        application = record.application
        try:
            bundle = ExportBundle.model_validate_json(args.manifest.read_text(encoding="utf-8"))
            employer = bundle.employer_id or args.employer_id
            current = next((p.rubric for p in bundle.postings if p.posting_id == application.job_id), None)
            if (not employer or employer != application.employer_id
                    or (args.employer_id and args.employer_id != employer)
                    or current != rubric or (actual_provider.name, actual_provider.model) != ("openai", args.openai_model)):
                return "The employer, rubric or provider/model changed; evaluation remains blocked."
            return rubric_approval_reason((current,), employer_id=employer, provider="openai", model=args.openai_model,
                approvals=load_rubric_approvals(os.getenv("JOBINJA_RUBRIC_APPROVALS")))
        except (EvaluationError, OSError, ValueError):
            return "The current HR rubric or approval registry is invalid; evaluation remains blocked."

    def approved_report_records():
        rows = store.records()
        bundle = ExportBundle.model_validate_json(args.manifest.read_text(encoding="utf-8"))
        employer = bundle.employer_id or args.employer_id
        if args.employer_id and employer != args.employer_id:
            raise InvalidStore("Manifest employer differs from the configured account.")
        rubrics = {posting.rubric.job_id: posting.rubric for posting in bundle.postings if posting.rubric}
        try:
            approvals = load_rubric_approvals(os.getenv("JOBINJA_RUBRIC_APPROVALS"))
            error = False
        except EvaluationError:
            approvals, error = {}, True
        if employer and any(row.application.key[0].startswith("jobinja:")
                            and row.application.key[0] != f"jobinja:{employer}" for row in rows):
            raise InvalidStore("Use separate private data directories for different employers.")
        return tuple(row.model_copy(update={"evaluation_blocked_reason": source_block(row) or saved_evaluation_block_reason(
            row, rubrics=rubrics, approvals=approvals, active_provider="openai" if args.openai_model else None,
            active_model=args.openai_model, active_employer_id=employer, approval_registry_error=error,
        )}) if row.evaluation is not None else row for row in rows)

    try:
        approved_report_records()  # Reject a conflicting existing store before importing.
        report = collect_and_report(
            items, store=store,
            resume_root=data_dir / "resumes", report_path=data_dir / "report.xlsx",
            provider=provider, evaluation_block=block, hr_share=args.hr_share,
            report_records=approved_report_records, evaluation_authorizer=authorize_evaluation,
        )
    except RunInProgress:
        parser.exit(1, "An import is already running.\n")
    except (OSError, InvalidStore, ValueError):
        parser.exit(1, "Import interrupted. Check the saved records, local files, and job descriptions.\n")
    print(report)


if __name__ == "__main__":
    main()
