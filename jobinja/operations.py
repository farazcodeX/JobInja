"""Read-only operational diagnostics; never run provider, employer or sharing operations.

Every report field is constructed from fixed codes, not configuration values,
exception messages, application records, environment values or filesystem paths.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, UTC
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import json
import os
import stat
import shutil
import sys
import tempfile
import time
from typing import Callable

from jobinja.health import (
    _redirected, browser_contract_status, browser_runtime_status,
    employer_session_status, n8n_status,
)
from jobinja.private_directory import directory_accessible, private_directory
from jobinja.publication import publication_destination
from jobinja.resume import MAX_RESUME_BYTES

MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024
CORE_PACKAGES = {
    "Flask": "3.1.3", "Werkzeug": "3.1.9", "pydantic": "2.14.4",
    "PyMuPDF": "1.26.7", "lxml": "6.2.1", "python-docx": "1.2.0",
    "openpyxl": "3.1.5",
}
STATES = frozenset({"READY", "DEGRADED", "BLOCKED", "NOT_CONFIGURED",
                    "DISABLED", "ACTION_REQUIRED", "NOT_VERIFIED"})
# These are stable machine-readable categories, not exception messages.
# UI translates them. The support report contains only these allowlisted values.
CHECKS = {
    "runtime": ("application", True),
    "dependencies": ("dependency", True),
    "storage": ("storage", True),
    "snapshots": ("storage", True),
    "archive": ("storage", True),
    "pdf": ("parsing", True),
    "docx": ("parsing", True),
    "excel": ("export", True),
    "browser": ("browser", False),
    "employer": ("browser", False),
    "session": ("browser", False),
    "provider": ("provider", False),
    "rubric": ("approval", False),
    "approval": ("approval", False),
    "external_authorization": ("approval", False),
    "share": ("integration", False),
    "n8n": ("integration", False),
    "backup": ("storage", False),
    "restore": ("storage", False),
}
REASONS = frozenset({
    "runtime_supported", "runtime_non_target", "runtime_unsupported",
    "dependencies_match", "dependencies_missing", "dependencies_mismatch",
    "private_accessible", "unsafe_or_unwritable", "new_archive", "snapshot_valid",
    "storage_near_capacity", "storage_capacity_exhausted", "storage_capacity_unverified",
    "snapshot_invalid", "snapshot_limit", "document_probe_required", "document_dependency_missing",
    "browser_dependency_missing", "browser_path_invalid", "browser_not_selected",
    "browser_installed_unverified", "browser_channel_unverified", "browser_missing",
    "contract_valid_unverified", "contract_invalid", "manifest_unverified", "employer_missing", "manual_only",
    "session_unverified", "session_missing", "session_invalid",
    "demo_isolated", "provider_missing", "provider_dependency_missing",
    "gemini_unverified", "openai_unverified", "rubric_missing", "rubric_invalid",
    "rubric_available", "approval_valid", "approval_missing_or_invalid",
    "approval_registry_invalid", "authorization_missing", "authorization_enabled",
    "optional_missing", "share_invalid", "share_unverified", "n8n_invalid",
    "n8n_unverified", "backup_invalid", "backup_unverified", "restore_unverified",
})


@dataclass(frozen=True)
class Result:
    check: str
    state: str
    reason: str

    def __post_init__(self):
        if self.check not in CHECKS or self.state not in STATES or self.reason not in REASONS:
            raise ValueError("Unknown diagnostic code")

    def public(self) -> dict:
        category, required = CHECKS[self.check]
        return {"id": self.check, "category": category, "required": required,
                "state": self.state, "reason": self.reason}


def _installed(package: str) -> str | None:
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def _safe_file(path: Path, *, optional: bool = True) -> bool:
    """Check path type and cap the amount offered to existing schema validators."""
    if _redirected(path):
        raise ValueError("Redirected diagnostic resource")
    try:
        info = path.stat()
    except FileNotFoundError:
        if optional:
            return False
        raise
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Diagnostic resource is not a regular file")
    if info.st_size > MAX_SNAPSHOT_BYTES:
        raise OverflowError("Diagnostic resource exceeds the inspection budget")
    return True


def _private_existing(path: Path) -> bool:
    # Do not let private_directory() create a missing directory for a check.
    try:
        if _redirected(path) or not path.is_dir():
            return False
        private_directory(path, create=False)
        return directory_accessible(path)
    except (OSError, ValueError, RuntimeError):
        return False


def _storage_capacity(path: Path) -> tuple[str, str]:
    """Classify filesystem headroom; metadata only, not a write or quota probe."""
    try:
        usage = shutil.disk_usage(path)
        if usage.total <= 0 or not 0 <= usage.free <= usage.total:
            return "NOT_VERIFIED", "storage_capacity_unverified"
        if usage.free == 0:
            return "BLOCKED", "storage_capacity_exhausted"
        # Warn at 10% remaining or when a single maximum-size original could
        # exhaust the available space. This is a diagnostic, not a reservation.
        if usage.free * 10 <= usage.total or usage.free <= MAX_RESUME_BYTES:
            return "DEGRADED", "storage_near_capacity"
        return "READY", "private_accessible"
    except (OSError, ValueError, RuntimeError):
        return "NOT_VERIFIED", "storage_capacity_unverified"


def inspect_browser(binary: str | None, channel: str | None) -> tuple[str, str]:
    if not _installed("playwright"):
        return "BLOCKED", "browser_dependency_missing"
    configured = browser_runtime_status(binary, channel)
    if configured == "unavailable":
        return "BLOCKED", "browser_path_invalid"
    if binary:
        return "NOT_VERIFIED", "browser_installed_unverified"
    if channel:
        # A recognized channel is configuration only; do not launch or claim installed.
        return "NOT_VERIFIED", "browser_channel_unverified"
    # Browser collection uses Playwright's default Chromium when no override is set.
    # Inspect the package's platform-specific executable without starting a browser
    # or driver process. The official Playwright launch test is intentionally opt-in.
    try:
        import importlib.util
        spec = importlib.util.find_spec("playwright")
        package = Path(spec.origin).parent / "driver" / "package"
        config = json.loads((package / "browsers.json").read_text(encoding="utf-8"))
        chromium = next(row for row in config["browsers"] if row["name"] == "chromium")
        if "PLAYWRIGHT_BROWSERS_PATH" in os.environ:
            value = os.environ["PLAYWRIGHT_BROWSERS_PATH"]
            cache = package / ".local-browsers" if value == "0" else Path(value).expanduser()
        elif os.name == "nt":
            cache = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "ms-playwright"
        elif sys.platform == "darwin":
            cache = Path.home() / "Library" / "Caches" / "ms-playwright"
        else:
            cache = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))) / "ms-playwright"
        root = cache / f"chromium-{chromium['revision']}"
        candidates = [
            root / "chrome-linux64/chrome", root / "chrome-linux/chrome",
            root / "chrome-win64/chrome.exe", root / "chrome-win/chrome.exe",
            root / "chrome-mac/Chromium.app/Contents/MacOS/Chromium",
            root / "chrome-mac-arm64/Chromium.app/Contents/MacOS/Chromium",
            root / "chrome-mac-x64/Chromium.app/Contents/MacOS/Chromium",
        ]
        if any(browser_runtime_status(str(path), None) == "configured" for path in candidates):
            return "NOT_VERIFIED", "browser_installed_unverified"
        # Unknown browser layout/revision is not proof of missing installation.
        return "ACTION_REQUIRED", "browser_not_selected"
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
        return "NOT_VERIFIED", "browser_not_selected"


def report(config: dict, data_dir: Path, *, store_paths: tuple[Path, ...],
           validate_stores: Callable[[], None], rubric_context: Callable[[], tuple],
           rubric_rows: Callable[[], list[dict]]) -> dict:
    """Bounded local checks. Optional remote services are never contacted."""
    results: list[Result] = []

    def add(check, state, reason):
        results.append(Result(check, state, reason))

    def local(check, probe, success, failure, *, fail_state="BLOCKED"):
        try:
            ok = probe()
        except Exception:
            ok = False
        add(check, "READY" if ok else fail_state, success if ok else failure)

    demo = bool(config.get("DEMO_MODE"))
    if sys.version_info[:2] == (3, 13):
        add("runtime", "READY", "runtime_supported")
    elif sys.version_info >= (3, 12):
        add("runtime", "DEGRADED", "runtime_non_target")
    else:
        add("runtime", "BLOCKED", "runtime_unsupported")

    installed = {name: _installed(name) for name in CORE_PACKAGES}
    if not all(installed.values()):
        add("dependencies", "BLOCKED", "dependencies_missing")
    elif installed != CORE_PACKAGES:
        add("dependencies", "DEGRADED", "dependencies_mismatch")
    else:
        add("dependencies", "READY", "dependencies_match")

    storage_ok = _private_existing(data_dir)
    add("storage", *(_storage_capacity(data_dir) if storage_ok else
                     ("BLOCKED", "unsafe_or_unwritable")))
    try:
        if not storage_ok:
            raise ValueError("Storage unavailable")
        for path in store_paths:
            _safe_file(path)
        validate_stores()
    except OverflowError:
        add("snapshots", "NOT_VERIFIED", "snapshot_limit")
    except Exception:
        add("snapshots", "BLOCKED", "snapshot_invalid")
    else:
        add("snapshots", "READY", "snapshot_valid")
    archive = data_dir / "resumes"
    if not storage_ok or _redirected(archive):
        add("archive", "BLOCKED", "unsafe_or_unwritable")
    elif not archive.exists():
        add("archive", "ACTION_REQUIRED", "new_archive")
    else:
        # The archive is inside the verified private data root; it need not have
        # an independent ACL. Reject redirects and probe the actual subdirectory.
        local("archive", lambda: not _redirected(archive) and directory_accessible(archive),
              "private_accessible", "unsafe_or_unwritable")
    # GET diagnostics never create synthetic documents or write a probe file.
    # The explicitly confirmed isolated demo probe verifies these behaviors.
    for kind, package in (("pdf", "PyMuPDF"), ("docx", "python-docx"), ("excel", "openpyxl")):
        add(kind, "NOT_VERIFIED" if installed[package] else "BLOCKED",
            "document_probe_required" if installed[package] else "document_dependency_missing")
    add("browser", *inspect_browser(os.getenv("JOBINJA_CHROMIUM") or None,
                                    os.getenv("JOBINJA_BROWSER_CHANNEL") or None))

    if demo:
        for check in ("employer", "session", "provider", "rubric", "approval",
                      "external_authorization", "share", "n8n", "backup", "restore"):
            add(check, "DISABLED", "demo_isolated")
    else:
        contract, manifest = config.get("EMPLOYER_CONTRACT"), config.get("MANIFEST")
        if contract:
            try:
                valid = _safe_file(Path(contract), optional=False) and browser_contract_status(contract) == "configured"
            except Exception:
                valid = False
            add("employer", "NOT_VERIFIED" if valid else "BLOCKED",
                "contract_valid_unverified" if valid else "contract_invalid")
        elif manifest:
            # Validating the import bundle may inspect applicant data; defer to the
            # dedicated import workflow instead of opening it in a diagnostic probe.
            try:
                exists = _safe_file(Path(manifest), optional=False)
            except Exception:
                exists = False
            add("employer", "NOT_VERIFIED" if exists else "BLOCKED",
                "manifest_unverified" if exists else "contract_invalid")
        else:
            add("employer", "NOT_CONFIGURED", "manual_only")
        session = employer_session_status(config.get("BROWSER_STATE"))
        add("session", *{
            "requires_verification": ("NOT_VERIFIED", "session_unverified"),
            "not_configured": ("NOT_CONFIGURED", "session_missing"),
            "unavailable": ("BLOCKED", "session_invalid"),
        }[session])

        gemini, openai = config.get("GEMINI_MODEL"), config.get("OPENAI_MODEL")
        if not ((gemini and os.getenv("GEMINI_API_KEY")) or (openai and os.getenv("OPENAI_API_KEY"))):
            add("provider", "NOT_CONFIGURED", "provider_missing")
        elif openai and not _installed("openai"):
            add("provider", "BLOCKED", "provider_dependency_missing")
        else:
            add("provider", "NOT_VERIFIED", "gemini_unverified" if gemini else "openai_unverified")

        registry = config.get("RUBRIC_APPROVALS")
        registry_state = "missing"
        if registry:
            try:
                from jobinja.evaluation import load_rubric_approvals
                if _safe_file(Path(registry)):
                    load_rubric_approvals(registry)
                    registry_state = "valid"
            except Exception:
                registry_state = "invalid"
        try:
            # Check only bounded, non-redirected sources before invoking the
            # same current version/identity validator as the existing HR APIs.
            for path in (contract, manifest, *store_paths):
                if path:
                    _safe_file(Path(path), optional=path not in (contract, manifest))
            rubrics, _ = rubric_context()
        except Exception:
            add("rubric", "BLOCKED", "rubric_invalid")
            add("approval", "BLOCKED", "approval_registry_invalid" if registry_state == "invalid" else "approval_missing_or_invalid")
        else:
            add("rubric", "READY" if rubrics else "NOT_CONFIGURED",
                "rubric_available" if rubrics else "rubric_missing")
            if registry_state == "invalid":
                add("approval", "BLOCKED", "approval_registry_invalid")
            elif registry_state == "missing" or not rubrics:
                add("approval", "ACTION_REQUIRED", "approval_missing_or_invalid")
            else:
                try:
                    rows = rubric_rows()
                    valid = bool(rows) and all(row.get("approval_status") == "approved" for row in rows)
                except Exception:
                    valid = False
                add("approval", "READY" if valid else "ACTION_REQUIRED",
                    "approval_valid" if valid else "approval_missing_or_invalid")
        allowed = bool(config.get("BROWSER_AI_AUTHORIZED"))
        add("external_authorization", "READY" if allowed else "ACTION_REQUIRED",
            "authorization_enabled" if allowed else "authorization_missing")

        share = config.get("HR_SHARE")
        if not share:
            add("share", "NOT_CONFIGURED", "optional_missing")
        else:
            try:
                target = publication_destination(data_dir, Path(share), config.get("BROWSER_STATE"))
                # No temporary write to a configured shared destination.
                valid = directory_accessible(target)
            except Exception:
                valid = False
            add("share", "NOT_VERIFIED" if valid else "BLOCKED",
                "share_unverified" if valid else "share_invalid")
        n8n = n8n_status(os.getenv("JOBINJA_N8N_URL"))
        add("n8n", *{"not_configured": ("NOT_CONFIGURED", "optional_missing"),
                    "unavailable": ("BLOCKED", "n8n_invalid"),
                    "requires_verification": ("NOT_VERIFIED", "n8n_unverified")}[n8n])
        backup = os.getenv("JOBINJA_BACKUP_DIR")
        if not backup:
            add("backup", "NOT_CONFIGURED", "optional_missing")
        else:
            try:
                target = publication_destination(data_dir, Path(backup), config.get("BROWSER_STATE"))
                valid = _private_existing(target)
            except Exception:
                valid = False
            add("backup", "NOT_VERIFIED" if valid else "BLOCKED",
                "backup_unverified" if valid else "backup_invalid")
        # Never infer backup/restore success from a configured path or existing archives.
        add("restore", "NOT_VERIFIED", "restore_unverified")

    return {"schema_version": 1, "mode": "demo" if demo else "real",
            "checked_at": datetime.now(UTC).isoformat(), "network_checked": False,
            "python": list(sys.version_info[:3]),
            "platform": "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux" if sys.platform.startswith("linux") else "other",
            "packages": [{"name": name, "expected": expected,
                          "state": "READY" if installed[name] == expected else "DEGRADED" if installed[name] else "BLOCKED"}
                         for name, expected in CORE_PACKAGES.items()],
            "checks": [item.public() for item in results]}


def support_report(result: dict) -> dict:
    """Strict reconstruction, not serialization of arbitrary diagnostic details."""
    timestamp = datetime.fromisoformat(result["checked_at"])
    if timestamp.utcoffset() is None:
        raise ValueError("Diagnostic timestamp must include a timezone")
    runtime = result["python"]
    platform = result["platform"]
    if len(runtime) != 3 or any(type(n) is not int or not 0 <= n < 1000 for n in runtime):
        raise ValueError("Invalid runtime version")
    if platform not in ("windows", "linux", "macos", "other"):
        raise ValueError("Invalid platform")
    packages = []
    for item in result["packages"]:
        name, state = item["name"], item["state"]
        if name not in CORE_PACKAGES or state not in ("READY", "DEGRADED", "BLOCKED"):
            raise ValueError("Invalid dependency status")
        packages.append({"name": name, "expected": CORE_PACKAGES[name], "state": state})
    return {"schema_version": 1, "mode": "demo" if result["mode"] == "demo" else "real",
            "checked_at": timestamp.astimezone(UTC).isoformat(), "network_checked": False,
            "python": list(runtime), "platform": platform, "packages": packages,
            "checks": [Result(item["id"], item["state"], item["reason"]).public()
                       for item in result["checks"]]}


def demo_smoke(scratch: Path | None = None) -> dict:
    """Check the real offline demo in a newly-created disposable directory."""
    from jobinja.demo import create_demo_app
    from jobinja.storage import JsonApplicationStore
    from jobinja.resume import resolve_archived_resume
    from openpyxl import load_workbook
    results = {key: False for key in ("pdf", "docx", "persistence", "duplicates", "excel", "history", "isolation", "browser_reporting")}
    try:
        with tempfile.TemporaryDirectory(prefix="jobinja-smoke-", dir=scratch) as directory:
            root = Path(directory) / "demo"
            app = create_demo_app(root)
            store = JsonApplicationStore(root / "demo-applications.json")
            records = store.records()
            for item in records:
                original = resolve_archived_resume(root / "resumes", item.resume_path)
                if original and original.suffix in (".pdf", ".docx"):
                    results[original.suffix[1:]] = bool(item.extracted_text and item.current_evaluation)
            with app.test_client() as client:
                response = client.post("/api/scan")
                if response.status_code != 202:
                    raise RuntimeError("Demo scan did not start")
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    current = client.get(response.headers["Location"]).get_json()
                    if current.get("status") != "running":
                        results["history"] = current.get("status") == "completed" and current.get("source") == "demo"
                        break
                    time.sleep(.025)
                if not results["history"]:
                    raise RuntimeError("Demo scan was not completed")
            second = create_demo_app(root)
            after = store.records()
            results["duplicates"] = len(records) == len(after) == 2 and {r.application.key for r in records} == {r.application.key for r in after}
            results["persistence"] = all(r.extracted_text and r.current_evaluation for r in after) and len(after) == 2
            with second.test_client() as client:
                results["history"] &= bool(client.get("/api/scans").json["scans"])
                diagnostics = client.get("/api/operations").json
                browser = next(row for row in diagnostics["checks"] if row["id"] == "browser")
                results["browser_reporting"] = browser["state"] in STATES and browser["reason"] in REASONS and not diagnostics["network_checked"]
            book = load_workbook(root / "report.xlsx", read_only=True, data_only=True)
            try:
                results["excel"] = book.active.max_row == 3 and all(book.active[f"E{i}"].value == 100 for i in (2, 3))
            finally:
                book.close()
            results["isolation"] = all(r.application.source == "fixture" for r in after) and not (root / "applications.json").exists()
    except Exception:
        # Report only fixed outcome fields, never an exception or record.
        pass
    return {"schema_version": 1, "mode": "synthetic", "checks": results,
            "passed": all(results.values()), "checked_at": datetime.now(UTC).isoformat()}


def browser_probe(binary: str | None, channel: str | None) -> bool:
    """Explicit local-only launch probe. No persistent profile or network page."""
    try:
        from playwright.sync_api import sync_playwright
        if browser_runtime_status(binary, channel) == "unavailable":
            return False
        with sync_playwright() as pw:
            with pw.chromium.launch(executable_path=binary, channel=channel, timeout=5000,
                                    args=["--disable-background-networking", "--disable-component-update",
                                          "--no-first-run"],
                                    env={k: v for k, v in os.environ.items()
                                         if not k.startswith(("JOBINJA_", "GEMINI_", "OPENAI_"))}) as browser:
                context = browser.new_context(offline=True)
                context.route("**/*", lambda route: route.abort())
                page = context.new_page()
                page.set_content("<title>JobInja local probe</title>", timeout=3000)
                return page.title() == "JobInja local probe"
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-check", action="store_true", help="Explicit offline browser launch probe")
    parser.add_argument("--chromium", default=os.getenv("JOBINJA_CHROMIUM") or None)
    parser.add_argument("--demo-smoke", action="store_true", help="Run isolated synthetic fixture")
    parser.add_argument("--scratch", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.browser_check == args.demo_smoke:
        parser.error("Choose exactly one diagnostic")
    result = ({"passed": browser_probe(args.chromium, os.getenv("JOBINJA_BROWSER_CHANNEL") or None),
               "mode": "offline_browser", "checked_at": datetime.now(UTC).isoformat()}
              if args.browser_check else demo_smoke(args.scratch))
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
