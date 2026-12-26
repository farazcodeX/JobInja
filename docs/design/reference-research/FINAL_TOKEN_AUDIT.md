# Final token and typography audit — 2026-12-26

**Scope:** all 69 saved variable records and all 23 saved text style records, compared to observed browser measurements, the public JobInja standard at b89faec, or proposed values. This is an offline audit of creation readback, not a new Figma API readback. Live alias bindings, variable scopes, style properties, and repaired layout remain BLOCKED by the Figma Starter tool limit. No duplicates created.

| Collection | Variable | ID | Recorded value | Evidence / result |
|---|---|---|---|---|
| ApplyLink — public reference | primitive/fbfaf9 | `VariableID:3:3` | #FBFAF9 | VERIFIED value match: color/background/page; live alias binding BLOCKED |
| ApplyLink — public reference | color/background/page | `VariableID:3:4` | #FBFAF9 | VERIFIED recorded value — root --color-background; body |
| ApplyLink — public reference | primitive/ffffff | `VariableID:3:5` | #FFFFFF | VERIFIED value match: color/background/surface, color/action/on-primary; live alias binding BLOCKED |
| ApplyLink — public reference | color/background/surface | `VariableID:3:6` | #FFFFFF | VERIFIED recorded value — root --color-card; auth section |
| ApplyLink — public reference | primitive/14201c | `VariableID:3:7` | #14201C | VERIFIED value match: color/text/primary; live alias binding BLOCKED |
| ApplyLink — public reference | color/text/primary | `VariableID:3:8` | #14201C | VERIFIED recorded value — root --color-ink; body |
| ApplyLink — public reference | primitive/5b6b64 | `VariableID:3:9` | #5B6B64 | VERIFIED value match: color/text/secondary; live alias binding BLOCKED |
| ApplyLink — public reference | color/text/secondary | `VariableID:3:10` | #5B6B64 | VERIFIED recorded value — root --color-ink-muted; helper text |
| ApplyLink — public reference | primitive/6b7a74 | `VariableID:3:11` | #6B7A74 | VERIFIED value match: color/text/muted; live alias binding BLOCKED |
| ApplyLink — public reference | color/text/muted | `VariableID:3:12` | #6B7A74 | VERIFIED recorded value — root --color-ink-faint; usage pending |
| ApplyLink — public reference | primitive/0d8f80 | `VariableID:3:13` | #0D8F80 | VERIFIED value match: color/brand/primary, color/focus/ring, color/chart/teal; live alias binding BLOCKED |
| ApplyLink — public reference | color/brand/primary | `VariableID:3:14` | #0D8F80 | VERIFIED recorded value — root --color-brand |
| ApplyLink — public reference | primitive/0a6f63 | `VariableID:3:15` | #0A6F63 | VERIFIED value match: color/action/primary; live alias binding BLOCKED |
| ApplyLink — public reference | color/action/primary | `VariableID:3:16` | #0A6F63 | VERIFIED recorded value — root --color-brand-deep; auth submit |
| ApplyLink — public reference | color/action/on-primary | `VariableID:3:17` | #FFFFFF | VERIFIED recorded value — root --brand-foreground; auth submit |
| ApplyLink — public reference | color/focus/ring | `VariableID:3:18` | #0D8F80 | VERIFIED recorded value — root --color-ring; focus rendering pending |
| ApplyLink — public reference | primitive/border-default | `VariableID:3:19` | #14201C alpha 0.07 | VERIFIED value match: color/border/default; live alias binding BLOCKED |
| ApplyLink — public reference | color/border/default | `VariableID:3:20` | #14201C alpha 0.07 | VERIFIED recorded value — root --color-border |
| ApplyLink — public reference | primitive/border-strong | `VariableID:3:21` | #14201C alpha 0.12 | VERIFIED value match: color/border/strong; live alias binding BLOCKED |
| ApplyLink — public reference | color/border/strong | `VariableID:3:22` | #14201C alpha 0.12 | VERIFIED recorded value — root --color-line |
| ApplyLink — public reference | primitive/background-fill | `VariableID:3:23` | #14201C alpha 0.06 | VERIFIED value match: color/background/fill; live alias binding BLOCKED |
| ApplyLink — public reference | color/background/fill | `VariableID:3:24` | #14201C alpha 0.06 | VERIFIED recorded value — root --color-fill |
| ApplyLink — public reference | primitive/fef2f2 | `VariableID:3:25` | #FEF2F2 | VERIFIED value match: color/status/error-muted; live alias binding BLOCKED |
| ApplyLink — public reference | color/status/error-muted | `VariableID:3:26` | #FEF2F2 | VERIFIED recorded value — root --destructive-muted; state unverified |
| ApplyLink — public reference | primitive/b4432c | `VariableID:3:27` | #B4432C | VERIFIED value match: color/validation/text; live alias binding BLOCKED |
| ApplyLink — public reference | color/validation/text | `VariableID:3:28` | #B4432C | VERIFIED recorded value — prior auth validation paragraph |
| ApplyLink — public reference | primitive/3b82f6 | `VariableID:3:29` | #3B82F6 | VERIFIED value match: color/chart/blue; live alias binding BLOCKED |
| ApplyLink — public reference | color/chart/blue | `VariableID:3:30` | #3B82F6 | VERIFIED recorded value — prior stat sparkline |
| ApplyLink — public reference | primitive/b45309 | `VariableID:3:31` | #B45309 | VERIFIED value match: color/chart/amber; live alias binding BLOCKED |
| ApplyLink — public reference | color/chart/amber | `VariableID:3:32` | #B45309 | VERIFIED recorded value — prior stat sparkline |
| ApplyLink — public reference | color/chart/teal | `VariableID:3:33` | #0D8F80 | VERIFIED recorded value — stat foreground only; chart role INFERRED |
| ApplyLink — public reference | primitive/1a2420 | `VariableID:3:34` | #1A2420 | VERIFIED value match: color/banner/background; live alias binding BLOCKED |
| ApplyLink — public reference | color/banner/background | `VariableID:3:35` | #1A2420 | VERIFIED recorded value — prior launch banner background |
| ApplyLink — public reference | primitive/f4f7f5 | `VariableID:3:36` | #F4F7F5 | VERIFIED value match: color/banner/foreground; live alias binding BLOCKED |
| ApplyLink — public reference | color/banner/foreground | `VariableID:3:37` | #F4F7F5 | VERIFIED recorded value — prior --hero-foreground |
| ApplyLink — public reference | primitive/stat-teal-surface | `VariableID:3:38` | sRGB 0.914588, 0.960471, 0.955176, 1.000000 | VERIFIED value match: color/stat/teal-surface; live alias binding BLOCKED |
| ApplyLink — public reference | color/stat/teal-surface | `VariableID:3:39` | sRGB 0.914588, 0.960471, 0.955176, 1.000000 | VERIFIED recorded value — computed .warm-stat index 0 |
| ApplyLink — public reference | primitive/stat-blue-surface | `VariableID:3:40` | sRGB 0.930824, 0.955882, 0.996824, 1.000000 | VERIFIED value match: color/stat/blue-surface; live alias binding BLOCKED |
| ApplyLink — public reference | color/stat/blue-surface | `VariableID:3:41` | sRGB 0.930824, 0.955882, 0.996824, 1.000000 | VERIFIED recorded value — computed .warm-stat index 1 |
| ApplyLink — public reference | primitive/stat-amber-surface | `VariableID:3:42` | sRGB 0.973529, 0.939294, 0.913176, 1.000000 | VERIFIED value match: color/stat/amber-surface; live alias binding BLOCKED |
| ApplyLink — public reference | color/stat/amber-surface | `VariableID:3:43` | sRGB 0.973529, 0.939294, 0.913176, 1.000000 | VERIFIED recorded value — computed .warm-stat index 2 |
| ApplyLink — public reference | primitive/stat-blue-badge | `VariableID:3:44` | sRGB 0.892392, 0.931373, 0.995059, 1.000000 | VERIFIED value match: color/stat/blue-badge; live alias binding BLOCKED |
| ApplyLink — public reference | color/stat/blue-badge | `VariableID:3:45` | sRGB 0.892392, 0.931373, 0.995059, 1.000000 | VERIFIED recorded value — computed .warm-stat-added index 0 |
| ApplyLink — public reference | primitive/stat-amber-badge | `VariableID:3:46` | sRGB 0.958824, 0.905569, 0.864941, 1.000000 | VERIFIED value match: color/stat/amber-badge; live alias binding BLOCKED |
| ApplyLink — public reference | color/stat/amber-badge | `VariableID:3:47` | sRGB 0.958824, 0.905569, 0.864941, 1.000000 | VERIFIED recorded value — computed .warm-stat-added index 1 |
| JobInja — existing identity | primitive/f5f5fa | `VariableID:3:49` | #F5F5FA | VERIFIED value match: color/background/page; live alias binding BLOCKED |
| JobInja — existing identity | color/background/page | `VariableID:3:50` | #F5F5FA | VERIFIED against UI/UX standard lines 14–22 |
| JobInja — existing identity | primitive/ffffff | `VariableID:3:51` | #FFFFFF | VERIFIED value match: color/background/surface; live alias binding BLOCKED |
| JobInja — existing identity | color/background/surface | `VariableID:3:52` | #FFFFFF | VERIFIED against UI/UX standard lines 14–22 |
| JobInja — existing identity | primitive/24213f | `VariableID:3:53` | #24213F | VERIFIED value match: color/text/primary; live alias binding BLOCKED |
| JobInja — existing identity | color/text/primary | `VariableID:3:54` | #24213F | VERIFIED against UI/UX standard lines 14–22 |
| JobInja — existing identity | primitive/6f6d82 | `VariableID:3:55` | #6F6D82 | VERIFIED value match: color/text/secondary; live alias binding BLOCKED |
| JobInja — existing identity | color/text/secondary | `VariableID:3:56` | #6F6D82 | VERIFIED against UI/UX standard lines 14–22 |
| JobInja — existing identity | primitive/5146b7 | `VariableID:3:57` | #5146B7 | VERIFIED value match: color/action/primary; live alias binding BLOCKED |
| JobInja — existing identity | color/action/primary | `VariableID:3:58` | #5146B7 | VERIFIED against UI/UX standard lines 14–22 |
| JobInja — existing identity | primitive/40369f | `VariableID:3:59` | #40369F | VERIFIED value match: color/action/strong; live alias binding BLOCKED |
| JobInja — existing identity | color/action/strong | `VariableID:3:60` | #40369F | VERIFIED against UI/UX standard lines 14–22 |
| JobInja — existing identity | primitive/167451 | `VariableID:3:61` | #167451 | VERIFIED value match: color/status/success; live alias binding BLOCKED |
| JobInja — existing identity | color/status/success | `VariableID:3:62` | #167451 | VERIFIED against UI/UX standard lines 14–22 |
| JobInja — existing identity | primitive/926b19 | `VariableID:3:63` | #926B19 | VERIFIED value match: color/status/warning; live alias binding BLOCKED |
| JobInja — existing identity | color/status/warning | `VariableID:3:64` | #926B19 | VERIFIED against UI/UX standard lines 14–22 |
| JobInja — existing identity | primitive/a63c4a | `VariableID:3:65` | #A63C4A | VERIFIED value match: color/status/error; live alias binding BLOCKED |
| JobInja — existing identity | color/status/error | `VariableID:3:66` | #A63C4A | VERIFIED against UI/UX standard lines 14–22 |
| Reference / computed geometry | spacing/card-padding | `VariableID:3:68` | 23.9994 px | VERIFIED recorded browser geometry |
| Reference / computed geometry | spacing/stat-grid-gap | `VariableID:3:69` | 19.9998 px | VERIFIED recorded browser geometry |
| Reference / computed geometry | spacing/input-inline | `VariableID:3:70` | 16.0002 px | VERIFIED recorded browser geometry |
| Reference / computed geometry | radius/card | `VariableID:3:71` | 16.0002 px | VERIFIED recorded browser geometry |
| Reference / computed geometry | radius/auth-card | `VariableID:3:72` | 23.9994 px | VERIFIED recorded browser geometry |
| Reference / computed geometry | radius/input | `VariableID:3:73` | 12.0006 px | VERIFIED recorded browser geometry |

