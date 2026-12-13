# JobInja Railway acceptance

## Release gate

Keep the n8n schedule disabled. Wait for Jobinja's verification service to accept normal operator sign-in and for the employer to authorize one application for the Railway pilot. A local fixture and a manual browser download are separate from a live download by Railway.

The published preview revision `6cdd3d83ce7b7caaa8060677b278f4bac7ee5305` allowed a synthetic approved row to use a preview target shared by an unapproved row. Use a reviewed revision that rejects shared targets and target changes before downloading. Keep the existing deployment active while these gates are open.

## Existing service and rollback

Use the existing production `jobinja-flask` service. Keep the Railpack build, `sh deploy/start-flask.sh`, the `/` health check, the Chromium launch smoke check, and the `/data` mount. Record the current successful deployment and source pin. At preparation time they were deployment `751ff6c9-8538-4606-9bbc-93af0fce8092` and commit `1afd3fdbb3645e15aa906edbc0ba8e5cafaa1f2a`.

Stage a source change to the exact reviewed SHA on its feature branch for the production environment of that service. Review the staged diff and apply only the intended change. Require a deployment status of `SUCCESS`, the exact selected commit SHA, the Chromium smoke log, and a passing health check. If any check fails, roll back to the recorded successful deployment and verify the source pin and runtime configuration. Deployment rollback does not undo changes made to files on the mounted volume. Use an isolated pilot directory.

## Operator sign-in and session check

Use the [browser runner's visible login procedure](JOBINJA_BROWSER_RUNNER.md) with a dedicated Linux Chromium profile on an authorized employer workstation. Complete verification in Chromium and confirm the configured protected page and signed-in marker. Close the browser cleanly. If the site shows an exhausted verification quota, pause. If Jobinja or Chromium rejects the session on Railway, treat it as verification required.

Use authorized Railway volume access to put the dedicated state directory, including its `browser-profile` subdirectory, under `/data/jobinja-private/employer-session`. The process owner needs read/write access. Restrict the directory to mode `0700` and keep it outside the HR share and the application output directory. Transfer the private contract separately to `/data/jobinja-private/employer-contract.json` with mode `0600`. Keep both out of source control, chat, logs, and reports. The contract must use observed live selectors, allowed document origins, the actual posting description, and exactly one entry in `approved_applicants` for the authorized posting and application. Include the approved rubric only when available.

On the employer workstation, use `python scripts/jobinja_browser.py login --contract <private-contract> --state-dir <private-state>` in a visible Chromium session. The command keeps Chromium open at the operator prompt. Complete sign-in and any human verification in that window, then press Enter. Proceed only when the protected-page check succeeds. Keep the profile dedicated to this workflow and close Chromium before secure transfer.

From an authorized Railway shell, run the session check using the deployed Python environment and Chromium configured by the service:

```sh
python scripts/jobinja_browser.py status --headless \
  --contract /data/jobinja-private/employer-contract.json \
  --state-dir /data/jobinja-private/employer-session
```

Only after that check passes, use `JOBINJA_EMPLOYER_CONTRACT` and `JOBINJA_BROWSER_STATE` to supply those absolute paths to the service. They are path settings. The files on the volume hold the private contract and session. If the protected-page check fails, leave live collection paused and have the employer reauthorize the session through the normal verification flow.

## One private download and retry

From the deployed runtime, use `jobinja.daily.run_daily` with an empty private pilot output directory under `/data`, the verified contract and state paths, `provider=None`, and `shared=None`. This exercises the production runner without calling Gemini or sharing output. Verify the one canonical key, PDF signature and end marker, unrepaired parse, page count, and recorded SHA-256. Run again with the same arguments and `resume=True`. Require one canonical record, one workbook row, the same validated file and digest, and no new CV transfer. Use aggregate evidence in the handoff and keep the original file private. If any check fails, pause the pilot.

For authenticated Flask employer scans, external evaluation is disabled unless `JOBINJA_BROWSER_AI_AUTHORIZED=1` is set after HR explicitly approves real CV processing. A private contract may supply verified `navigation.posting_descriptions` while the approved rubric is pending. The dashboard can show the archived file and blocked evaluation status in that case. Its archive timestamp is the current archived file's modification time, which can change after restoration.

For production n8n, run just the existing Header Auth credential against `GET /api/scan/status` using the intended production HTTPS endpoint. HTTP `200` proves that request was authenticated. If Flask returns `401`, have the authorized credential owner verify that `Authorization` is set to the Bearer form of the current Railway `JOBINJA_API_TOKEN` through the private credential editors. Keep the schedule disabled and leave the scan start node untouched during the diagnostic.
