"""Read employer credentials only from secure runtime environment injection."""

import os


class CredentialError(ValueError):
    """The configured credential source is incomplete or unsafe."""


def employer_credentials() -> tuple[str | None, str | None]:
    """Return an injected credential pair; never parse credentials from project documents.

    Interactive operator sign-in is handled by the browser CLI with getpass.
    """
    if os.getenv("JOBINJA_CREDENTIAL_DOCX"):
        raise CredentialError(
            "Document-based employer credential loading is disabled. Remove that setting "
            "and rotate any password previously stored in a document."
        )

    username = os.getenv("JOBINJA_USERNAME")
    password = os.getenv("JOBINJA_PASSWORD")
    if username or password:
        if not (username and password):
            raise CredentialError("Set both employer credential variables.")
        return username, password
    return None, None
