"""Small, authenticated deployment identity based on Railway-reported metadata."""
import os
import re

_REVISION = re.compile(r"[0-9a-fA-F]{40}", re.ASCII)


def normalize_revision(value: object) -> str | None:
    """Accept only a full commit SHA (no branch names, prefixes or arbitrary text)."""
    return value.lower() if isinstance(value, str) and _REVISION.fullmatch(value) and value != "0" * 40 else None


def deployment_identity(*, demo: bool) -> dict:
    # Demo deliberately ignores Railway metadata, including inherited variables.
    result = {"schema_version": 1, "mode": "demo" if demo else "real",
              "environment": "demo" if demo else "unknown",
              "revision": None, "revision_status": "unknown", "revision_source": None}
    if demo:
        return result
    raw = os.getenv("RAILWAY_GIT_COMMIT_SHA")
    revision = normalize_revision(raw)
    environment = os.getenv("RAILWAY_ENVIRONMENT_NAME")
    if environment:
        result["environment"] = "production" if environment == "production" else "other"
    if revision:
        result.update(revision=revision, revision_status="reported", revision_source="railway_git_commit_sha")
    elif raw:
        result["revision_status"] = "invalid"
    return result
