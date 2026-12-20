# Resume pipeline M1 — execution evidence

All published acceptance fixtures and transport responses are synthetic. No real CV, applicant identifiers or credentials are included here.

## Results from the final source delivery

| Check | Result |
|---|---|
| Python regression | 285 passed, 4 skipped, 10.27 s |
| Browser download fixture | 22 passed |
| Browser employer fixture | 11 passed |
| Browser product shell | Desktop/tablet/mobile passed |
| Browser resume availability | Desktop/tablet/mobile passed |
| Actual Chromium → Flask → persisted profile/Excel | Passed with synthetic original and fixture Gemini HTTP transport |
| Live Gemini real model | Not run: authorized runtime credentials unavailable |
| Original real CV on this release | Not run: prior scratch copy no longer available |

Reproduce the existing fixture acceptance using `python -m pytest -q tests/test_download_pipeline.py` (set `JOBINJA_TEST_CHROMIUM` to the trusted Chromium executable). See `../RESUME_PIPELINE_M1.md` for the opt-in real Gemini and private CV checks. The four skipped tests are explicit opt-in external-provider or private-document checks. The live acceptance remains pending; no deployment took place.
