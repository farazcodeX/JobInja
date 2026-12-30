# Deployment integrity — repository engineering evidence (2026-12-29)

This repository-facing record covers code, static configuration, and synthetic test results. Account-specific deployment observations and operational identifiers remain in the separately retained owner-only audit. This document does not establish a live release.

## Changes and behavior

- New authenticated GET /api/system/provenance reports a fixed schema with real/demo mode, environment classification, revision, revision status and source. Only full 40-hex Railway-reported Git SHA is accepted. Missing and malformed values are explicit; Demo never inherits real deployment identity. Existing bearer/loopback access rules and no-store headers apply.
- GET readiness, legacy system health, operations and support diagnostics use read-only path/access metadata instead of temporary file writes. Readiness validates persisted scan history without triggering recovery and checks rubric revisions. Legacy health model field remains present but redacts arbitrary configured value; backup destination is not asserted writable. Operations document checks express installed-versus-functionally-verified status; opt-in isolated synthetic POST probes remain separate. Persian diagnostic reason labels and browser fixtures reflect this.
- CPython .python-version targets 3.13, consistent with existing CI. Railpack configured version overrides take precedence. Existing production launcher validates token/absolute existing directory, uses Gunicorn; a browser dependency pin is not a guarantee of executable installation or clean-image reproducibility.
- CI continues to use contents:read; no deployment commands or credentials. Both Linux and Windows jobs record checked-out SHA and compare the GitHub event SHA; pull requests verify actual synthetic merge parents against event base/head. A push tests the pushed SHA; PR CI tests the merge checkout. New Windows scope includes integrity and health regressions.
- scripts/release_verification.py has a context command and a separately invoked runtime verification command; rejects redirects, invalid/missing identity, mismatched SHA or mode, unsafe origins, invalid payload and authentication failures. Token uses environment, not argument or output. The verifier checks reported identity, not independent source attestation.
- No changes to backup/restore code, applicant-data behavior, HR automation, scheduling, credentials, or deployment mutations. Existing production startup can perform recovery independently of health GETs. Release decisions remain separate.
- SOURCE_SHA256SUMS.txt checks changed and new source files.

## Verified local tests

- CPython 3.13.5, pytest 9.2.0: full Linux suite 464 passed, 6 skipped (before final small health-redaction and fixture vocabulary change). Final focused deployment/health/operations/API suite 98 passed.
- Five opt-in or unavailable private-input skips: two explicit live Gemini acceptance parametrizations, an opt-in real Gemini request, an opt-in real OpenAI request, and one private original not supplied. Sixth skip: actual Chromium executable unavailable locally.
- Attempt with invalid Chromium wrapper had one browser acceptance failure (executable absent), 464 passed, 5 skipped; rerun without unavailable executable completed. Browser Operations Center launch likewise blocked by missing executable. No local browser/responsive/AX acceptance claimed.
- Synthetic actual Gunicorn startup through production launcher, missing-token and relative-root rejection, HTTP liveness/readiness/identity: PASS. Separate local launcher clean-install smoke exited before readiness in this environment; not claimed passed.
- pip check, demo dependency pins, Python compileall, Node syntax, Bash/sh syntax and tracked file checksums passed.
- GitHub exact-head Linux/Windows jobs must be checked independently on the PR; local results are not GitHub CI. No native Windows host used locally.

## Verification command (manual, for a separately authorized target)

```sh
python scripts/release_verification.py runtime --origin https://your-authorized-service.example --expected-sha FULL_COMMIT_SHA --environment production
```

Set the existing API token securely as JOBINJA_API_TOKEN in the caller's environment. Do not put credentials in the command line or logs. Do not use a manually fabricated revision to make the check pass. Provider-reported Git metadata may be absent on non-GitHub-triggered deployments. A missing or mismatched revision is not successful release verification.

References: [Railway Git variables](https://docs.railway.com/variables/reference#git-variables), [GitHub autodeploy documentation](https://docs.railway.com/deployments/github-autodeploys), [Railpack Python](https://railpack.com/languages/python/). Green CI, HTTP availability and deployed source identity are distinct evidence gates. Owner must independently verify provider settings and actual runtime source before release.

## Review

Review only on the dedicated feature branch; no merge or deployment action is included. Verify both jobs and exact checkout context. Existing manual CV validation and Persian regression work remains separate. Account-specific audit is retained privately.

## 30 December synchronization

The PR candidate integrates reviewed main `f4d04c2e35b9a28c1d218ab5fcdc9f346170c45a` (including PRs #43 and #46) and preserves the original provenance and diagnostic changes. The overlapping browser fixture combines asynchronous revalidation coverage with the updated read-only diagnostic vocabulary. The checksum conflict is resolved by recalculating the complete existing manifest inventory, including both branches' additions. No application changes from the reviewed main were discarded.

The CI workflow updates checkout to v5, setup-python to v6, setup-node to v5, and upload-artifact to v6, whose official action metadata specifies Node 24. Checkout no longer persists Git credentials. Repository token permissions remain contents:read; no deployment commands, production secrets or provider credentials are installed. Compatibility must be established by the exact published head's complete Linux and Windows CI, not historical runs.

The infrastructure connection, source trigger, runtime source and data recovery remain independently gated. Provider metadata confirms an existing production service bound to the repository and main, but does not prove an enabled trigger or the application's active persistence root. No backup or restore is claimed. The deployed revision predates the backup utility; its compatible live locks, root, other writers and private independent destination must be verified before an approved capture. No production operations are authorized by this document.

Review-ready engineering and production-release authorization are distinct. Owner review/merge, exact post-merge CI, integration verification, independently verified recovery and explicit production-action approval are required before rollout. The account-level report remains private.
