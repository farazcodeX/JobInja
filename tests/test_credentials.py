from docx import Document
import pytest

from jobinja.credentials import CredentialError, employer_credentials


@pytest.fixture(autouse=True)
def clear_environment(monkeypatch):
    for name in ("JOBINJA_USERNAME", "JOBINJA_PASSWORD", "JOBINJA_CREDENTIAL_DOCX"):
        monkeypatch.delenv(name, raising=False)


def test_load_private_brief(tmp_path, monkeypatch):
    brief = tmp_path / "brief.docx"
    doc = Document()
    doc.add_paragraph("نام کاربری: synthetic-user")
    doc.add_paragraph(": رمز عبورsynthetic-value")
    doc.save(brief)
    monkeypatch.setenv("JOBINJA_CREDENTIAL_DOCX", str(brief))
    assert employer_credentials() == ("synthetic-user", "synthetic-value")
    monkeypatch.setenv("JOBINJA_USERNAME", "environment-user")
    with pytest.raises(CredentialError, match="both"):
        employer_credentials()
    monkeypatch.setenv("JOBINJA_PASSWORD", "environment-value")
    assert employer_credentials() == ("environment-user", "environment-value")


def test_reject_ambiguous_source(tmp_path, monkeypatch):
    brief = tmp_path / "brief.docx"
    doc = Document()
    doc.add_paragraph("نام کاربری: synthetic-user")
    doc.add_paragraph("رمز عبور: synthetic-value")
    doc.add_paragraph("رمز عبور: conflicting-value")
    doc.save(brief)
    monkeypatch.setenv("JOBINJA_CREDENTIAL_DOCX", str(brief))
    with pytest.raises(CredentialError) as error:
        employer_credentials()
    assert "synthetic" not in str(error.value)
