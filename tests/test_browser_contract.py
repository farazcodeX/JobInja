from unittest.mock import MagicMock, Mock

import pytest
from playwright.sync_api import Error
from pydantic import ValidationError

from jobinja.browser_agent import BrowserAccessError, BrowserContract, Control, _browser_error, chromium


def test_label_and_test_id_locators():
    root = Mock()
    assert Control(label="fixture").find(root) is root.get_by_label.return_value
    root.get_by_label.assert_called_once_with("fixture", exact=True)
    assert Control(test_id="fixture").find(root) is root.get_by_test_id.return_value
    root.get_by_test_id.assert_called_once_with("fixture")


def test_reject_ambiguous_locators_and_incomplete_scope():
    with pytest.raises(ValidationError):
        Control(role="link", test_id="fixture")
    with pytest.raises(ValidationError):
        BrowserContract(protected_url="/protected", authenticated=Control(role="navigation"),
                        approved_applicants={"posting": {"applicant"}})


def test_certificate_failure_is_distinct_and_redacted():
    message = str(_browser_error(Error("net::ERR_CERT_AUTHORITY_INVALID fixture-private-url")))
    assert "certificate" in message and "fixture-private-url" not in message


@pytest.mark.parametrize(("detail", "expected"), [
    ("browser exited", "Check the installed executable"),
    ("process_singleton_posix.cc:297] socket() failed: Operation not permitted", "profile socket"),
])
def test_browser_launch_failure_identifies_runtime_and_redacts_details(tmp_path, monkeypatch, detail, expected):
    runtime = MagicMock()
    launch = runtime.__enter__.return_value.chromium.launch_persistent_context
    launch.side_effect = Error(f"{detail} (private-profile-path)")
    monkeypatch.setattr("jobinja.browser_agent.sync_playwright", lambda: runtime)
    monkeypatch.delenv("JOBINJA_BROWSER_CHANNEL", raising=False)
    with pytest.raises(BrowserAccessError, match="Chromium could not start") as failure:
        with chromium(tmp_path, executable_path="broken-browser", headless=True):
            pytest.fail("A failed launch must not establish a browser session")
    assert expected in str(failure.value)
    assert "private-profile-path" not in str(failure.value)
    launch.assert_called_once()
