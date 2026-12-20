#!/usr/bin/env python3
"""Run the employer browser on the authorized operator's machine."""

import argparse
import getpass
import os
from pathlib import Path
import sys

REPOSITORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY))

try:
    from playwright.sync_api import Error as PlaywrightError
    from pydantic import ValidationError

    from jobinja.browser_agent import BrowserAccessError, BrowserContract, EmployerBrowser, PANEL, chromium, open_page
    from jobinja.credentials import CredentialError, employer_credentials
    from jobinja.evaluation import NO_PROVIDER_EVALUATION_BLOCK
    from jobinja.browser_pilot import PilotInput, collect_clicked_resume
    from jobinja.employer_collection import (
        EmployerAuthenticationRequired, EmployerCollectionError, collect_employer,
    )
    from jobinja.private_directory import PrivateDirectoryError, private_directory
    from jobinja.storage import JsonApplicationStore
except ModuleNotFoundError:
    print("Install requirements-browser.txt before running this command.", file=sys.stderr)
    raise SystemExit(2) from None


def default_state() -> Path:
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            raise BrowserAccessError("LOCALAPPDATA is unavailable. Set an approved private state directory.")
        return Path(local) / "JobInja"
    return Path.home() / ".local" / "share" / "JobInja"


def outside_repo(path: Path) -> Path:
    try:
        resolved = path.resolve()
        inside = resolved.is_relative_to(REPOSITORY) or any(
            (parent / ".git").exists() for parent in (resolved, *resolved.parents)
        )
    except (OSError, RuntimeError):
        raise BrowserAccessError("Could not resolve the configured private path.") from None
    if inside:
        raise BrowserAccessError("Keep browser state and the UI contract outside the repository.")
    return path


def positive_int(value: str) -> int:
    result = int(value)
    if result < 1:
        raise argparse.ArgumentTypeError("Use a positive integer.")
    return result


