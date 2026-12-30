"""Operational readiness classification without exposing configuration secrets."""

import os
from pathlib import Path
from urllib.parse import urlsplit

from jobinja.private_directory import directory_accessible, private_directory


def _redirected(path: Path) -> bool:
    absolute = Path(os.path.abspath(os.fspath(path)))
    cursor = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink() or cursor.is_junction():
            return True
    return False


def browser_contract_status(value: str | os.PathLike[str] | None) -> str:
    if not value:
        return "not_configured"
    try:
        path = Path(value)
        if _redirected(path) or not path.is_file():
            return "unavailable"
        from jobinja.browser_agent import BrowserContract
        BrowserContract.model_validate_json(path.read_text(encoding="utf-8"))
    except Exception:
        return "unavailable"
    return "configured"


def browser_runtime_status(binary: str | None, channel: str | None) -> str:
    if binary and channel:
        return "unavailable"
    if binary:
        try:
            path = Path(binary)
            if _redirected(path) or not path.is_file():
                return "unavailable"
            return "configured" if os.name == "nt" or os.access(path, os.X_OK) else "unavailable"
        except (OSError, RuntimeError, ValueError):
            return "unavailable"
    if channel is None:
        return "not_configured"
    return "configured" if channel in {"chrome", "msedge"} else "unavailable"


def employer_session_status(value: str | os.PathLike[str] | None) -> str:
    if not value:
        return "not_configured"
    try:
        state = Path(value)
        profile = state / "browser-profile"
        if _redirected(state) or _redirected(profile):
            return "unavailable"
        if not state.exists():
            return "unavailable"
        if not state.is_dir():
            return "unavailable"
        if not profile.exists():
            return "not_configured"
        if not profile.is_dir():
            return "unavailable"
        private_directory(profile, create=False)
    except (OSError, RuntimeError, ValueError):
        return "unavailable"
    # A profile on disk is not proof of an authenticated employer session.
    return "requires_verification"


def backup_destination_status(value: str | os.PathLike[str] | None) -> str:
    if not value:
        return "not_configured"
    path = Path(value)
    if _redirected(path) or not path.is_dir():
        return "unavailable"
    try:
        private_directory(path, create=False)
    except (OSError, ValueError):
        return "unavailable"
    return "requires_verification" if directory_accessible(path) else "unavailable"


def n8n_status(value: str | None) -> str:
    if not value:
        return "not_configured"
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme == "https" and bool(parsed.hostname)
            and parsed.username is None and parsed.password is None
            and not parsed.query and not parsed.fragment
        )
    except ValueError:
        valid = False
    if not valid:
        return "unavailable"
    # URL configuration does not prove DNS, TLS, credential, or API connectivity.
    return "requires_verification"


def hr_rubric_status(rows: list[dict]) -> str:
    if not rows:
        return "not_configured"
    return "available" if all(row.get("approval_status") == "approved" for row in rows) else "blocked"
