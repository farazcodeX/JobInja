# JobInja reference design guide — ApplyLink research
**Status: PROPOSED / FIGMA CONNECTED, OVERALL RESEARCH PARTIALLY VERIFIED**  ·  2026-12-26

This is a research-only design blueprint for JobInja, not a redesign or approval to implement. Primary reference: https://applylink.ai/. Use its transferable principles, never reconstruct a proprietary screen, brand, logo, copy, asset or unique animation. JobInja retains its Persian HR identity, existing purple accent and architecture. The current [JobInja UI/UX standard](JOBINJA_UI_UX_STANDARD.md) stays authoritative until owner approval; it is not replaced. The standard is unchanged in the verified public baseline. The supplied NOCTA guide is domain-specific; its transferable accessibility, governance and consistency standards already inform JobInja's adopted standard.

## 1. Evidence boundaries
VERIFIED: eight rendered public routes/locale views, five public AI example outcomes, loading state, public metrics/workflow, empty authentication forms, 17 curated genuine reference images (23 original captures, 8 redundant/transitional excluded; two additional demo captures). Seven product routes redirect to prelaunch landing on latest recheck. Only 1363×936 CSS px DPR 1 desktop observed. BLOCKED: signed-in app, actual shell, tables, dialogs, deeper interactions, all five requested viewport sizes, actual glyph font identity, live Figma bindings and clipped-instance repair. The public design-research branch is based on verified `origin/main` because the first-agent history is unavailable; no application modifications. [Research index](reference-research/README.md), [screenshot index](reference-research/screenshot-index.md), [coverage](reference-research/navigation-and-page-inventory.md), [final acceptance](reference-research/FINAL_RESEARCH_ACCEPTANCE.md).

## 2. Product principles
- Operational clarity: prioritize actual HR work, candidate context, resume availability, evaluations, review state and meaningful next steps; no marketing hero on dashboard.
- Trust: distinguish technical checkpoints from HR stages, unapproved rubric from completed evaluation, securely archived original from extracted text, configured integration from verified operational status. Never invent statuses or scores; make missing evidence explicit.
- Focus: each page has one meaningful primary action, secondary actions adjacent, protected/destructive operations separate. High-stakes decisions stay human-owned; AI evidence never implies approval or ranking action.
- Legibility: warm/quiet surface hierarchy, strong text contrast, consistent spacing, restrained tints and compact information groups. Take the design principle from REF-003/004/007 without copying visual identity.
- Reuse: keep vanilla HTML/CSS/JS, Flask/Gunicorn, Playwright, persistent JSON, integration and existing API contracts. Centralize tokens and reuse components; no new framework.

## 3. Global shell and navigation (PROPOSED)
Right-side RTL existing module navigation, distinct JobInja branding, visible current page and keyboard skip link. On desktop keep consistent content inset and max readable width for long evidence, but let tables use available space. Header/page title aligned inline-start, primary action inline-end, update/status metadata directly related to the page. Use one H1, group sections H2, avoid decorative headers and redundant subtitles. Keep routes and hash/history behavior intact. Narrow widths preserve real current location; wrap or use existing horizontally scrollable navigation with keyboard access rather than redesign to a hidden/unreachable menu. Do not claim ApplyLink private sidebar behavior: not accessible. Reference 001,009,015 illustrates typography/direction only.

## 4. Visual language and tokens
| Role | JobInja baseline from historical standard (verify recovered code) |
|---|---|
| Canvas/surface | #F5F5FA / #FFFFFF |
| Ink/muted | #24213F / #6F6D82 |
| Accent/strong | #5146B7 / #40369F |
| Semantic success/warning/error | #167451 / #926B19 / #A63C4A |
| Typeface | Vazirmatn, SF Pro Text, Segoe UI, Tahoma, Arial |
| Card/control radius | 20px shared card / 12px controls |
| Scale | Existing 4px spacing increments; 4,8,12,16,20,24; larger multiples when necessary |

The reference uses #FBFAF9 canvas, #14201C ink, #0D8F80 landing action and #0A6F63 auth action; these are measured observations only, not a replacement palette. Ref marketing H1 80/112 and H2 56/64.4 are inappropriate for HR dense tables. Proposed scale page heading 28–32, section 20–24, card 16–18, body 14–16, metadata 12–13 px; Persian body line height ~1.5–1.7, long content wraps. Use semantically grouped numeric scores and tabular digits where font supports; preserve raw IDs, English names, links, score precision and filenames with bidi isolation. No external proprietary font files. See [tokens](reference-research/design-tokens.md) for methods and confidence.

