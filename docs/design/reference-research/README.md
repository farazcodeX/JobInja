# ApplyLink reference research — JobInja

**Status: PARTIALLY VERIFIED / BLOCKED visual and browser acceptance** · 2026-12-26

This is a research-only design blueprint, not implementation approval. [ApplyLink](https://applylink.ai/) is the primary reference, and [the existing Figma research file](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t) is the visual workspace. Use transferable patterns; preserve JobInja’s original Persian RTL HR identity.

## Current evidence

Delivery QA: [executed local Persian fixture](local-persian-shaping-evidence.json) confirms partial shaping and identifies missing Latin glyph coverage and two vertical line-box overflows; no new browser or Figma acceptance claimed.

Continuation: [actual access diagnostics and acceptance status](FINAL_RESEARCH_ACCEPTANCE.md#checkpoint-continuation--2026-12-26). The Figma MCP rate limit and normal web editor WebGL failure both block live visual QA; exact browser capture remains blocked. [Guarded Figma QA helper](figma-rtl-acceptance.js) and [runnable capture tool](capture_reference_acceptance.py) are tested only offline.
- VERIFIED: eight public route/locale views, five public demo outcomes, loading transition, public metrics/workflow, and seven product-route redirects to prelaunch.
- VERIFIED: 17 curated screenshot file hashes and archived Figma import receipts; 23 original captures indexed plus two additional demo captures. Images are not redistributed in this public branch; see Figma frame references and attribution.
- VERIFIED: offline audit of 69 variable records and 23 text style metric records. Public runtime measurements were rechecked on 2026-12-26; actual glyph face, live Figma bindings, and clipping repair are BLOCKED.
- BLOCKED: inaccessible authenticated workspace, exact five viewport captures, final mapping visual QA and actual font rendering. No fabricated screens.
- VERIFIED base: public origin/main `b89faecda3c60d25869ba0eb40e86dc8127ac55a`. Original first-agent commit unavailable; owner-authorized documentation-only fallback, independent of automation.
- RefRo is retired from active workflow. Historical notes are retained solely for provenance.

## Documents
- [Final acceptance and blockers](FINAL_RESEARCH_ACCEPTANCE.md) · [Per-variable and per-style audit](FINAL_TOKEN_AUDIT.md) · [Main guide](../JOBINJA_REFERENCE_DESIGN_GUIDE.md)
- [Reference profile](reference-site-profile.md) · [Navigation inventory](navigation-and-page-inventory.md) · [Interactions](interaction-inventory.md)
- [Visual analysis](visual-analysis.md) · [Tokens](design-tokens.md) · [Components](component-catalog.md)
- [Responsive behavior](responsive-behavior.md) · [Accessibility](accessibility-observations.md) · [Capture procedure](responsive-font-capture-procedure.md)
- [JobInja mapping](jobinja-page-mapping.md) · [Future roadmap](future-redesign-implementation-plan.md)
- [Screenshot index](screenshot-index.md) · [Rights and attribution](rights-and-attribution.md)
- [Latest public browser measurements](final-browser-recheck.json) · [Seven route checks](final-route-recheck.json)
- [Historical first measurements](FIGMA_FIRST_MEASUREMENT_ADDENDUM.md) · [Historical Figma creation and QA](FIGMA_CONNECTED_CONTINUATION.md)

VERIFIED = observed or checked against the explicitly identified records; INFERRED = interpretation or proposal; PENDING = not verified; BLOCKED = current capability/access prevents verification; NOT APPLICABLE = no equivalent evidence. Public examples are not signed-in functionality. Existing JobInja UI/UX standard is authoritative until owner review. No application changes, production changes, merges, releases or deploys.
