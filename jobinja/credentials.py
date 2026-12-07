"""Read employer credentials from the environment or an explicit private brief."""
import os
from pathlib import Path
import re


class CredentialError(ValueError):
    """The configured credential source is incomplete or unreadable."""


def employer_credentials():
    username = os.getenv("JOBINJA_USERNAME")
    password = os.getenv("JOBINJA_PASSWORD")
    if username or password:
        if not (username and password):
            raise CredentialError("Set both employer credential variables.")
        return username, password

    source = os.getenv("JOBINJA_CREDENTIAL_DOCX")
    if not source:
        return None, None
    try:
        from docx import Document

        path = Path(source).resolve(strict=True)
        if path.suffix.lower() != ".docx" or any(
            (parent / ".git").exists() for parent in path.parents
        ):
            raise ValueError
        fields = {"user": [], "password": []}
        for paragraph in Document(path).paragraphs:
            match = re.fullmatch(
                r"\s*[:：]?\s*(نام کاربری|رمز عبور)\s*[:：]?\s*(\S+)\s*",
                paragraph.text,
            )
            if match:
                label, value = match.groups()
                fields["user" if label == "نام کاربری" else "password"].append(value)
        if any(len(values) != 1 for values in fields.values()):
            raise ValueError
        return fields["user"][0], fields["password"][0]
    except Exception:
        raise CredentialError("Could not read one credential pair from the private employer brief.") from None