Page gutters 24–32 desktop, 16–24 tablet, 12–16 mobile; cards 16–24 padding, 12–16 gaps; table rows 48–56 height, 8–12px cell padding; forms 44–48 controls with label above; use existing baseline if differs and review. Prefer flat surfaces, thin dividers, subtle elevation only for true overlays. Avoid cloning ApplyLink hero gradient, pill-everywhere treatment, exact graphic composition, or marketing copy. Roles must meet contrast and semantic text/icon pair; no color-only information.

## 5. Component and interaction specification
| Component | Proposed anatomy & rules | Evidence |
|---|---|---|
| Metrics | label, real value, units/denominator if applicable, last update; trend only when data exists; aligned grid | REF-003 |
| Workflow | actual checkpoint label, icon + human-readable status, time/reason, optional verified counts; partial vs failure; no inferred percentage | REF-004,006–007 |
| Evidence card | criterion and rubric version, score/scale if authorized, source evidence, missing information and confidence/limitations; separate review action | REF-005,007,008 |
| Buttons | primary accent, secondary neutral/outline, destructive isolated; accessible name and target; busy/disabled reason | REF-011–014 |
| Forms/search | explicit labels, hint/error associations, field height 44–48, retain values after failure; one submit; no fake search | REF-011–014 |
| Tabs/filters | actual semantic tabs when applicable, current state announced; chips removable by keyboard; retain context/back; no stale results | REF-005–007, live search not seen |
| Table | semantic headers, captions and sort announcements, visible count, essential candidate and process fields, predictable row/action separation, responsive overflow only within container | PROPOSED; actual reference table PENDING |
| Dialog/detail | existing native dialog, focus restore/Escape, logical sections, 680–860px desktop if suitable and mobile full width; permissions/errors | PROPOSED; private dialog PENDING |
| Status & alerts | explicit loading/empty/error/success/unavailable and human stage; status/alert announced appropriately; actionable retry; avoid stack traces | REF-006,007,013 |
| File links | original filename/type/availability, authorized download, clear distinction between original and extracted data; Excel links functional and protected | REF-008,015 inspiration only |
| Long evidence/copy | grouped excerpts with provenance, constrained line length, mixed directions, optional expand | REF-008,015–016 |

Every control has default/hover/focus-visible/pressed/selected (where applicable)/disabled/loading/error/success; use short transitions only to clarify feedback, honor reduced motion and immediate input response. Avoid external request for decorative assets or hidden tracking. No copy of proprietary interface. [Complete component catalog](reference-research/component-catalog.md).

## 6. Page-by-page JobInja priorities
1. Dashboard: actual pipeline counts, meaningful workload statistics, recent activity and current scan status; visible refresh/last verified.
2. Applicant management: searchable, sortable authorized records; display name, posting, score if available, technical process and human review status, date and detail. Preserve query/filter state.
3. Search/filters: clear labels, chips/reset, counts and no-results vs error distinction; never imply data from stale query.
4. Candidate profile: clear name and context, actual permissions, grouped facts, evaluation and resume; retain existing detail interaction.
5. Resume: original file availability and download, extraction state, safe links; no fake preview; original data private.
6. AI evaluation: approved rubric/version, model/run status, real criterion scores and evidence, missing information, explicit blocked/failed states.
7. Evidence: separate strengths, concerns, missing evidence, direct provenance and uncertainty; avoid implying that missing evidence is adverse fact.
8. HR review: human-owned explicit stage, authorized action, safe confirmation and audit; distinguish from automated processing.
9. Postings: actual source/title/status and associated applicants; unknown status explicit; use existing edit permission.
10. Scan history: real run ID/timestamp/duration/count/checkpoint and safe failure details, authorized retry/resume.
11. Workflow/activity: actual steps with state/time/reason, partial processing and last refresh; no animated pseudo-progress.
12. Reports: actual report data/date, accessible table or chart, working authorized Excel/CV links, generation status.
13. System health: configured vs verified vs degraded/failed, safe reason, last verified and health refresh; show share/integration truthfully.
14. Settings and approvals: permission-aware forms, rubric decision and version, privacy guard, no secrets or unsafe settings.

For each module [mapping](reference-research/jobinja-page-mapping.md) defines goal, composition, states, responsive behavior, RTL and existing historical API routes. Exact recovered contracts must be reverified; no backend changes are implied.

