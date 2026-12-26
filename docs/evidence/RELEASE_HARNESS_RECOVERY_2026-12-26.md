# Release acceptance recovery — 2026-12-26

Baseline: PR #28 head 8d24eaa8b09feabe84c004168afe3d516ab03f57, main c89b0674d760137ef4ca7850babd5144b5b16738 (0 behind, 13 ahead); both baseline checks succeeded (303 passed, 5 skipped).

Changes:
- The standalone harness now patches the lazily imported OpenAI provider symbol at its actual module, uses explicit synthetic employer/rubric approval, and verifies a missing approval prevents any evaluator invocation. The fixture provider is not a live service.
- Updated the workbook, archive recovery and dashboard checks to the current product contract. The harness is now mandatory in CI; synthetic-only viewport screenshots are retained briefly as CI artifacts.
- Backup restore rejects the Railway /data mount, its descendants and any configured live data root before touching the destination or reading an archive.
- Focused regression: 36 passed. Full local regression: 307 passed, 6 skipped (two opt-in live Gemini, one unavailable private original, one Chromium-dependent, one opt-in provider request each for Gemini and OpenAI).
- Local standalone harness completed synthetic HTTP, approval, extraction, two job-scoped records, Excel and archive repair checks before Chromium launch was denied by the executor (socket() Operation not permitted). Local browser acceptance is not claimed. CI must demonstrate the three viewport journeys and actual screenshots before this gate is accepted.

External controls unchanged: previous employer-panel access displayed reCAPTCHA Enterprise quota exhaustion; no further attempts. A targeted recovery scan of current accessible workspace locations found only 829-byte fixture PDFs and no 120854-byte original. Previous private archive/attachment searches were negative. Neither historical original nor its genuine application metadata was recovered. Restore the original to the restricted private acceptance directory, with genuine employer/posting/application metadata. No real CV was sent to any provider; a real approval must bind employer, posting, rubric version/fingerprint, provider/model, activation, expiry/revocation and external processing authorization.

The isolated backup/restore and corruption/locking tests passed, with no production backup or restore. Production was not touched. n8n workflow JSON/auth configuration and local outcome tests passed; the previous cloud endpoint was HTTP 404. The owner must provide the working authorized cloud workflow access, and an authorized HR share destination; no schedule, SMTP, notification or live cloud request was enabled. 
