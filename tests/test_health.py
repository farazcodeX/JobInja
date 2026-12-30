import json
import os

from jobinja.health import (
    backup_destination_status,
    browser_contract_status,
    browser_runtime_status,
    employer_session_status,
    hr_rubric_status,
    n8n_status,
)
from jobinja.private_directory import private_directory


def test_browser_contract_is_validated_without_exposing_its_contents(tmp_path):
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({
        "protected_url": "https://panel.jobinja.ir/employer",
        "authenticated": {"role": "heading", "name": "Employer dashboard"},
    }), encoding="utf-8")
    assert browser_contract_status(None) == "not_configured"
    assert browser_contract_status(contract) == "configured"
    contract.write_text("{", encoding="utf-8")
    assert browser_contract_status(contract) == "unavailable"


def test_browser_runtime_reports_conflicts_and_invalid_channels(tmp_path):
    assert browser_runtime_status(None, None) == "not_configured"
    assert browser_runtime_status(None, "chrome") == "configured"
    assert browser_runtime_status(None, "unknown") == "unavailable"
    assert browser_runtime_status("/missing/chromium", None) == "unavailable"
    executable = tmp_path / "chromium"
    executable.write_text("synthetic executable marker", encoding="utf-8")
    executable.chmod(0o700)
    assert browser_runtime_status(str(executable), None) == "configured"
    assert browser_runtime_status(str(executable), "chrome") == "unavailable"


def test_employer_profile_requires_authentication_verification(tmp_path):
    state = private_directory(tmp_path / "browser-state")
    assert employer_session_status(None) == "not_configured"
    assert employer_session_status(state) == "not_configured"
    private_directory(state / "browser-profile")
    assert employer_session_status(state) == "requires_verification"


def test_backup_destination_is_private_but_write_not_verified(tmp_path):
    assert backup_destination_status(None) == "not_configured"
    assert backup_destination_status(tmp_path / "missing") == "unavailable"
    backup = private_directory(tmp_path / "backup")
    assert backup_destination_status(backup) == "requires_verification"


def test_n8n_url_requires_https_and_still_needs_live_verification():
    assert n8n_status(None) == "not_configured"
    assert n8n_status("http://n8n.example.test") == "unavailable"
    assert n8n_status("https://user:pass@n8n.example.test") == "unavailable"
    assert n8n_status("https://n8n.example.test/workflows?token=redacted") == "unavailable"
    assert n8n_status("https://n8n.example.test") == "requires_verification"


def test_hr_rubric_status_requires_every_current_approval():
    assert hr_rubric_status([]) == "not_configured"
    assert hr_rubric_status([{"approval_status": "approved"}]) == "available"
    assert hr_rubric_status([
        {"approval_status": "approved"}, {"approval_status": "blocked"},
    ]) == "blocked"



def test_health_paths_reject_redirected_parent_directories(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    contract = target / "contract.json"
    contract.write_text(json.dumps({
        "protected_url": "https://panel.jobinja.ir/employer",
        "authenticated": {"role": "heading", "name": "Employer dashboard"},
    }), encoding="utf-8")
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(target, target_is_directory=True)
    except OSError:
        import pytest
        pytest.skip("Symlink creation unavailable on this platform")
    assert browser_contract_status(alias / "contract.json") == "unavailable"
    assert backup_destination_status(alias) == "unavailable"


def test_n8n_health_rejects_malformed_url():
    assert n8n_status("https://[malformed") == "unavailable"
