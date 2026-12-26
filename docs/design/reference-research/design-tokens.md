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

## Proposed JobInja roles (not new palette)
Current verified *historical checkout standard* documents following tokens; confirm against recovered HEAD before implementation.

| Semantic role | Current JobInja value / proposal |
|---|---|
| canvas / surface | #F5F5FA / #FFFFFF |
| text / muted | #24213F / #6F6D82 |
| accent / strong accent | #5146B7 / #40369F |
| success / warning / error | #167451 / #926B19 / #A63C4A |
| info / divider / focus / disabled | retain existing roles; measure contrast, do not invent brand colors |
| Typeface | existing Vazirmatn, SF Pro Text, Segoe UI, Tahoma, Arial |
| Card / control shape | existing 20px shared card role / 12px controls |
| Spacing | existing 4px scale (4,8,12,16,20,24; larger multiples when needed) |

PROPOSED usage: 28–32px page title, 20–24 section, 16–18 card heading, 14–16 body, 12–13 metadata (avoid 12px for important Persian data), line height 1.5–1.7 for Persian paragraphs, 1.35–1.5 headings, tabular numerals for comparable scores/timestamps; verify actual font shaping. Preserve numerical IDs, filenames, email URLs in isolated LTR spans; never use decimal punctuation conversion that changes actual data. Use accent on primary actions and selected state; success/warning/error include readable labels/icons. Prefer existing border/surface treatments, reserve stronger elevation for overlays. Colors are provisional only where missing from current source. AA verification on final combinations mandatory.


## Figma-first evidence update — 2026-12-26

Actual root CSS: --color-brand #0D8F80, --color-brand-deep #0A6F63, --color-background #FBFAF9, --color-card #FFFFFF, --color-ink #14201C, --color-ink-muted #5B6B64, --color-ink-faint #6B7A74, --color-ring #0D8F80. Blended values, semantic provenance and exact typography are in [measurement addendum](FIGMA_FIRST_MEASUREMENT_ADDENDUM.md). Font alias stack is computed, loaded face not verified. Figma variables/text styles BLOCKED OAuth; do not treat them as created.


## Figma-connected update — 2026-12-26

Exact measured statistic card surfaces, chart stroke colors, tabular numeric typography and embedded demo type stack in [continuation](FIGMA_CONNECTED_CONTINUATION.md). [Color board](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-2) and [typography board](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-150); 69 primitives/semantic/geometry variables and 23 text styles. Actual reference glyph font unresolved; fallback explicitly labeled. Some status mixes remain documented rather than authored in Figma.

## Executed independent Persian shaping diagnostic

[Local synthetic measurements](local-persian-shaping-evidence.json) demonstrate the risk of a single Arabic-only fallback: 18px Noto Sans Arabic Regular under RAQM rendered Persian joins and marks but showed missing ASCII glyphs, and two lines overflowed the fixed 27px baseline budget. Treat this as a local renderer result, not a reference or intended JobInja font measurement. Confirm multi-font fallback, flexible line height and actual CDP glyph use before visual acceptance.
