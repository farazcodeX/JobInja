# Design tokens — observed vs proposed

## Reference only
| Role | Value | Method/confidence |
|---|---|---|
| Canvas | #FBFAF9 (251,250,249) | computed body, high |
| Ink | #14201C (20,32,28) | computed body, high |
| Launch strip | #1A2420 | computed, high |
| Launch strip text | #F4F7F5 | computed, high |
| Main landing action | #0D8F80 | computed landing CTA, high |
| Auth action | #0A6F63 | computed form CTA, high |
| White action text | #FFFFFF | computed, high |
| Form stroke | CSS OKLab with alpha ~.12 | computed alpha; composite unmeasured |
| Selector divider | CSS OKLab with alpha ~.07 | computed alpha; composite unmeasured |
| Secondary/muted and semantic surfaces | teal/blue/amber and neutral tints | visual observation, low; no exact HEX |
| Error, warning, success, info, chart series | not systematically measured | pending; no invented HEX |

Declared font stack: fontStrut, fontPersian, Plus Jakarta Sans, Plus Jakarta Sans Fallback, ui-sans-serif, system-ui and fallbacks. Actual Persian font family/file/license not established; no font copying. See visual analysis for computed sizes.

## JobInja implementation · 28 December 2026

The three trials used the same Flask dashboard, applicant list and detail dialog.
Iris kept the cool cast of the previous release. Plum moved the primary action toward pink.
Linen separates the workspace from ivory panels and keeps the violet action easy to find.
The final version reserves white for raised surfaces and uses peach for the scan strip.

| Role | Before (6b8ed10) | Linen and violet |
|---|---|---|
| `--canvas` | #F5F5FA | #F1EAE0 |
| `--surface` | #FFFFFF | #FFFCF6 |
| `--surface-soft` | #F9F8FD | #F7F1E8 |
| `--surface-raised` | #FFFFFF | #FFFFFF |
| `--tint` | #F9F8FD | #FBE5D1 |
| `--ink` | #24213F | #302039 |
| `--secondary-ink` | #514F69 | #56445F |
| `--muted` | #6F6D82 | #645569 |
| `--accent` | #5542BF | #7137A6 |
| `--accent-strong` | #42319E | #512176 |
| `--accent-soft` | #EFECFF | #F0E4FB |
| `--rail` | #262345 | #3A2049 |
| `--rail-hover` | #39345E | #553268 |
| `--rail-text` | #E3E1FC | #F3E7FF |
| `--selected` | #FFFFFF | #E9D7FC |
| `--line` | #DFDFEB | #DACEC1 |
| `--control-line` | #817D94 | #807084 |
| `--success` | #167451 | #126044 |
| `--positive-bg` | #E8F6EF | #DEF3E6 |
| `--warning` | #79550E | #704307 |
| `--warning-bg` | #FFF5DC | #FFEDC4 |
| `--danger` | #A63C4A | #942741 |
| `--negative-bg` | #FFEDF0 | #FFE4E9 |
| `--info` | #315D9A | #215486 |
| `--info-bg` | #EAF2FF | #E0EFFF |
| `--processing` | #315D9A | #56308C |
| `--processing-bg` | #EAF2FF | #EAE1FF |
| `--neutral` | #656276 | #594F60 |
| `--neutral-bg` | #F1F0F5 | #EDE8EF |

Action and score use accent. Links, primary hover and focus use strong accent.
Metadata uses muted ink. Disabled controls replace variable opacity with #615869 on #EDE8EF.
Selected navigation and changed dropdowns use lavender. Pending uses neutral, processing
uses violet, degraded uses warning and blocked uses danger. Keep the Persian status label.
Use #E8DFD5 for decorative dividers and the stronger control line for interactive edges.

### Contrast against the implemented surfaces

| Foreground | Background | Ratio |
|---|---|---:|
| ink | surface | 14.74:1 |
| muted | canvas | 5.77:1 |
| muted | tint | 5.66:1 |
| metadata | positive-bg | 5.93:1 |
| secondary-ink | accent-soft | 7.20:1 |
| inverse | action | 7.50:1 |
| inverse | accent-strong | 11.48:1 |
| rail-text | rail | 11.93:1 |
| surface | rail-hover | 10.04:1 |
| accent-strong | selected | 8.52:1 |
| disabled | neutral-bg | 5.59:1 |
| success | positive-bg | 6.49:1 |
| warning | warning-bg | 7.28:1 |
| danger | negative-bg | 6.67:1 |
| info | info-bg | 6.71:1 |
| processing | processing-bg | 7.61:1 |
| neutral | neutral-bg | 6.41:1 |
| control-line | canvas | 3.85:1 |
| control-line | surface-raised | 4.60:1 |
| focus-ring | surface | 11.21:1 |
| surface | rail | 13.83:1 |
| accent | selected | 5.57:1 |

The final five rows cover control edges and focus indicators (3:1 minimum).
All other rows use the normal text minimum of 4.5:1. Recompute from the CSS with
`tests/test_dashboard_assets.py`. Browser verification and capture instructions are in
[the UI standard](../JOBINJA_UI_UX_STANDARD.md).

## Figma-first evidence update — 2026-12-26

Actual root CSS: --color-brand #0D8F80, --color-brand-deep #0A6F63, --color-background #FBFAF9, --color-card #FFFFFF, --color-ink #14201C, --color-ink-muted #5B6B64, --color-ink-faint #6B7A74, --color-ring #0D8F80. Blended values, semantic provenance and exact typography are in [measurement addendum](FIGMA_FIRST_MEASUREMENT_ADDENDUM.md). Font alias stack is computed, loaded face not verified. Figma variables/text styles BLOCKED OAuth; do not treat them as created.


## Figma-connected update — 2026-12-26

Exact measured statistic card surfaces, chart stroke colors, tabular numeric typography and embedded demo type stack in [continuation](FIGMA_CONNECTED_CONTINUATION.md). [Color board](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-2) and [typography board](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-150); 69 primitives/semantic/geometry variables and 23 text styles. Actual reference glyph font unresolved; fallback explicitly labeled. Some status mixes remain documented rather than authored in Figma.

## Executed independent Persian shaping diagnostic

[Local synthetic measurements](local-persian-shaping-evidence.json) demonstrate the risk of a single Arabic-only fallback: 18px Noto Sans Arabic Regular under RAQM rendered Persian joins and marks but showed missing ASCII glyphs, and two lines overflowed the fixed 27px baseline budget. Treat this as a local renderer result, not a reference or intended JobInja font measurement. Confirm multi-font fallback, flexible line height and actual CDP glyph use before visual acceptance.
