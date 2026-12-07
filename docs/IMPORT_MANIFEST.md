# Manifest input

Place a project-defined JSON manifest next to the authorized originals. Use the actual posting ID, application ID, job description, and approved versioned rubric. Each resume path is relative to the manifest.

```json
{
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
