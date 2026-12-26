# Figma-connected research continuation — 2026-12-26

> Historical checkpoint. For current status and superseding publication authorization, see [final acceptance](FINAL_RESEARCH_ACCEPTANCE.md). Public JSON is a derived export; screenshot pixels are not published.


**Status: PARTIAL VERIFIED.** This is an evidence-only milestone, not an implemented or approved JobInja redesign. No unrelated photographs were imported. All 23 prior raw captures are present and decode; all 15 prior curated JPEGs match the originals byte-for-byte. Two additional public demo states were captured using the authorized browser Playwright surface. The curated set now contains 17 images: 15 previous originals, a redacted email-example derivative, and SOP-example capture.

**Figma:** [JobInja — ApplyLink Reference & Design System](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t). Starter plan limits a Design file to three pages, so the ten requested sections are ten named editable boards distributed across three pages; no purchase, upgrade or publish. Source [state ledger](figma-state-ledger.json) and [import manifest](figma-reference-import-manifest.json).

| Board | Link | Actual page |
|---|---|---|
| 00 — Research Overview | [Open](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=4-2) | 01 — Evidence & responsive |
| 01 — ApplyLink Visual References | [Open](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=4-14) | 01 — Evidence & responsive |
| 02 — Color System | [Open](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-2) | 02 — Foundations & components |
| 03 — Typography System | [Open](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-150) | 02 — Foundations & components |
| 04 — Spacing & Layout | [Open](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-222) | 02 — Foundations & components |
| 05 — Component Library | [Open](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-245) | 02 — Foundations & components |
| 06 — Interaction States | [Open](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-291) | 02 — Foundations & components |
| 07 — Responsive Analysis | [Open](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=4-108) | 01 — Evidence & responsive |
| 08 — JobInja Page Mapping | [Open](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-2) | 03 — JobInja adaptation |
| 09 — Future Redesign Direction | [Open](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-178) | 03 — JobInja adaptation |

## Additional computed browser evidence

At 2026-12-26T11:12:28.584Z, 1363 × 936 CSS px, DPR 1: [42 targeted runtime records](computed-stat-demo-evidence.json), previously missing statistic typography, chart palette, result-row and button styles. REF-003, REF-005, REF-024 and REF-025 provide visual context. Actual browser element source selectors, index, dimensions, and computed style retained. The labels below describe observed public marketing demonstrations only, not the signed-in workspace.

| Source selector / role | Computed typography | Geometry and paint |
|---|---|---|
| `.warm-stat-count` | 55.9998px / 61.5998px, 700, tabular-nums, start, normal spacing/transform/style | Ink #14201C; width ~328.70, height 61.59px |
| `.warm-stat .text-fs-16` | 16.0002px / 24.0003px, 600 | Ink #14201C; height 24px |
| `.warm-stat-added` | 12.9996px / 19.4994px, 600, tabular-nums | 27.47px tall, padding 3.9996 × 10.0008px, gap 3.9996px, radius 9999px |
| `#catalog-title + p` | 14.0004px / 21.0006px, 500 | #5B6B64; gap 7.9992px |
| `.warm-stat`, 3 cards | 18px / 27px, 400 baseline | ~378.67 × 319.53px; padding 23.9994px; radius 16.0002px; 1px tinted border, no shadow |
| Catalog ul | — | 1176 × 319.53px; three 378.672/378.672/378.688px columns; gap 19.9998px |
| `.recharts-area-curve` | 12.9996px / 19.4994px inherited | chart line blue #3B82F6 / amber #B45309; width 377px; container ~376.67 × 95.98px |
| Demo result-row button | 14.9994px / 23.999px, 400; different stack below | 561.38 × 63.98px, gap 12.0006px, radius 12.0006px |
| Demo primary small button | 12.9996px / 19.4994px, 700 | 32px tall, pad 0 × 12.0006px, gap 5.9994px, radius 7.9992px, background #0A6F63, text #FFF |
| Demo pill button | 12.9996px / 19.4994px, 700 | 34px height, pad 0 × 14.0004px; fully rounded |

The landing and selector stack is `fontStrut, fontPersian, "Plus Jakarta Sans", "Plus Jakarta Sans Fallback", ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`. Embedded demo buttons instead compute `fontPersian, fontPersian, "Plus Jakarta Sans", "Plus Jakarta Sans Fallback", ...`. FontFaceSet status reports loaded but actual faces are not iterable via this browser surface. Alias names and fallback declarations are **not actual glyph font verification**. Figma supplies Plus Jakarta Sans and Vazirmatn; reference text styles preserve exact computed metrics using the clearly labeled declared Latin fallback, and separately proposed RTL styles use Vazirmatn. No proprietary fonts downloaded.

