# Figma-first reference measurement addendum — 2026-12-26

> Historical checkpoint. For current status and superseding publication authorization, see [final acceptance](FINAL_RESEARCH_ACCEPTANCE.md). Public JSON is a derived export; screenshot pixels are not published.


Status: **partial verified evidence, Figma and responsive acceptance blocked**. This addendum supersedes conflicting earlier estimates. The prior 23 browser captures (15 curated), 14 module mappings and 31 saved research files are preserved. No new screenshots were created because no new viewport was available and routes redirected; repeated images would add no evidence.

## Measurement method and traceability
Playwright DOM evaluations of actual rendered public /login, /register and / at 1363 × 936, DPR 1. Captured 2026-12-26T10:59:38.580Z. Raw structured evidence: [computed-style-evidence-2026-12-26.json](computed-style-evidence-2026-12-26.json). 69 representative DOM elements, 192 matching CSS custom properties per page. These are computed declarations with real bounding rectangles, not screenshots inferred by eye. Earlier screenshot IDs: REF-001–008 (landing), REF-012 (register), REF-013 (login).

## Verified colors and CSS tokens

Exact RGB converted to hex where applicable; color-mix values are retained rather than flattened against an arbitrary background. The root variables prove declaration, not actual component use unless stated. Keep reference collection separate from JobInja-approved product variables. Status values absent or unverified as live states are not fabricated.

| semantic role | source CSS variable | exact value | provenance |
|---|---|---|---|
| canvas | `--color-background` | `#FBFAF9` | body; VERIFIED value |
| surface | `--color-card` | `#FFFFFF` | auth section; VERIFIED value |
| ink | `--color-ink` | `#14201C` | body, heading, input; VERIFIED value |
| ink/muted | `--color-ink-muted` | `#5B6B64` | auth helper paragraph; VERIFIED value |
| ink/faint | `--color-ink-faint` | `#6B7A74` | root variable; component usage unverified; VERIFIED value |
| brand | `--color-brand` | `#0D8F80` | root variable; landing CTA previously measured; VERIFIED value |
| brand/deep | `--color-brand-deep` | `#0A6F63` | auth submit; VERIFIED value |
| brand/on | `--brand-foreground` | `#FFFFFF` | auth submit text; VERIFIED value |
| focus | `--color-ring` | `#0D8F80` | root CSS token; actual focus-state rendering not verified; VERIFIED value |
| border | `--color-border` | `color-mix(in oklab, #14201c 7%, transparent)` | root CSS token; VERIFIED value |
| border/strong | `--color-line` | `color-mix(in oklab, #14201c 12%, transparent)` | root CSS token; VERIFIED value |
| fill | `--color-fill` | `color-mix(in oklab, #14201c 6%, transparent)` | root CSS token; VERIFIED value |
| canvas/muted | `--canvas-muted` | `color-mix(in srgb, #14201c 4%, #fbfaf9)` | root CSS token; VERIFIED value |
| status/success-muted | `--success-muted` | `color-mix(in srgb, #0d8f80 10%, #fff)` | root CSS token; actual live success not verified; VERIFIED value |
| status/warning-muted | `--warning-muted` | `color-mix(in srgb, #b45309 12%, #fff)` | root CSS token; actual warning not verified; VERIFIED value |
| status/error-muted | `--destructive-muted` | `#fef2f2` | root CSS token; actual error not verified; VERIFIED value |
| status/info-muted | `--info-muted` | `color-mix(in srgb, #0d8f80 10%, #fff)` | root CSS token; actual info not verified; VERIFIED value |
| banner/text | `--hero-foreground` | `#F4F7F5` | launch banner; VERIFIED value |
| banner/background | `none measured` | `#1A2420` | launch banner computed background; VERIFIED value |
| validation/text | `none measured` | `#B4432C` | empty form validation paragraph computed text; VERIFIED value |

## Typography

All sampled roles use the computed stack `fontStrut, fontPersian, "Plus Jakarta Sans", "Plus Jakarta Sans Fallback", ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`. The browser read-only evaluation exposes no iterable FontFaceSet; loaded glyph font, actual @font-face declarations, weights and legal availability are **PENDING**. Do not claim fontStrut/fontPersian aliases identify an installable font. Preserve observed reference metrics and annotate unknown family; use licensed JobInja typography separately after owner approval. Do not redistribute fonts.

