# Final research acceptance and resumption record

**Date:** 2026-12-26 · **Overall status: BLOCKED — partial research delivery, not implementation approval.**

## Checkpoint continuation — 2026-12-26

Starting revision verified locally and by remote refs: `b9b14ef5bfe70a98eeb1bd592acb5f69625eaa6e`; dedicated worktree clean; remote main `b89faecda3c60d25869ba0eb40e86dc8127ac55a`. No application, production or unrelated changes.

| Area | Evidence from this continuation | Result |
|---|---|---|
| Figma connector | One targeted read of the 14 existing mapping frames returned “You've reached the Figma MCP tool call limit on the Starter plan” (INVALID_ARGUMENT). Identity check confirms Starter/View seat. This is the MCP rate limit, not a three-page edit restriction. No repeated call or upgrade. | BLOCKED |
| Normal Figma web editor | Existing file opened at mapping board 6:2; the editor displayed “We can't open this file because WebGL isn't supported, or is disabled, in your browser.” No live canvas or editing controls available. | BLOCKED |
| Mapping visual acceptance / clipping | 0/14 newly inspected; 0 live repairs. Existing archived IDs, components, and creation evidence remain intact. | BLOCKED |
| Exact viewport evidence | Local Playwright launch failed because its chromium_headless_shell executable does not exist; system wrapper target absent; no installed alternative or cached distribution package identified. Earlier official installer HTTP 403. Cloud browser exposes no viewport setter or CDP session. 0/5 actual sizes newly captured. | BLOCKED |
| Rendered fonts | No browser-level platform font readback; existing computed CSS declarations remain historical evidence. | BLOCKED |
| Additional public reference | Focused official-domain and quoted-name public search returned no indexed ApplyLink panel/tutorial; generic similarly named products were excluded. Existing public examples remain distinct from all seven redirected private routes. No authentication bypass or account creation. | PARTIAL |
| Capture runner | Added executable [research-only capture runner](capture_reference_acceptance.py) with exact viewport checks, full pages, private hashes, CDP glyph usage, synthetic shaping fixture and navigation probe. Syntax/import plus PNG dimensions/hash fixture passed; no real browser run. | PARTIAL |
| Figma QA helper | Added [guarded RTL helper](figma-rtl-acceptance.js): audit 14 stored frame/instance pairs, preview only by default, explicit targeted source component repair after live overflow evidence. JS syntax and mock geometry/dry-run/unknown-ID guard passed; no live Figma execution. | PARTIAL |
| Private reference assets | 17 curated JPGs present in the separate private research package; previous hashes/placement references retained. At least the original REF-001 image is also indexed in the existing private Library archive. Public branch includes no image bytes or browser/credential files. | PASS — VERIFIED |

**Owner-dependent unblock:** provide access to an authorized Figma edit-capable environment where the existing file opens (MCP allowance or WebGL-capable Figma editor with edit access), a working local Chromium with Playwright/CDP and permitted network access, and an authorized ApplyLink account if the protected panels must be researched. Do not incur subscription costs or change account permissions without approval. Use the existing IDs and preserve all current components; no duplicate file or pages.

### Targeted Figma repair execution, when live access is restored

Load the Figma skill, then run the body of `figma-rtl-acceptance.js` in the existing file with the final expression `return await jobinjaRtlAcceptance(figma, {mode:"audit"});`. Audit output distinguishes failed/missing node relationships, horizontal/vertical overflow, label alignment, style reference and actual main component. Geometry PASS is not visual acceptance. Use only main component IDs proven by the latest live overflow read. Invoke repair mode with those IDs first as preview (no apply flag); review geometry and fonts, then set `apply:true` only for confirmed candidates. This changes direct child sizing/wrapping without recreating a node, detaching an instance or changing typography. Repeat the mapping audit and render all 14 frames at native scale; review line breaks, RTL alignment, clipping, vertical height and references. Unsuitable source structure must be manually inspected. No test result from the mock represents live Figma.

## Delivery-branch execution — actual local shaping evidence

