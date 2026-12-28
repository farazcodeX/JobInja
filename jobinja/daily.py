"""Run the same employer scan from the dashboard or the scheduled API."""
import os
from dataclasses import replace
from pathlib import Path

from jobinja.browser_agent import BrowserContract, EmployerBrowser, chromium
from jobinja.credentials import employer_credentials
from jobinja.employer_collection import collect_employer
from jobinja.intake_errors import IncompleteIntake
from jobinja.scans import summarize_scan
from jobinja.private_directory import private_directory
from jobinja.publication import publish as publish
from jobinja.storage import Checkpoint, JsonApplicationStore, jobinja_key


def run_daily(data_dir, contract_path, state_dir, provider=None, shared=None, *,
              employer_id=None, legacy_employer_id=None, resume=False, evaluation_block=None, rubric_snapshot=None, report_records=None,
              evaluation_authorizer=None):
    if os.getenv("DEBUG") or os.getenv("PWDEBUG"):
        raise ValueError("Disable browser debugging.")
    contract = BrowserContract.model_validate_json(Path(contract_path).read_text(encoding="utf-8"))
    if not contract.navigation or not contract.navigation.approved_rubrics:
        raise ValueError("Configure employer navigation and job descriptions.")
    if contract.employer_id and employer_id and contract.employer_id != employer_id:
        raise ValueError("The employer ID differs from the verified browser configuration.")
    employer_id = contract.employer_id or employer_id
    state = private_directory(Path(state_dir))
    data = private_directory(data_dir)
    if shared:
        root = Path(shared).resolve()
        if state.is_relative_to(root) or root.is_relative_to(state):
            raise ValueError("Keep browser state outside the HR share.")
    scope = contract.approved_applicants
    expected = {jobinja_key(employer_id, job, applicant)
                for job, ids in scope.items() for applicant in ids} if scope else None
    store = JsonApplicationStore(data / "applications.json", legacy_employer_id=legacy_employer_id)
    if expected is not None and any(
        r.application.key not in expected
        for r in store.records()
    ):
        raise ValueError("Use a separate private data directory for the approved acceptance scope.")
    rubrics = contract.navigation.approved_rubrics
    if rubric_snapshot is not None:
        if set(rubric_snapshot) != set(contract.navigation.rubrics):
            raise ValueError("Posting scope changed during approval.")
        rubrics = rubrics | rubric_snapshot
    configured_postings = set(rubrics)

    def validate_scope(records):
        if expected is not None and (
            {jobinja_key(employer_id, *pair) for pair in agent.observed_applicants} != expected
            or {record.application.key for record in records} != expected
        ):
            raise IncompleteIntake("The approved applications could not be collected.")
        matched = configured_postings.intersection(agent.observed_postings)
        if matched != configured_postings or (scope is None and matched != agent.observed_postings):
            raise IncompleteIntake("Review new or missing employer postings.")

    seen = set()
    reused = set()
    with chromium(state, executable_path=os.getenv("JOBINJA_CHROMIUM"), headless=True) as (context, page):
        agent = EmployerBrowser(context, page, contract)
        agent.sign_in(employer_credentials)
        collect_employer(
            lambda: agent, data_dir=data, rubrics=rubrics,
            provider=provider, employer_id=employer_id, legacy_employer_id=legacy_employer_id,
            skip_completed_downloads=resume, evaluation_block=evaluation_block,
            hr_share=Path(shared) if shared else None, validate_scope=validate_scope, seen=seen, reused=reused,
            report_records=report_records, evaluation_authorizer=evaluation_authorizer,
        )
    records = report_records() if report_records else store.records()
    counts = {
        "discovered": len(agent.observed_applicants),
        "transfers_completed": agent.downloads_completed,
        "reused": len(reused),
        "download_issues": sum(record.application.key in seen and record.issue is not None
                               and record.checkpoint == Checkpoint.DISCOVERED for record in records),
    }
    return replace(summarize_scan(records, data / "resumes", seen), collection_counts=counts)