| route / element | font-size | weight | line-height | letter-spacing | transform | align | style |
|---|---:|---:|---:|---|---|---|---|
| / landing display (`h1`) | 79.9992px | 700 | 111.999px | normal | none | center | normal |
| / landing section heading (`h2`) | 55.9998px | 700 | 64.3998px | normal | none | center | normal |
| / workflow heading (`h3`) | 18px | 700 | 22.5px | normal | none | center | normal |
| / body generic (`body`) | 18px | 400 | 27px | normal | none | start | normal |
| / hero explanatory text (`p`) | 18px | 500 | 25.2px | normal | none | center | normal |
| / header login (`a`) | 14.9994px | 600 | 22.4991px | normal | none | start | normal |
| / language (`a`) | 14.0004px | 600 | 21.0006px | normal | none | start | normal |
| /login auth title (`h1`) | 32.0004px | 800 | 40.0005px | normal | none | start | normal |
| /login auth supporting title (`h2`) | 43.9992px | 800 | 61.5989px | normal | none | start | normal |
| /login auth helper (`p`) | 14.9994px | 600 | 22.4991px | normal | none | start | normal |
| /login validation paragraph (`p`) | 12.9996px | 600 | 19.4994px | normal | none | start | normal |
| /login auth footer (`p`) | 14.0004px | 400 | 21.0006px | normal | none | center | normal |
| /login form label (`label`) | 14.0004px | 700 | 21.0006px | normal | none | start | normal |
| /login input (`input`) | 16.0002px | 400 | 24.0003px | normal | none | start | normal |
| /login submit (`button`) | 14.9994px | 700 | 22.4991px | normal | none | center | normal |
| / public demo selector (`button`) | 18px | 400 | 27px | normal | none | start | normal |

Correction to prior landing body statement: body baseline is 18px/27px weight 400, but the specific hero explanatory paragraph is 18px/25.2px weight 500. Auth h1 uses 800 rather than landing h1 700. Actual numeric/card typography, table labels/rows, dialog typography and responsive type transformations remain PENDING.

## Measured layout and component geometry

CSS values are exact strings; measured bounds are rounded to 0.01 CSS px. Extremely large computed pill radius represents fully rounded caps, not a practical design-system radius.

| route / role | bounds (W × H px) | padding block start / end | padding inline start / end | gap | radius | border top | shadow |
|---|---:|---|---|---|---|---|---|
| / public topbar | 1353 × 72 | 0px / 0px | 28.0008px / 28.0008px | 12.0006px | 0px | 0px oklab(0.230675 -0.0184516 0.00261448 / 0.07) | none |
| / hero | 1232 × 1002.61 | 64.0008px / 79.9992px | 28.0008px / 28.0008px | normal | 0px | 0px oklab(0.230675 -0.0184516 0.00261448 / 0.07) | none |
| / statistics | 1232 × 737.86 | 95.9994px / 95.9994px | 28.0008px / 28.0008px | normal | 0px | 0px oklab(0.230675 -0.0184516 0.00261448 / 0.07) | none |
| / workflow | 1232 × 547.81 | 95.9994px / 95.9994px | 28.0008px / 28.0008px | normal | 0px | 0px oklab(0.230675 -0.0184516 0.00261448 / 0.07) | none |
| / AI example | 1232 × 849.67 | 95.9994px / 95.9994px | 28.0008px / 28.0008px | normal | 0px | 0px oklab(0.230675 -0.0184516 0.00261448 / 0.07) | none |
| / header login | 60.22 × 39.98 | 0px / 0px | 16.0002px / 16.0002px | normal | 3.35544e+07px | 1px oklab(0.230675 -0.0184516 0.00261448 / 0.12) | none |
| / expanded demo selector | 466.67 × 124.95 | 19.9998px / 19.9998px | 0px / 0px | 16.0002px | 0px | 0px oklab(0.230675 -0.0184516 0.00261448 / 0.07) | none |
| / collapsed demo selector | 466.67 × 68.97 | 19.9998px / 19.9998px | 0px / 0px | 16.0002px | 0px | 0px oklab(0.230675 -0.0184516 0.00261448 / 0.07) | none |
| /login auth topbar | 681.5 × 79.98 | 19.9998px / 19.9998px | 28.0008px / 28.0008px | 12.0006px | 0px | 0px oklab(0.230675 -0.0184516 0.00261448 / 0.07) | none |
| /login login card | 439.98 × 553.91 | 0px / 0px | 0px / 0px | normal | 23.9994px | 1px oklab(0.230675 -0.0184516 0.00261448 / 0.07) | rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(20, 32, 28, 0.06) 0px 16px 40px 0px |
| /register register card | 439.98 × 543.41 | 0px / 0px | 0px / 0px | normal | 23.9994px | 1px oklab(0.230675 -0.0184516 0.00261448 / 0.07) | rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(20, 32, 28, 0.06) 0px 16px 40px 0px |
| /login auth supporting half | 681.5 × 936 | 16.0002px / 16.0002px | 0px / 16.0002px | normal | 0px | 0px oklab(0.230675 -0.0184516 0.00261448 / 0.07) | none |
| /login auth input | 373.98 × 48 | 0px / 0px | 16.0002px / 16.0002px | normal | 12.0006px | 1px oklab(0.230675 -0.0184516 0.00261448 / 0.12) | rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(0, 0, 0, 0) 0px 0px 0px 0px, rgba(0, 0, 0, 0) 0px 0px 0px 0px |
| /login submit | 373.98 × 48 | 0px / 0px | 16.0002px / 16.0002px | 7.9992px | 3.35544e+07px | 1px rgba(0, 0, 0, 0) | none |
| /login alternate action | 373.98 × 48 | 0px / 0px | 16.0002px / 16.0002px | 12.0006px | 3.35544e+07px | 1px oklab(0.230675 -0.0184516 0.00261448 / 0.12) | none |

