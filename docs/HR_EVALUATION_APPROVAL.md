# HR approval and Gemini evaluation configuration

This document defines the release gate for sending real employer CV text to an external Gemini model. It does not grant approval by itself. Bontech's authorized HR, privacy, and technical owners must complete and retain the approval record before enabling browser-mode AI evaluation.

## 1. Safe default

Browser-mode AI evaluation is disabled unless this exact environment value is set:

```dotenv
JOBINJA_BROWSER_AI_AUTHORIZED=0
```

The API reads the flag as enabled only when its value is exactly `1`. Values such as `true`, `yes`, or an empty string do not enable it. The default must remain `0` in developer machines, CI, and newly provisioned deployments.

When browser intake is configured and the flag is not `1`, JobInja still collects and archives authorized CVs, but passes no external evaluation provider to the collection pipeline and records an explicit evaluation-blocked reason. A score must remain blank.

## 2. What the organization must approve

Before changing the flag to `1`, record all of the following:

- The legal/business basis and internal authorization for processing candidate CV data.
- Explicit authorization to transmit extracted CV text to Google Gemini for evaluation.
- The approved Google Cloud project/account and the approved Gemini model identifier.
- The owner of the Gemini API key and the private deployment secret-management location.
- The HR-approved rubric version for every posting that will be evaluated.
- Confirmation that the rubric is based only on job-related criteria and excludes protected or irrelevant personal characteristics.
- The human-review process. The model output is decision support, not an automatic accept/reject decision.

The evaluator currently redacts email addresses and Iranian mobile-number patterns before constructing the Gemini request. This is not full anonymization: candidate names, work history, education, and other resume text can remain. Approval must therefore cover transmission of the remaining extracted CV text.

## 3. Rubric requirements

A score is only available when the browser contract includes a `navigation.rubrics` entry for the exact posting ID. A `posting_descriptions` entry alone is sufficient to collect/extract a CV but is **not** a scoring rubric.

Each rubric must:

- Have `job_id` equal to the exact Jobinja posting ID.
- Have a non-empty, HR-controlled `version`.
- Contain the exact job description currently shown for that posting.
- Contain unique criterion IDs.
- Give every criterion a job-related requirement.
- Assign positive integer weights whose sum is exactly 100.

Illustrative schema only — the placeholders below are not an approved or deployable rubric:

```json
{
  "navigation": {
    "rubrics": {
      "<EXACT_JOB_POSTING_ID>": {
        "job_id": "<EXACT_JOB_POSTING_ID>",
        "version": "<HR_APPROVED_VERSION>",
        "description": "<EXACT_CURRENT_JOB_DESCRIPTION>",
        "criteria": [
          {
            "id": "<CRITERION_ID_1>",
            "requirement": "<HR_APPROVED_JOB_RELATED_REQUIREMENT>",
            "weight": 60
          },
          {
            "id": "<CRITERION_ID_2>",
            "requirement": "<HR_APPROVED_JOB_RELATED_REQUIREMENT>",
            "weight": 40
          }
        ]
      }
    }
  }
}
```

The actual browser contract also requires its observed navigation controls, posting/applicant listing selectors, download control, authenticated-state selector, and protected URL. Do not copy placeholder selectors into production. Maintain the contract in a private file referenced by `JOBINJA_EMPLOYER_CONTRACT`; do not commit a live contract containing private employer URLs, applicant scope, or secrets.

## 4. Exact rubric approval registry

A structurally valid rubric is not automatically an HR-approved rubric. Before the API may send a real CV to Gemini or OpenAI for scoring, `JOBINJA_RUBRIC_APPROVALS` must point to a private JSON file that approves the exact job ID, rubric version, rubric fingerprint, provider and model. The registry must be controlled by the HR/technical approvers and must not be committed to Git.

Example schema (the values below are placeholders, not an approval):

```json
{
  "schema_version": 2,
  "approvals": [
    {
      "employer_id": "<EXACT_EMPLOYER_ACCOUNT_ID>",
      "job_id": "<EXACT_JOB_POSTING_ID>",
      "version": "<HR_APPROVED_VERSION>",
      "fingerprint": "<64_LOWERCASE_HEX_SHA256>",
      "provider": "gemini",
      "model": "<HR_APPROVED_GEMINI_MODEL_ID>",
      "approved_by": "<AUTHORIZED_HR_APPROVER>",
      "approved_at": "2026-12-01T10:00:00Z",
      "expires_at": "2027-01-01T00:00:00Z",
      "revoked_at": null
    }
  ]
}
```

Calculate the fingerprint from the exact rubric payload that will be deployed; do not copy a fingerprint from an earlier description or edit the rubric after approval:

```bash
python -c 'import json; from pathlib import Path; from jobinja.evaluation import JobRubric; r=JobRubric.model_validate(json.loads(Path("rubric.json").read_text())); print(r.job_id, r.version, r.fingerprint)'
```

