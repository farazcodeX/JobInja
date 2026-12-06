# Native employer collection implementation status

## Current status

`feat/native-employer-collection` starts from `chore/final-release-readiness` at
`d6bd329aac8ec26891dd2c6c0ccb039b8571d90f`. It includes a Playwright runner for
operator-assisted login, a supervised one-CV pilot, and collection using a
verified UI contract. The browser flow passed synthetic tests. The Codex Cloud
probe of `https://panel.jobinja.ir/` returned CONNECT 403 and origin status 000.
The cloud's enforced egress policy did not include the employer panel. Real
Jobinja sign-in, listing navigation, and downloads remain unverified.

## Implemented and verified with synthetic data

- The [browser runner](JOBINJA_BROWSER_RUNNER.md) reuses a dedicated Chromium
  profile. A protected-page check verifies the session against an observed
  route and authenticated control. The supervised pilot captures one
  operator-selected download without a UI contract. Automated collection needs
  verified navigation controls and only visits applicant details for approved
  postings. The loopback fixture exercises expiry, challenges, role-based
  navigation, and PDF and DOCX downloads.
- `jobinja/employer_collection.py` accepts a caller-supplied authorized-session
  factory. The normalized interface covers paginated postings, paginated
  applicants, and streamed resume attachments. The collector visits applicants
  only for posting IDs in the approved rubric map, rejects repeated cursors, and
  keeps distinct posting-scoped application identities. The session closes on
  success and failure. A session-expiry or challenge signal requires action by
  the authorized operator.
- The collector validates allowed filename extensions, content types, a file
  signature or DOCX archive structure, and bounded byte and expansion limits
  before publishing. It rejects unsafe filenames and symbolic links in place
  of archive and store paths. Copies land in a private data directory, with
  transient bytes cleaned up at the end of each item and the end of the run.
  The existing archive writer verifies digests and publishes atomically.
- The existing pipeline handles extraction, JSON, reporting, and download
  checkpoints. A validated vendor digest can avoid downloading a previously
  saved attachment again. Without verified digest metadata, the collector
  reads the current attachment to detect changes and cleans up the transient
  copy. A changed attachment after successful extraction flags review and
  preserves the previous original and processing data. The separate
  `jobinja-employer` source namespace avoids asserting that native identifiers
  match earlier bundle IDs.
- The employer entry point runs without an LLM. Existing local manifest,
  Flask, and n8n behavior remains available. The unchanged protected Flask
  routes can serve the resulting private store when explicitly configured to
  read it. Flask and n8n scans still use the local manifest.
- `tests/test_employer_collection.py` exercises both formats, pagination,
  deduplication, checkpoint retry after a truncated transfer, changed bytes,
  digest mismatch, malformed files, path safety, session cleanup, sanitized
  errors, secret-free artifacts, the Git ignore rules, and authorization on a
  real synthetic archived CV.

## Credential, session, and retention requirements

Bontech must rotate any secret previously shared in a chat, screenshot, or
document before live use. The operator enters the replacement only through the
approved sign-in page and completes any MFA or CAPTCHA. Bontech and Jobinja
must approve any browser automation. The browser profile can persist the
vendor session locally and must remain in private storage. The runner omits
cookies, tokens, signed URLs, candidate identifiers, and resume contents from
diagnostic output. The [operator guide](JOBINJA_BROWSER_RUNNER.md#login-and-verify)
describes sign-out, verification, and local profile removal. Confirm vendor
logout, revocation, and expiry behavior before production use.

Configure a private store per employer and have Bontech set its archive/report
retention period and deletion owner in the storage policy. On expiry the owner
must remove the affected applicant records and all corresponding archive
versions, expire backups on the approved schedule, and regenerate Excel to
remove the associated rows and links. Stage files have a single-item
lifetime. Production archive deletion is an operator procedure. Retention
approval and verification in Bontech's storage environment remain pending.
Bontech must separately approve provider access and applicant-data handling
before enabling evaluation of real resumes.

## Reproduce the offline verification

From the repository root with Python 3.12 and an activated virtual environment:

```sh
python -m pip install -r requirements-verification.txt
python -m pip check
python -m pytest -q
PYTHONPATH=. JOBINJA_TEST_CHROMIUM=/usr/bin/chromium python tests/browser_employer_fixture.py -v
```

Use the browser fixture command above with system Chromium on Linux. For
Playwright-managed Chromium, install it with `python -m playwright install chromium`
and omit `JOBINJA_TEST_CHROMIUM`. The full suite passed **124 tests**, including
16 employer collector tests, and **seven** separate loopback Chromium checks passed.
Windows ACL and file locking code still require verification on Windows.

## Live acceptance checklist

1. Confirm with Bontech and Jobinja which account, network, download hosts,
   and test posting may be used. Verify whether opening an applicant or
   downloading a resume changes its status.
2. Have an authorized operator sign in and use the supervised pilot to capture
   an actual approved PDF or DOCX. Confirm the original, JSON record, and Excel
   row. Repeat for the same application and confirm one logical record.
3. Configure the observed UI contract. Confirm `status` succeeds for the signed-in
   profile and fails after sign-out or expiry. Run `collect` for the approved
   posting with a one-applicant limit. Verify the posting/application mapping,
   original download, protected dashboard download, and repeat-run behavior.
4. Verify Bontech's storage and retention controls and review any vendor side
   effects before connecting native collection to a scheduled workflow. Approval
   for external evaluations and the n8n dependency review are separate release
   gates.