The delivery branch cherry-picks the six-file published checkpoint from then-current main. A newly executed independent synthetic test uses the six existing `SAMPLES` from the capture runner (not a recreated browser capture). System RAQM 0.11.0 / HarfBuzz 14.5.0 / FriBidi 1.0.16 resolved requested Vazirmatn to Noto Sans Arabic Regular, not the intended font. Actual rendered private fixture inspected at 320×392 pixels; [measurements and hash](local-persian-shaping-evidence.json) are public.

At 18px text / 27px line-height / 260px text width: all measured wrapped lines fit horizontally; Persian joins, Arabic/Persian variants, numerals, ZWNJ and diacritics rendered. ZWNJ changes advance from 40.062 to 46.078px. Two lines exceeded the fixed vertical budget. Latin characters, parentheses and slash lack coverage in this single font and display missing-glyph boxes. This establishes a **PARTIAL** local shaping result and requires a real fallback stack, not a global font-size reduction. It is not ApplyLink's rendered font, JobInja's licensed Vazirmatn, or CDP glyph-level acceptance.

No new alternate desktop or browser execution session was exposed; no live Figma repairs, 0/14 newly accepted frames, 0/5 exact browser captures, actual reference glyph counts NOT TESTED. Owner action: connect an existing edit-capable Figma Desktop/WebGL session and an authorized Playwright Chromium/CDP environment; provide normal authorized ApplyLink sign-in only if private panels are necessary.

## Historical browser verification
VERIFIED: live public prelaunch at 1363×936 CSS px, computed color and typography metrics rechecked; login heading 32.0004 / 40.0005 px, 800; supporting heading 43.9992 / 61.5989, 800; input 373.984×48, radius 12.0006, inline padding 16.0002; submit height 48, #0A6F63 on white text. Root background #FBFAF9, ink #14201C, brand #0D8F80, deep action #0A6F63. Prior geometry and measurement files remain the detailed record. [Browser recheck](final-browser-recheck.json).

All seven product URLs revisited: /universities, /programs, /faculty, /cv, /chat, /blog and /people return the publicly rendered launch page, not an actual private panel. [Route results, UTC 12:00:27–32](final-route-recheck.json). Secure sign-in was not authorized through the approval gate; no credentials used or bypass attempted. Private reference remains BLOCKED until an authorized account and confirmed sign-in permission are supplied.

FontFaceSet status loaded and checks true for the declared aliases and Latin fallback on Persian/Latin samples. Neither actual face inventory nor per-glyph rendering is exposed by this browser interface; a true check does not prove which font drew glyphs. Actual Persian glyph face is BLOCKED. JobInja’s proposed Vazirmatn is distinct; test Persian joins, optional diacritics, numerals, ZWNJ, Latin and mixed RTL/LTR text before acceptance.

## Figma and mapping QA
Existing [Figma research file](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t): archived creation and ten-board render evidence confirm three Starter pages, 17 image imports, 69 variables, 23 text styles, ten editable component studies, and 14 mapping frames. Current read-only Figma call returned Starter MCP rate limit. No file duplicated, no new variables, no paid upgrade.
- VERIFIED: 17/17 local image hashes; archived import receipts and board placement IDs. The original 23 raw files were previously checked, but no longer mounted.
- VERIFIED: [offline audit](FINAL_TOKEN_AUDIT.md) of all 69 variable values and 23 style metrics; live aliases, scopes and complete style properties BLOCKED.
- BLOCKED: known RTL labels clip in some instances resized from 460px to 396px. In the existing component, set the wrapping text child to horizontal FILL within auto-layout (or change child width with a safe targeted edit). Check every instance at full size, longest labels, no truncation/overflow, component sizes, and re-render all 14 mapping frames. Do not re-create components or imports.
- BLOCKED: current live navigation/readback and final per-frame visual acceptance. Stored node links below are the archived IDs, not freshly confirmed live.