## 7. Responsive and accessibility acceptance
Proposed desktop persistent RTL navigation and compact tables; tablet two-column metrics and wrapping filters; mobile one column with essential applicant fields preserved, touch-friendly controls, scrollable detail and navigation, no viewport overflow. Maintain existing breakpoints (1050,900,760,620,420,370 documented) until recovered CSS verified. Test five exact widths 1440×1000, 1280×800, 768×1024, 390×844, 360×800; reference matrix PENDING. Do not claim authentic mobile reference visual evidence. Test actual Flask UI rather than treating fixture browser runs as live acceptance.

WCAG 2.2 AA target: 4.5:1 normal and 3:1 large text; meaningful non-color state, keyboard access, visible focus, correct heading order/landmarks/table headers, skip link, labels/errors, aria-current, aria sort where applicable, focus restore, Escape, reduced motion, zoom reflow, touch target size and no keyboard traps. Preserve safe status announcements without noisy frequent polling. Use direction/semantic logical CSS and isolated LTR technical data. Verify Persian text shaping and long names, dates, filenames and identifiers.

## 8. Implementation gate and non-goals
No product implementation until automation/live acceptance completed to owner satisfaction, owner reviews both guides/available boards, and explicitly authorizes redesign. Required original history unavailable: owner-authorized documentation-only fallback from verified public main; implementation must use the actual approved automation successor, not this branch as application baseline. Review current exact recovered files, baseline original UI screenshots at five viewports, then progressively adopt distinct shell/tokens/components; dashboard → applicant list → profile/evaluation → HR workflow/postings → scans/reports/settings → responsive/a11y verification. Use focused tests and real Flask browser acceptance. [Roadmap](reference-research/future-redesign-implementation-plan.md).
- No stack replacement, repo reinitialization, direct production mutation, main merge, application-source push, release, or copy of protected source/brand.
- No changes to private intake, authorization, audit, rubric, original CV/Excel contracts, HR shared folder, Gemini integration, n8n or Railway volume safety.
- No private data in reference screenshots; no external AI sharing of original CVs; no false claims of live acceptance or UI visibility.
- Figma + Playwright are the active research workflow. See [rights](reference-research/rights-and-attribution.md).

## 9. Next research gate
Authorized account sign-in only, using normal login and synthetic/demo records, after explicit authorization. Enable actual browser viewport control for the exact matrix. Repair existing Figma components in place and verify all bindings/frames; do not recreate artifacts. Review final evidence and approve a distinct Persian-first JobInja design before implementation. [Per-token audit](reference-research/FINAL_TOKEN_AUDIT.md) and [capture procedure](reference-research/responsive-font-capture-procedure.md).

## Historical Figma-first evidence update — 2026-12-26

The latest mission replaces all former third-party reference-library requirements with Figma + Playwright. [Verified measurement and Figma-first addendum](reference-research/FIGMA_FIRST_MEASUREMENT_ADDENDUM.md) gives exact computed values and corrections, including body vs hero typography, CSS custom properties, geometry, access and responsive blockers. Reference palette is an evidence collection; distinct JobInja adoption and licensed font mapping require design approval. Figma OAuth is BLOCKED, no file URL yet. No application redesign.


## Historical Figma creation — prior status 2026-12-26

[JobInja — ApplyLink Reference & Design System](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t) is now created. All ten planned sections exist as named boards within three plan-limited pages: [references](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=4-14), [colors](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-2), [typography](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-150), [layout](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-222), [components](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-245), [states](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-291), [responsive](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=4-108), [mapping](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-2), [overview](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=4-2), [future](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=6-178). All 17 curated reference images placed, including redacted email demo and SOP. 69 variables, 23 text styles, 10 original editable component studies, 14 RTL mapping frames. See [current acceptance status and exact new measurements](reference-research/FIGMA_CONNECTED_CONTINUATION.md) and [frame manifest](reference-research/figma-reference-import-manifest.json). This extends rather than replaces JOBINJA_UI_UX_STANDARD.md. Current Figma draft has some clipped mapping-instance labels and final audit is blocked by Starter tool limit. No application source changes; correct repository mount and authenticated ApplyLink workspace still required.


## Latest acceptance update

See [final acceptance](reference-research/FINAL_RESEARCH_ACCEPTANCE.md) for all remaining blockers and links. Archived Figma creation is preserved; the current limit prevents live repairs and final acceptance. The public repository contains derived measurements and Figma links, not third-party screenshots.
