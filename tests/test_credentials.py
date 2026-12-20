import os

import pytest

from jobinja.credentials import CredentialError, employer_credentials


@pytest.fixture(autouse=True)
def clear_environment(monkeypatch):
    for name in ("JOBINJA_USERNAME", "JOBINJA_PASSWORD", "JOBINJA_CREDENTIAL_DOCX"):
        monkeypatch.delenv(name, raising=False)


def test_environment_credentials_require_a_complete_pair(monkeypatch):
    assert employer_credentials() == (None, None)
    monkeypatch.setenv("JOBINJA_USERNAME", "synthetic-user")
    with pytest.raises(CredentialError, match="both"):
        employer_credentials()
    monkeypatch.setenv("JOBINJA_PASSWORD", "synthetic-password")
    assert employer_credentials() == ("synthetic-user", "synthetic-password")


def test_document_credential_source_is_rejected_without_reading_it(tmp_path, monkeypatch):
    secret_document = tmp_path / "do-not-read.docx"
    secret_document.write_bytes(b"not a credential source")
    monkeypatch.setenv("JOBINJA_CREDENTIAL_DOCX", str(secret_document))
    with pytest.raises(CredentialError, match="Document-based employer credential loading is disabled"):
        employer_credentials()
    # The file is intentionally not opened, parsed, or copied.
    assert secret_document.read_bytes() == b"not a credential source"