| Module | Existing Figma frame | Instance | Evidence | Current QA |
|---|---|---|---|---|
| Dashboard | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-6) | 6:12 | REF-003/004/007 | BLOCKED final visual acceptance |
| Applicant List | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-18) | 6:24 | REF-005/003 | BLOCKED final visual acceptance |
| Search & Filter | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-30) | 6:36 | REF-005/011 | BLOCKED final visual acceptance |
| Applicant Profile | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-43) | 6:49 | REF-005/008/015 | BLOCKED final visual acceptance |
| Resume Preview | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-55) | 6:61 | REF-008/015 | BLOCKED final visual acceptance |
| AI Evaluation | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-67) | 6:73 | REF-005–008/025 | BLOCKED final visual acceptance |
| Evidence | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-80) | 6:86 | REF-007/008/015 | BLOCKED final visual acceptance |
| HR Review | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-92) | 6:98 | REF-007/014/024 | BLOCKED final visual acceptance |
| Job Postings | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-104) | 6:110 | REF-003/005 | BLOCKED final visual acceptance |
| Scan History | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-117) | 6:123 | REF-004/006/007 | BLOCKED final visual acceptance |
| Workflow & Activity | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-129) | 6:135 | REF-004/006/007/024 | BLOCKED final visual acceptance |
| Reports | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-141) | 6:147 | REF-003/005/008 | BLOCKED final visual acceptance |
| System Health | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-154) | 6:160 | REF-003/004/007 | BLOCKED final visual acceptance |
| Settings | [Frame](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-166) | 6:172 | REF-011–016 | BLOCKED final visual acceptance |

## Acceptance checklist
| Requirement | Status |
|---|---|
| Existing Figma file, 3 pages, 10 boards, 17 imports | VERIFIED archived creation/renders; live readback BLOCKED |
| Variable and typography audit | VERIFIED offline 69/69 and 23/23; live property audit BLOCKED |
| Clipping fixed / all 14 boards reviewed individually | BLOCKED |
| Navigation and frame links | VERIFIED ledger IDs; live link check BLOCKED |
| Actual font rendering | BLOCKED; declared stack and measurements VERIFIED |
| Persian compatibility | INFERRED design guidance; actual glyph and shaping tests PENDING |
| Public colors and layout | VERIFIED computed values; private states BLOCKED |
| 1440×1000 | BLOCKED |
| 1280×800 | BLOCKED |
| 768×1024 | BLOCKED |
| 390×844 | BLOCKED |
| 360×800 | BLOCKED |
| Accessible public routes | VERIFIED earlier coverage, latest landing/login recheck |
| Private routes | VERIFIED seven redirects; authorized workspace BLOCKED |
| Screenshot index, rights, no fabricated screens | VERIFIED |
| Design guide, token tables, component catalog, mapping and roadmap | VERIFIED reviewed documentation; future implementation INFERRED |
| Responsive guide | VERIFIED proposed rules and test procedure; actual sizes BLOCKED |
| RefRo retirement | VERIFIED historical records only |
| Base revision | VERIFIED public main b89faecda3c60d25869ba0eb40e86dc8127ac55a; first-agent history BLOCKED |
| Design branch separate from automation | VERIFIED isolated worktree and dedicated branch |
| Third-party screenshot redistribution | NOT APPLICABLE; no screenshots included |
| Application source, automation, production changes, merge, release, deploy | NOT APPLICABLE; outside authorized scope |

## Repository and publication boundary
Owner-authorized fallback uses verified latest public main, not the unavailable first-agent commit ed010ad92ef85fdf0658c61b6e5452605b586498. The original mounted current branch is untouched. Only docs/design research paths may enter the dedicated branch `feat/jobinja-design-reference-research`. No screenshots or unrelated user material; no application change, PR, release, or deployment. Commit and remote branch verification must occur outside this report and be reported with the exact commit SHA.

## Resume in order
1. Wait for existing Figma allowance; use stored IDs, repair clipped labels, check all 14 instances and navigation, read back bindings and styles.
2. Run [capture procedure](responsive-font-capture-procedure.md) with a working local Chromium; keep images private. Do not resize existing captures or claim mobile proof.
3. Obtain explicit authorization for reference account access, then inspect genuine private panels only if accessible.
4. Update measurements and acceptance without overwriting existing evidence; review original JobInja design with owner. No implementation until automation completion and approval.