def run() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("probe", "login", "status", "inspect", "collect", "pilot"))
    parser.add_argument("--contract", type=Path, help="Private JSON of verified employer controls")
    parser.add_argument("--state-dir", type=Path, help="Private directory outside the repository")
    parser.add_argument("--chromium", default=os.getenv("JOBINJA_CHROMIUM") or None, help="Path to an approved system Chromium executable")
    parser.add_argument("--job-id", help="Restrict collection to one approved posting")
    parser.add_argument("--pilot-file", type=Path, help="Private JSON for one operator-approved application")
    parser.add_argument("--limit", type=positive_int, help="Maximum applicant details to open")
    parser.add_argument("--confirm-authorized", action="store_true",
                        help="Confirm Bontech and Jobinja permit these collection actions")
    parser.add_argument("--auto-login", action="store_true")
    parser.add_argument("--headless", action="store_true")
    args = parser.parse_args()
    if args.auto_login and (args.command not in ("login", "collect") or not args.contract):
        parser.error("--auto-login requires login or collect and --contract")
    if args.headless and (args.command == "pilot" or (args.command == "login" and not args.auto_login)):
        parser.error("Interactive sign-in requires a visible browser")

    def credentials():
        user, secret = employer_credentials()
        if not args.headless:
            user = user or input("Employer username: ")
            secret = secret or getpass.getpass("Employer password: ")
        return user, secret

    try:
        if os.environ.get("PWDEBUG") or os.environ.get("DEBUG"):
            raise BrowserAccessError("Disable browser debug logging before opening an employer session.")
        state = outside_repo(args.state_dir or default_state())
        contract = None
        if args.contract is not None:
            contract = BrowserContract.model_validate_json(
                outside_repo(args.contract).read_text(encoding="utf-8")
            )
        pilot = None
        if args.command in ("collect", "pilot") and not args.confirm_authorized:
            raise BrowserAccessError("Confirm employer and vendor permission before collection.")
        if args.command == "pilot":
            if contract is not None:
                raise BrowserAccessError("Use status to verify a contract separately from the supervised pilot.")
            if args.pilot_file is None:
                raise BrowserAccessError("Supply the private metadata file for the approved test application.")
            pilot = PilotInput.model_validate_json(
                outside_repo(args.pilot_file).read_text(encoding="utf-8")
            )
        if args.command == "collect":
            if contract is None or contract.navigation is None or not contract.navigation.approved_rubrics:
                raise BrowserAccessError("Collection requires verified navigation and approved rubrics.")
            if args.job_id is not None:
                if args.job_id not in contract.navigation.approved_rubrics:
                    raise BrowserAccessError("The chosen posting is outside the approved list.")
                contract.navigation.posting_descriptions = {
                    args.job_id: contract.navigation.job_description(args.job_id),
                }
                contract.navigation.rubrics = {
                    key: rubric for key, rubric in contract.navigation.rubrics.items() if key == args.job_id
                }
                if contract.approved_applicants is not None:
                    contract.approved_applicants = {args.job_id: contract.approved_applicants[args.job_id]}
        if args.command not in ("probe", "login", "pilot") and not args.auto_login and not (state / "browser-profile").is_dir():
            raise EmployerAuthenticationRequired("Login required. Run the login command first.")
        if args.command not in ("probe", "login", "pilot") and contract is None:
            raise BrowserAccessError("Session unverified. Supply a contract with an observed protected page.")

        state = private_directory(state)
        with chromium(state, executable_path=args.chromium, headless=args.headless) as (context, page):
            if args.command == "probe":
                open_page(page, PANEL)
                print("Chromium reached the employer panel with certificate verification enabled.")
                print("This probe makes no authentication attempt.")
                return 0
            if pilot is not None:
                open_page(page, PANEL)
                print("Sign in directly in Chromium with the authorized account if needed.")
                print("Open the approved test application in the same Chromium tab. Do not download yet.")
                input("Press Enter here when the approved application is open: ")
                collect_clicked_resume(
                    page, selection=pilot, data_dir=state / "pilot-data",
                    arm=lambda: print("Now click that application's CV download control.", flush=True),
                )
                print("One operator-selected CV was captured, validated, extracted, and reported in pilot-data.")
                return 0
            if args.command == "login" and not args.auto_login:
                open_page(page, PANEL)
                print("Sign in directly in Chromium with the authorized account.")
                print("Complete any verification yourself. Keep Chromium open until prompted.")
                input("Press Enter here when sign-in is complete: ")
                if contract is None:
                    print("Browser profile saved. Authentication is unverified without a protected-page check.")
                    return 2

            agent = EmployerBrowser(context, page, contract, limit=args.limit)
            if args.auto_login:
                agent.sign_in(credentials, interactive=not args.headless, progress=print)
            else:
                agent.verify_session()
            print("Authentication verified on the configured protected employer page.")
            if args.command == "inspect":
                visible = sum(link.is_visible() for link in page.get_by_role("link").all())
                print(f"Visible links on the protected page: {visible}.")
                if contract.navigation is not None:
                    print("Verified postings control: " + ("visible." if agent.has_postings_link() else "unavailable."))
                print("Applicant names, URLs, and browser storage are omitted.")
            if args.command == "collect":
                data_dir = state / "employer-data"
                employer_id = os.getenv("JOBINJA_EMPLOYER_ID")
                if contract.employer_id and employer_id and contract.employer_id != employer_id:
                    raise BrowserAccessError("The employer ID differs from the verified browser configuration.")
                collect_employer(
                    lambda: agent, data_dir=data_dir, rubrics=contract.navigation.approved_rubrics,
                    employer_id=contract.employer_id or employer_id,
                    legacy_employer_id=os.getenv("JOBINJA_LEGACY_EMPLOYER_ID"),
                    evaluation_block=NO_PROVIDER_EVALUATION_BLOCK,
                )
                records = JsonApplicationStore(
                    data_dir / "applications.json",
                    legacy_employer_id=os.getenv("JOBINJA_LEGACY_EMPLOYER_ID"),
                ).records()
                print("Updated employer-data/applications.csv")
                print(f"Browser downloads completed this scan: {agent.downloads_completed}.")
                print(f"Applicants without a permitted, supported CV action: {agent.missing_resume_actions}.")
                print(f"Saved records with extracted text: {sum(record.extracted_text is not None for record in records)}.")
                print(f"Saved records needing attention: {sum(record.review_issue is not None for record in records)}.")
                print("The private JSON snapshot and workbook are in employer-data.")
        return 0
    except EmployerAuthenticationRequired:
        print("Login required or expired. Use visible Chromium to sign in or complete verification.", file=sys.stderr)
    except (BrowserAccessError, CredentialError, PrivateDirectoryError, EmployerCollectionError) as error:
        print(error, file=sys.stderr)
    except (OSError, EOFError, KeyboardInterrupt, ValidationError, PlaywrightError):
        print("The browser operation stopped. Check local setup and the verified UI contract.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(run())
