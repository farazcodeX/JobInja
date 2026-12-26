# Exact viewport and font capture procedure

**Status: BLOCKED.** The current local Playwright launch reports its Chromium headless-shell executable does not exist. The system Chromium wrapper target is absent; the earlier official download was denied HTTP 403. The cloud browser facade offers neither viewport emulation nor a CDP session. No new viewport screenshot or rendered-font record was produced.

The [research-only capture runner](capture_reference_acceptance.py) replaces the earlier illustrative snippet. Use matching, authorized Chromium and Python Playwright, then run:

```bash
python docs/design/reference-research/capture_reference_acceptance.py --output "$HOME/jobinja-reference-private-captures-2026-12-26"
```

The runner rejects output within a Git worktree. It opens only public landing/login, checks exact CSS viewport and DPR 1, captures viewport plus full page, records actual PNG dimensions/SHA-256, visible header/hero/cards/footer/control geometry, computed typography, overflow candidates, and CDP platform font families/glyph counts. It only toggles an unambiguous visible accessible navigation menu; absence is reported NOT TESTED. Before the synthetic glyph probe it captures the genuine page; the separate, temporary in-browser fixture tests joins, Persian/Arabic variants, numerals, ZWNJ, RTL/LTR punctuation, and diacritics using the page's actual body stack. The fixture has no server-side mutation and is removed after capture.

The capture status does not establish visual acceptance. Inspect native screenshots for each target, including full page, header/nav and footer, cards, clipping, typography and synthetic glyph fixture. Inspect font evidence for nonzero glyph counts, custom vs platform fallback, line boxes and last-line baseline marker. A declared family or loaded font alone is insufficient. Report each individual test separately. Do not copy reference fonts/assets, publish screenshots, or treat synthetic fixture images as genuine reference UI. Public updates may contain only derived measurements, hashes, evidence IDs and conclusions.

**Verification of runner:** syntax/import and offline PNG metadata self-check; live browser run NOT TESTED pending a working Chromium executable. Actual viewport acceptance remains 0/5.
