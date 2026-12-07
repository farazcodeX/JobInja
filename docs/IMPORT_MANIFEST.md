# Manifest input

Place a project-defined JSON manifest next to the authorized originals. Use the actual posting ID, application ID, job description, and approved versioned rubric. Each resume path is relative to the manifest.

```json
{
  "employer_id": "synthetic-employer",
  "postings": [
    {
      "title": "Synthetic reporting role",
      "rubric": {
        "job_id": "posting-1",
        "version": "1",
        "description": "Build weekly reports.",
        "criteria": [{"id": "reports", "requirement": "Build reports", "weight": 100}]
      },
      "applications": [
        {
          "application_id": "application-1",
          "candidate_name": "Synthetic applicant",
          "resume_path": "originals/sample.pdf"
        }
      ]
    }
  ]
}
```

```sh
python -m jobinja.jobinja_export /path/to/manifest.json --output-dir data/jobinja
```

The import copies originals, extracts text, and produces `data/jobinja/report.xlsx`. For approved model evaluation through the dashboard or n8n, use the Flask provider settings in [the environment template](../.env.example). Rerun against the same output directory to resume. Keep the manifest entries for unfinished records. Unsupported or corrupt originals and evaluation errors are recorded for review. Saved originals and bundles belong in private storage.

If extraction failed or required review, supply the corrected resume under the same posting and application IDs, then rerun the import. A changed file is archived under a new name and retried on the existing record. The previous bytes stay in the archive. Resubmitting the same corrected file is safe. If extraction already succeeded and the incoming bytes differ, the record requires manual review and keeps the existing resume and evaluation. Resubmitting the archived version clears that conflict.

## Employer identity and legacy data

Use the same stable employer-account ID in manifest metadata and in the browser service's `JOBINJA_EMPLOYER_ID`. A manifest can inherit the configured ID. If it declares a different ID, the configured service rejects it. Applications are keyed by employer account, posting ID, and application ID. Intake methods are recorded separately.

Legacy inputs without an employer ID use a single-account namespace for compatibility. Use explicit IDs in every intake before combining data from separate accounts. For an existing v1 store known to belong to one account, set `JOBINJA_LEGACY_EMPLOYER_ID` to that account's stable ID **before the first write**, then use the same ID for new intake. If the old store mixed employers, separate or reconcile it using verified employer records before migrating because v1 has no account field.

The first write preserves the original store as a private `applications.json.v1.bak` and atomically installs v2. Reads already show one row per canonical identity. Migration keeps the most advanced checkpoint, the available application date, and intake provenance. When legacy copies disagree, the row is marked for review and the backup and original files remain available for reconciliation.

To archive and extract a posting before HR approves its rubric, supply the real `job_id` and available `description` on the posting and omit `rubric`. The Excel score stays blank and the evaluation status shows the missing configuration. Add the approved rubric to the same posting identity and scan again. For a previously scored record whose rubric changed, its old assessment stays in private storage and the reports hold the score for review.

Both Flask intake modes can publish the workbook and originals to the existing authorized directory set by `JOBINJA_HR_SHARE`. The manifest CLI also accepts `--hr-share`. If none is provided, the files stay in the private output directory.
