from unittest.mock import Mock

import pytest
from playwright.sync_api import Error
from pydantic import ValidationError

from jobinja.browser_agent import BrowserContract, Control, _browser_error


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
