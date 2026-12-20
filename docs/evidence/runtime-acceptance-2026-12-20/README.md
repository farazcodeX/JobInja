# JobInja runtime acceptance evidence — 20 December 2026

This directory contains logs and machine-readable results from the latest local acceptance pass.

- `acceptance-summary.json`: verified source/evidence archive hashes, Git baseline, dependency state, test counts, browser-fixture results, synthetic workbook checks, and production-safety boundaries.
- `logs/dependency-check.log`: exact pinned Demo Mode dependency checker output.
- `logs/pytest-collect.log` and `logs/pytest-full.log`: full collection/full suite blocker caused by missing Flask.
- `logs/pytest-independent.log`: dependency-independent regression result.
- `logs/pytest-launchers.log`: static launcher contract tests.
- `logs/browser-fixture.log`: synthetic API fixture browser checks at four viewports; not live Flask evidence.
- `logs/flask-startup.log`, `logs/listener-check.log`, and `logs/http-check.log`: actual startup failure and no-listener/HTTP evidence.
- `logs/compileall.log`, `logs/node-check.log`, and `logs/bash-check.log`: static validation.

No real applicant data, employer session, API key, production n8n workflow, or production service was used. Live screenshots: 0/11 because Flask could not start.