## Typography

Reference styles use the available declared Latin fallback, Plus Jakarta Sans, not a verified Persian face. JobInja styles are proposed Vazirmatn; actual shaping, mixed-script fallback and current Figma live properties remain BLOCKED. Values compared within 0.001 CSS px. Reference: [first measurements](FIGMA_FIRST_MEASUREMENT_ADDENDUM.md), [stat/demo measurements](FIGMA_CONNECTED_CONTINUATION.md), [latest recheck](final-browser-recheck.json).

| Style | ID | Recorded family | Size / weight / line-height (px) | Result |
|---|---|---|---|---|
| Reference metrics / declared Latin fallback / Display | `S:946057e6427145dfe644a3d238532d259860ef30,` | Plus Jakarta Sans | 79.9992 / 700 / 111.9990 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Section | `S:9b5462eade3acd251708d0b046c465c2c051afe4,` | Plus Jakarta Sans | 55.9998 / 700 / 64.3998 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Auth title | `S:f679eb578f70c2069127561ba9550d6598a36507,` | Plus Jakarta Sans | 32.0004 / 800 / 40.0005 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Auth supporting | `S:b51ea534a360aebed42df02886f0cd8877e17a9c,` | Plus Jakarta Sans | 43.9992 / 800 / 61.5989 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Workflow heading | `S:854a00a8cdde92949f1f5c9b3e55f20e6b8ad26e,` | Plus Jakarta Sans | 18.0000 / 700 / 22.5000 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Body | `S:e47d3f0d0ba86af467f79a52c9ef6b653b02cc2d,` | Plus Jakarta Sans | 18.0000 / 400 / 27.0000 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Hero supporting | `S:24b439d797ba90cf04f99a54484ac2b5bb6369ac,` | Plus Jakarta Sans | 18.0000 / 500 / 25.2000 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Nav | `S:9d096822934f6573a9a5713691a4101a84a80786,` | Plus Jakarta Sans | 14.9994 / 600 / 22.4991 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Label | `S:88c5b8f6a36ed39c01a856d4baa4ff489f5e3639,` | Plus Jakarta Sans | 14.0004 / 700 / 21.0006 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Input | `S:5f0d93c1227f87022f56ecf3e1d1aa0a03717bbf,` | Plus Jakarta Sans | 16.0002 / 400 / 24.0003 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Auth button | `S:da1253521dc4c8cb67535f40c914d7578a257a61,` | Plus Jakarta Sans | 14.9994 / 700 / 22.4991 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Validation | `S:ca76805662e6bb502aee52f603e0703fa76a8386,` | Plus Jakarta Sans | 12.9996 / 600 / 19.4994 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Caption | `S:62d0cb5e4676458d41a604312ac50fac1ca7efe1,` | Plus Jakarta Sans | 14.0004 / 400 / 21.0006 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Metric value | `S:6c0a4c854d766efa1e3571739b317b35e9cd4127,` | Plus Jakarta Sans | 55.9998 / 700 / 61.5998 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Metric label | `S:a11778602e9c1ec6d47d2c1961153045e3598f54,` | Plus Jakarta Sans | 16.0002 / 600 / 24.0003 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Badge | `S:8786920b896b6f9995f274a7e9c291d2a6b20672,` | Plus Jakarta Sans | 12.9996 / 600 / 19.4994 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Demo result row | `S:5eaa2632d29816a2151f7567fd1d5389811c6337,` | Plus Jakarta Sans | 14.9994 / 400 / 23.9990 | VERIFIED recorded metrics; actual face BLOCKED |
| Reference metrics / declared Latin fallback / Demo button | `S:300e6303fba7918664954a3ddb49ff2e6dc37e34,` | Plus Jakarta Sans | 12.9996 / 700 / 19.4994 | VERIFIED recorded metrics; actual face BLOCKED |
| JobInja / proposed RTL / Page title | `S:68be64291708e941f6d892b912109ea0a01a9d38,` | Vazirmatn | 28.0000 / 700 / 42.0000 | INFERRED proposal; shaping PENDING |
| JobInja / proposed RTL / Section | `S:ab4a4635683d9a0f7599839d6421e875274d5637,` | Vazirmatn | 20.0000 / 700 / 32.0000 | INFERRED proposal; shaping PENDING |
| JobInja / proposed RTL / Body | `S:1579828766ec3e3f824807d9233a04f281851ba1,` | Vazirmatn | 14.0000 / 400 / 24.0000 | INFERRED proposal; shaping PENDING |
| JobInja / proposed RTL / Label | `S:1f24887a24aeed1091d9cb8b6e34bdc0476f7a12,` | Vazirmatn | 13.0000 / 500 / 22.0000 | INFERRED proposal; shaping PENDING |
| JobInja / proposed RTL / Metric | `S:9e49be5bf73eda724d72e9d1fad4079f6fe42657,` | Vazirmatn | 30.0000 / 700 / 42.0000 | INFERRED proposal; shaping PENDING |

## Audit conclusions

- 69/69 records checked: 24 ApplyLink semantic roles, 9 JobInja semantic roles, 30 deduplicated primitives and 6 geometry variables. Intentional shared values are not duplicate roles.
- 23/23 recorded typography metrics checked; 18 measured and 5 proposed.
- PENDING: declared status mixes and stat alpha-border roles not yet represented by variables; add only after evaluating necessity, not duplicate existing primitives.
- BLOCKED: live Figma readback, exact font faces, glyph-level Persian rendering, letter-spacing/variable-scope verification and clipped instance repair.
