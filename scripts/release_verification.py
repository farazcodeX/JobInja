"""Non-deploying release evidence: checkout context or explicitly requested HTTP verification."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

# Permit direct use as python scripts/release_verification.py from a checkout.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobinja.provenance import normalize_revision


class VerificationError(Exception):
    """Fixed diagnostic message; never include origin, credentials or response body."""


def checkout_context(env, checked_out, parents=()):
    checkout = normalize_revision(checked_out)
    expected = normalize_revision(env.get("GITHUB_SHA"))
    event = env.get("GITHUB_EVENT_NAME")
    ref = env.get("GITHUB_REF", "")
    if not checkout or checkout != expected or event not in {"push", "pull_request"}:
        raise VerificationError("Checkout does not match the GitHub event SHA.")
    if not re.fullmatch(r"refs/(?:heads/[A-Za-z0-9._/-]+|pull/[0-9]+/merge|tags/[A-Za-z0-9._/-]+)", ref):
        raise VerificationError("Unexpected GitHub event ref.")
    evidence = {"checkout_sha": checkout, "event": event, "ref": ref}
    if event == "pull_request":
        try:
            path = Path(env["GITHUB_EVENT_PATH"])
            with path.open("rb") as stream:
                raw = stream.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError
            pr = json.loads(raw)["pull_request"]
            head, base = normalize_revision(pr["head"]["sha"]), normalize_revision(pr["base"]["sha"])
            if not head or not base or list(parents) != [base, head] or not re.fullmatch(r"refs/pull/[0-9]+/merge", ref):
                raise ValueError
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            raise VerificationError("Pull request event cannot establish tested merge context.") from None
        evidence.update(pr_head_sha=head, pr_base_sha=base, tested_sha_kind="pr_merge")
    else:
        if not ref.startswith(("refs/heads/", "refs/tags/")):
            raise VerificationError("Push event does not refer to a branch or tag.")
        evidence["tested_sha_kind"] = "push"
    return evidence


def context_command():
    try:
        actual = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        # Raw commit headers retain parent IDs even in a shallow GitHub checkout.
        raw = subprocess.check_output(["git", "cat-file", "-p", "HEAD"])
        parents = [line[7:].decode("ascii") for line in raw.split(b"\n\n", 1)[0].splitlines()
                   if line.startswith(b"parent ")]
    except (OSError, subprocess.SubprocessError):
        raise VerificationError("Cannot identify checked-out Git revision.") from None
    evidence = checkout_context(os.environ, actual, parents)
    output = json.dumps(evidence, sort_keys=True)
    print(output)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as stream:
            stream.write("### Tested checkout (not a deployment)\n\n```json\n" + output + "\n```\n")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise VerificationError("Redirect refused.")


def verify_response(payload, expected, environment):
    expected = normalize_revision(expected)
    if not expected or environment not in {"production", "other", "unknown"}:
        raise VerificationError("Expected revision or environment is invalid.")
    if not isinstance(payload, dict) or set(payload) != {
            "schema_version", "mode", "environment", "revision",
            "revision_status", "revision_source"}:
        raise VerificationError("Response is not the supported provenance schema.")
    if (type(payload["schema_version"]) is not int or payload["schema_version"] != 1
            or payload["mode"] != "real" or payload["environment"] != environment
            or payload["revision_status"] != "reported"
            or payload["revision_source"] != "railway_git_commit_sha"
            or payload["revision"] != expected):
        raise VerificationError("Runtime provenance does not match the expected release.")
    return {"matched": True, "revision": expected, "environment": environment,
            "evidence": "runtime_reported_metadata"}


def verify_http(origin, expected, token, *, environment="production"):
    if not normalize_revision(expected):
        raise VerificationError("Expected revision must be a full Git SHA.")
    if not token or not token.strip() or any(ord(c) < 33 or ord(c) > 126 for c in token):
        raise VerificationError("Set the existing API token securely in JOBINJA_API_TOKEN.")
    try:
        if not isinstance(origin, str) or any(c.isspace() or ord(c) < 33 for c in origin):
            raise ValueError
        parsed = urlsplit(origin)
        port = parsed.port
        if (not parsed.hostname or parsed.username is not None or parsed.password is not None
                or parsed.path not in ("", "/") or parsed.query or parsed.fragment
                or not (parsed.scheme == "https" or
                        parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"})):
            raise ValueError
        if port is not None and not 1 <= port <= 65535:
            raise ValueError
    except (ValueError, TypeError):
        raise VerificationError("Use an HTTPS origin or explicit loopback HTTP origin.") from None
    request = Request(origin.rstrip("/") + "/api/system/provenance",
                      headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
                      method="GET")
    try:
        with build_opener(NoRedirect()).open(request, timeout=10) as response:
            if response.status != 200 or response.headers.get_content_type() != "application/json":
                raise VerificationError("Provenance endpoint did not return JSON HTTP 200.")
            body = response.read(8193)
            if len(body) > 8192:
                raise VerificationError("Provenance response exceeds the inspection limit.")
            payload = json.loads(body)
    except (URLError, OSError, ValueError, TypeError):
        raise VerificationError("Provenance request or response could not be verified.") from None
    return verify_response(payload, expected, environment)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("context")
    check = commands.add_parser("runtime")
    check.add_argument("--origin", required=True)
    check.add_argument("--expected-sha", required=True)
    check.add_argument("--environment", choices=("production", "other", "unknown"), default="production")
    args = parser.parse_args()
    try:
        if args.command == "context":
            context_command()
        else:
            print(json.dumps(verify_http(args.origin, args.expected_sha, os.getenv("JOBINJA_API_TOKEN"),
                                         environment=args.environment), sort_keys=True))
    except (VerificationError, OSError) as exc:
        # OSError details can contain private paths; do not print them.
        print(str(exc) if isinstance(exc, VerificationError) else "Cannot save release evidence.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