### Exact computed chart and card paint
| Observed role | Computed value | Nearest 8-bit hex (display aid) |
|---|---|---|
| stat teal foreground | rgb(13,143,128) | #0D8F80 |
| stat blue/line | rgb(59,130,246) | #3B82F6 |
| stat amber/line | rgb(180,83,9) | #B45309 |
| teal surface | color(srgb 0.914588 0.960471 0.955176) | #E9F5F4 |
| blue surface | color(srgb 0.930824 0.955882 0.996824) | #EDF4FE |
| amber surface | color(srgb 0.973529 0.939294 0.913176) | #F8F0E9 |
| blue badge | color(srgb 0.892392 0.931373 0.995059) | #E4EEFE |
| amber badge | color(srgb 0.958824 0.905569 0.864941) | #F5E7DD |
| stat borders | each foreground color at alpha .18, 1px | not flattened |
Do not infer chart usage beyond public sparklines. Exact computed values and prior root CSS token inventory are authoritative. Some declared status mixes and individual alpha chart borders are documented but not yet made as Figma variables.

## Figma QA and acceptance detail

Created 3 collections containing 69 variables (semantic aliases, primitives and geometry) and 23 text styles (18 reference metric styles and 5 proposed JobInja RTL styles); 10 editable reusable original component studies; 14 mapping frames with component instances; 17 screenshot destinations. The upload API returned HTTP 200 and success with matching placement node IDs for every screenshot. All ten board renders were fetched and visually reviewed; reference board shows every imported capture. Final structural readback and repair were blocked by Figma Starter tool-call limit. **Known defect:** some mapped instances resized from 460px components to 396px retain fixed text children and clip RTL labels. Correct the main component text child to horizontal FILL within auto-layout after setting the wrapping text width, or resize the child explicitly in a safe edit; verify all affected instances at full size. The component studies are intentionally simple references rather than full interaction variants. Exact reference font selection remains pending.

## Blockers and repository safety

Local Playwright installed but Chromium absent; attempted official `python -m playwright install chromium --only-shell`, denied HTTP 403 by environment. Cloud Playwright has no viewport emulation control, so 1440×1000, 1280×800, 768×1024, 390×844, 360×800 remain BLOCKED. The seven product routes were previously rechecked and redirect to prelaunch; no authenticated ApplyLink workspace here. The original first-agent repository commit `ed010ad92ef85fdf0658c61b6e5452605b586498` cannot be resolved. Historical checkout `c43363304eeba4eacf97e91e6c683a487f8539b6` remains clean and untouched. Research files are maintained separately, no fabricated history, no commit on stale checkout, no pushes/deployments. Directly mount original first-agent repository to unblock local design branch.

## Acceptance status (current, supersedes earlier addenda)

| # | Criterion | Status |
|---|---|---|
| 1 | Original 23 captures, 15 curated | VERIFIED: original bytes and decode; 15 matched; +2 new captures |
| 2 | Accessible product panels | VERIFIED public coverage, private BLOCKED |
| 3 | Seven routes revisited | VERIFIED prior recheck; redirect to prelaunch; authorized access BLOCKED |
| 4 | Five viewport desktop/tablet/mobile captures | BLOCKED |
| 5 | Computed typography | VERIFIED metrics for public roles, actual glyph faces/private roles PENDING |
| 6 | Color palette | VERIFIED public computed values; status/private colors PENDING |
| 7 | Layout/component measurement | VERIFIED public; private geometry PENDING |
| 8 | Figma organized file and tokens/styles | VERIFIED creation + renders; exact font mapping, remaining tokens and final audit PENDING |
| 9 | Figma screenshot refs and module mapping | VERIFIED 17 uploads/14 mapping frames; clipped instance labels PENDING repair |
| 10 | Design guide links to Figma and screenshots | VERIFIED |
| 11 | No application source changes | VERIFIED |
| 12 | Local commit on dedicated design branch | BLOCKED: missing required repo history |
| 13 | Clean working tree | VERIFIED historical mounted checkout only |
| 14 | No publication or deployment | VERIFIED |

Resume after Figma tool allowance resets: use ledger IDs, fix only clipped mapping instances, audit all bindings and missing token roles; no recreate/duplicate. Resume viewport collection only after working Chromium or supported viewport emulation.
