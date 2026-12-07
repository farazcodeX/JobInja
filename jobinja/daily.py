"""Run the same employer scan from the dashboard or the scheduled API."""
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile

from jobinja.browser_agent import BrowserContract, EmployerBrowser, chromium
from jobinja.collection import file_digest
from jobinja.credentials import employer_credentials
from jobinja.employer_collection import collect_employer
from jobinja.private_directory import private_directory
from jobinja.resume import resolve_archived_resume
from jobinja.storage import JsonApplicationStore, jobinja_key


def publish(data, destination, records):
    """Publish only linked originals and the workbook to an existing HR directory."""
    root = destination.resolve(strict=True)
    if root.is_relative_to(data) or data.is_relative_to(root):
        raise ValueError("Separate private state and HR output.")
    files = []
    for record in records:
        source = resolve_archived_resume(data / "resumes", record.resume_path)
        if record.resume_path and not source:
            raise OSError("Missing archived original. Restore it before publication.")
        if source:
            expected = source.stem.partition("-")[2]
            if expected and file_digest(source) != expected:
                raise OSError("Archived original failed its digest check.")
            files.append(source)
    files.append(data / "report.xlsx")
    for source in files:
        target = root / source.relative_to(data)
        for parent in target.relative_to(root).parents:
            folder = root / parent
            if folder.is_symlink() or folder.is_junction():
                raise ValueError("Unexpected shared folder redirect.")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() or target.is_junction():
            raise ValueError("Unexpected publication redirect.")
        digest = file_digest(source)
        if target.exists() and source != data / "report.xlsx":
            if file_digest(target) != digest:
                raise OSError("Conflicting shared original. Review before retrying.")
            continue
        with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temp = Path(stream.name)
        try:
            shutil.copyfile(source, temp)
            if file_digest(temp) != digest:
                raise OSError("Shared copy failed verification.")
            if os.name == "posix":
                temp.chmod(0o640)
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)


def run_daily(data_dir, contract_path, state_dir, provider=None, shared=None, *,
              employer_id=None, legacy_employer_id=None, resume=False):
    if os.getenv("DEBUG") or os.getenv("PWDEBUG"):
        raise ValueError("Disable browser debugging.")
    contract = BrowserContract.model_validate_json(Path(contract_path).read_text(encoding="utf-8"))
    if not contract.navigation or not contract.navigation.rubrics:
        raise ValueError("Configure employer navigation and job descriptions.")
    state = private_directory(Path(state_dir))
    data = private_directory(data_dir)
    if shared:
        root = Path(shared).resolve(strict=True)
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
    with chromium(state, executable_path=os.getenv("JOBINJA_CHROMIUM"), headless=True) as (context, page):
        agent = EmployerBrowser(context, page, contract)
        agent.sign_in(employer_credentials)
        collect_employer(lambda: agent, data_dir=data, rubrics=contract.navigation.rubrics,
                         provider=provider, employer_id=employer_id, legacy_employer_id=legacy_employer_id,
                         skip_completed_downloads=resume)
    if expected is not None and {jobinja_key(employer_id, *pair) for pair in agent.observed_applicants} != expected:
        raise ValueError("Some approved test applications were absent.")
    configured_postings = set(contract.navigation.rubrics)
    matched_postings = configured_postings.intersection(agent.observed_postings)
    if matched_postings != configured_postings or (
        scope is None and matched_postings != agent.observed_postings
    ):
        raise ValueError("Review new or missing employer postings.")
    with store.run():
        records = store.records()
        if expected is not None and {
            r.application.key for r in records
        } != expected:
            raise ValueError("The saved applications do not match the approved test scope.")
        if shared:
            publish(data, Path(shared), records)
    return sum(bool(r.review_issue or not r.evaluation or
                    not resolve_archived_resume(data / "resumes", r.resume_path)) for r in records)