Root card shadow: `0 1px 2px #14201c0a, 0 12px 28px -24px #14201c59`. Radius variables in rem are in raw evidence; the component bounds above are measured. No sidebar width, table dimensions, dialog, drawer, real chart, or live app workflow geometry exists in the accessible public evidence. Do not substitute marketing cards for operating HR data tables. For JobInja adopt principles within the existing distinct identity, not a pixel-identical clone.

## Route and responsive verification

All seven routes explicitly revisited; each redirected to https://applylink.ai/ and rendered the public launch heading. Requested: /universities, /programs, /faculty, /cv, /chat, /blog, /people. Authorized browser sign-in offered through secure interface; declined. No sign-in attempted, no credentials captured, no further attempt.

Local Playwright package is installed, but /usr/bin/chromium is a wrapper pointing to missing /usr/lib/chromium/chromium; direct launch failed with TargetClosedError. Cloud browser Playwright DOM inspection worked at 1363 × 936, DPR 1, but did not expose a documented viewport resize API. Five target sizes (1440×1000, 1280×800, 768×1024, 390×844, 360×800) remain BLOCKED. Desktop DOM reports scrollWidth 1411 for login/register vs innerWidth 1363: possible horizontal overflow at that desktop state; investigate with actual viewport tests; no mobile conclusion.

## Figma connection and implementation handoff

Connected Figma whoami returned UNAUTHORIZED: OAuth reauthentication required. Secure connector reconnection was requested. No file key, URL, page, screenshot import, variable, text style, or component exists as a result of this phase. Do not claim Figma completion. When OAuth succeeds, identify the plan (if multiple plans, ask owner), create the requested Design file and use ten specified pages. Import only verified, sanitized images from the curated evidence folder via Figma upload; retain IDs/dates/source. Use exact verified reference tokens above, note transparent mixes as CSS rather than inventing flattened colors, and create separate original JobInja adaptation components. Actual font rendering must be verified before selecting Figma font; if unavailable record measured style values and use clearly labeled licensed alternatives for mockups only.

## Repository gate and acceptance

Required first-agent source and destination mount remain absent, current historical checkout c43363304eeba4eacf97e91e6c683a487f8539b6 clean, ed010ad92ef85fdf0658c61b6e5452605b586498 absent. No design branch or commit; this independent package is not on GitHub. No application edits or production deployment.

| Acceptance item | Status |
|---|---|
| Preserve 23 original / 15 curated | VERIFIED (prior evidence retained) |
| All accessible panels | VERIFIED for public coverage; private BLOCKED |
| Revisit 7 blocked routes | VERIFIED redirects |
| All required viewport captures | BLOCKED |
| Computed typography | VERIFIED public roles; actual loaded faces / private roles PENDING |
| Color palette | VERIFIED public root tokens / sampled elements; live-state colors PENDING |
| Layout geometry | VERIFIED public fields/cards/sections; private layout PENDING |
| Figma reference file / reusable tokens / styles | BLOCKED OAuth |
| Figma screenshots and mapping | BLOCKED OAuth |
| Guide links to Figma | PENDING until genuine file exists |
| No application source modified | VERIFIED |
| Local design commit | BLOCKED repository mount |
| Working tree clean | VERIFIED historical checkout only |
| No GitHub publication or deployment | VERIFIED |