The API requires an exact match for all six values: `employer_id`, `job_id`, `version`, `fingerprint`, `provider`, and `model`. The employer ID must match the configured employer account and the employer identity embedded in the manifest or browser contract. Missing or conflicting employer identity blocks evaluation. Any change to employer, posting, criteria, weights, description, version, provider or model invalidates the approval match and blocks external evaluation until HR approves the new record. Registry schema v1 is intentionally rejected because it did not bind approvals to an employer; reissue approvals as schema v2 after HR review rather than auto-migrating them. The registry requires timezone-aware `approved_at` and private POSIX file permissions. Optional `expires_at` and `revoked_at` fields must also be timezone-aware when present; expiry must follow approval, and revocation cannot precede approval. An approval is blocked before its effective time, at/after expiry, or whenever `revoked_at` is set. To re-approve an identical tuple after revocation, replace the revoked registry row with a new approval record after the required HR review. Keep the registry outside the repository and outside public HR shares.

For browser intake, the registry is an additional gate: `JOBINJA_BROWSER_AI_AUTHORIZED=1` is still required to authorize external processing of real employer CV text. For manifest intake, the registry itself records the HR approval for the specific provider/model and rubric; do not add a record until the data-transfer authorization is also complete. If the registry is absent, invalid, stale or does not include every configured rubric that is to be scored, collection may continue but scoring remains blocked. Never replace a missing approval with a provisional or invented score.

## 5. How scoring works

1. The application extracts text from the archived original CV.
2. Email addresses and Iranian mobile-number patterns are redacted before the provider request.
3. Gemini returns a structured Persian summary, a one-sentence reason, and one evidence assessment per rubric criterion.
4. Python validates the JSON schema, exact criterion set, and that each quoted evidence string occurs in the supplied resume text.
5. Python calculates the score using the HR-approved criterion weights. Gemini is instructed not to generate a numeric score.
6. Criteria with insufficient evidence are listed as missing evidence. The score is a weighted evidence score, not a probability of job performance.
7. The result remains for human review.

Missing model configuration, API key, rubric, or explicit browser-AI authorization must not be converted into a score of zero. The record should remain pending/blocked with an actionable reason. A genuine provider or schema failure is an evaluation failure and must remain distinguishable from a completed evaluation.

## 6. Private configuration

Inject these values through Railway's private service Variables (or an equivalent secret manager). Never add actual values to `.env.example`, a checked-in `.env`, workflow JSON, screenshots, issue comments, or chat.

```dotenv
JOBINJA_GEMINI_MODEL=<HR_APPROVED_GEMINI_MODEL_ID>
GEMINI_API_KEY=<SECRET_FROM_PRIVATE_SECRET_MANAGER>
JOBINJA_RUBRIC_APPROVALS=<PRIVATE_APPROVAL_REGISTRY_PATH>
JOBINJA_BROWSER_AI_AUTHORIZED=1
```

Keep the following configuration private as well:

```dotenv
JOBINJA_EMPLOYER_CONTRACT=<PRIVATE_CONTRACT_PATH>
JOBINJA_BROWSER_STATE=<PRIVATE_BROWSER_PROFILE_PATH>
JOBINJA_EMPLOYER_ID=<AUTHORIZED_EMPLOYER_ID>
```

The browser state/profile is an authentication secret. Do not export it into Git or an HR share. Only the exact contract/rubric file should be changed by an authorized technical operator after HR approval.

## 7. Pre-enable checklist

- [ ] HR owner has approved external processing of real candidate CV text.
- [ ] Privacy/legal owner has confirmed the applicable basis and retention rules.
- [ ] Gemini model identifier is approved and recorded.
- [ ] Gemini API key is stored only in Railway private Variables.
- [ ] Each target posting has an exact-description, versioned rubric.
- [ ] `JOBINJA_RUBRIC_APPROVALS` contains an exact fingerprint approval for the provider and model being deployed.
- [ ] Each rubric has unique criteria and weights totaling 100.
- [ ] Browser contract posting IDs match rubric job IDs.
- [ ] A controlled fixture test passes with the same rubric schema.
- [ ] The authorized operator has confirmed the live employer session.
- [ ] The HR owner has explicitly approved the first real-CV evaluation.

For browser intake, only after all applicable checks are complete should the technical owner set `JOBINJA_BROWSER_AI_AUTHORIZED=1`. Keep it at `0` if any approval or rubric is missing. Manifest intake uses the exact provider/model/rubric registry and must not be enabled until the registry and data-transfer approval are complete.

## 8. Approval record (complete outside source control)

| Approval | Name / role | Decision | Date | Reference |
| --- | --- | --- | --- | --- |
| HR owner |  | Pending |  |  |
| Privacy/legal owner |  | Pending |  |  |
| Gemini model / data-transfer owner |  | Pending |  |  |
| Technical deployment owner |  | Pending |  |  |

Do not put candidate data, credentials, or the private employer contract in this approval record.


### Remaining live acceptance (26 December 2026)

The [current evidence](evidence/REMAINING_LIVE_ACCEPTANCE_2026-12-26.md) preserves the successful genuine Gemini synthetic-only intake. That test does not grant authorization for transfer of real applicant information. Original private CV acceptance must run with AI disabled, and no new production HR approval has been recorded.
