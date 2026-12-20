# JobInja automation pilot report

On 7 December 2026, the pilot collected 15 original JobInja PDFs from one posting and processed them through two local n8n executions. Both runs completed with zero reported application issues. The rerun retained the same 15 application keys, and all 15 workbook links resolved to originals in the output package.

[Open the offline evidence dashboard](JobInja-Evidence-Dashboard.html) by downloading the HTML and opening it in a browser. It contains aggregate counts and score distribution. The two images embedded below are historical synthetic-dashboard captures included in an earlier handoff. Their original runtime provenance cannot be independently reverified from this archive, so they are not current live-application acceptance evidence. The current screenshot catalog records 0 of 13 requested live views captured.

## 1. Collection in the employer portal

The pilot used the normal JobInja employer sign-in and applicant interface. An initial CAPTCHA quota error interrupted access. The employer completed sign-in and browser verification in the shared browser, after which the protected dashboard and received-résumé lists appeared. Eight posting lists were visible. The pilot opened the first posting and inspected its first page, which displayed 25 rows.

Applicant rows exposed stable application-record identifiers. The preview opened from a row and showed a download control when the applicant had supplied an original attachment. Downloads were available from JobInja and its document CDN. Some links opened in a PDF viewer, so the browser saved the file bytes through the file download action. Intermittent verification responses and a browser timeout limited the sample. The final intake contained 15 PDFs verified as readable and distinct by content hash.

This was a browser-assisted collection sample. A hands-free production scan covering all postings and pages remains unverified. No official JobInja employer API is assumed.

## 2. How the automation processed the files

The local replay assembled a private manifest from the 15 original PDFs. The manifest bound each file to a synthetic application ID and a temporary technical-support rubric. The same manifest and private output store were used on both runs.

| Stage | What was verified |
| --- | --- |
| Manual n8n trigger | The reviewed workflow ran twice on local n8n 2.50.7. Both CLI executions returned exit code 0. |
| Authenticated scan start | The workflow sent a bearer-authenticated POST to the loopback Flask service. Flask returned HTTP 202 and a run ID. |
| Status polling | n8n polled the matching run ID. Both status responses were HTTP 200 with a completed disposition. |
| Intake and extraction | The pipeline archived the original PDFs and extracted text from all 15 files. |
| Evaluation | The local evaluator produced structured evidence, Persian summaries and provisional scores for all 15 records. |
| Persistence | The application store retained the same key set on a repeat run. The workbook still contained 15 application rows. |
| Export | All workbook links resolved to the archived originals. Their SHA-256 hashes matched the intake files. |

The browser supplied the intake files. n8n invoked the JobInja project's Flask API for processing. The pilot kept candidate data local. The notification node remained inactive during the trial.

## 3. Evaluation used for the pilot

The formal job description and approved scoring criteria were unavailable. The test applied four provisional criteria derived from the technical-support title. An observed term counted as partial evidence and received half the weight. An unmatched criterion was flagged for review. The highest attainable pilot score under this rule was 50.

| Criterion | Weight |
| --- | ---: |
| Technical or user support | 35 |
| Networking or troubleshooting | 30 |
| Operating systems or IT services | 20 |
| Ticket or incident handling | 15 |

| Score | Records |
| ---: | ---: |
| 0 | 1 |
| 10 | 1 |
| 15 | 3 |
| 25 | 8 |
| 27.5 | 1 |
| 42.5 | 1 |

A keyword may refer to a skill, project, course or incidental mention. These scores exercise the evaluation and export contract and are unsuitable for hiring decisions. The pilot did not send real résumés to Gemini.

## 4. Output packages and website

The authorized operational delivery included the original PDFs, a right-to-left Persian Excel workbook, and a test notes file. The workbook includes a label, posting, summary, score, reason, missing evidence, processing state and relative attachment link per application. The complete package must stay together after extraction so that Excel can resolve its links.

The earlier handoff described a Flask dashboard for reviewing application state behind a bearer-token login. The two retained images show synthetic content, but their exact capture environment cannot be re-established from this archive. They are retained as historical context only, not as evidence that the current release was started or accepted.

### Historical dashboard image (not current acceptance evidence)

![Historical synthetic dashboard capture](live-dashboard.png)

### Historical applicant-detail image (not current acceptance evidence)

![Historical synthetic applicant-detail capture](live-application-detail.png)

The separate English evidence dashboard is static and includes aggregate results from the real pilot. It runs offline and has no access to the operating dashboard or its credentials.

## 5. Release boundaries

| Boundary | Status after the pilot |
| --- | --- |
| Browser access and real files | A supported browser session produced 15 real files. Full unattended polling and recovery remain unverified. |
| Local n8n and Excel | Verified on the 15-file sample, including links, hash preservation and rerun behavior. |
| n8n Cloud | Workflow imported as an unpublished draft with a 09:00 Asia/Tehran trigger. A reachable protected API URL and credentials are still required. |
| Cloud timeout | The account rejected a custom seven-minute timeout and reported a three-minute maximum. Fit the polling window to the deployed runtime before publishing. |
| Model provider | An authenticated Gemini model-list request succeeded. Generation probes failed or timed out. Approve the provider and complete a synthetic generation test before handling real applicant data. |
| HR workbook destination | No shared drive was configured. Confirm the private publishing destination separately before distributing production workbooks. |

## 6. Reproduction

Use an isolated checkout and data directory. Prepare the [private manifest](../IMPORT_MANIFEST.md) with stable identifiers. Run the authenticated Flask server locally, then configure the [n8n workflow](../../workflows/jobinja-daily-scan.json) against that origin. Execute its manual trigger twice. Compare store keys, check workbook row and link counts, and compare the archived originals to the input by hash.

See the [deployment handoff](../PRODUCTION_HANDOFF.md) for controlled employer setup, n8n configuration, and the release test commands. The [integration pull request](https://github.com/farazcodeX/JobInja/pull/17) is the branch history for the pilot. The branch contains source, aggregate results and synthetic screenshots. Applicant files, candidate-level results, and credentials stay outside Git.
