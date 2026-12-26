# Component catalog

Status/variants listed as observed only when verified. PROPOSED JobInja components use existing tokens, 4px spacing scale and accessible states; the reference is not an implementation template.

| Component | Evidence and anatomy | Adaptation and required state rules |
|---|---|---|
| Header/topbar | REF-001,009,015; ~72px, brand/language/sign-in; 40px secondary nav control | Distinct JobInja brand, current module and real integration summary; keyboard/nav current, compact mode; never imitate marketing header |
| Page/section heading | REF-001,003,015: hierarchy 80/56 marketing; constrained article | 28–32 page and 20–24 section, one main H1, action aligned inline-end |
| Primary/secondary buttons | REF-001,012–014; pill 56/48, alternate outlined, labels | Existing 12px radius controls ~44–48 high; hover/pressed/focus visibly distinct, disabled reason, busy label and duplicate prevention; destructive separate |
| Inputs/forms | REF-011–014; label, white control 48h, 12px radius, inline pad16, link/secondary group | Label and hint/error linkage; 44–48h, 12px radius, visible focus; preserve values after failure; use existing semantic validation |
| Status badge | REF-003,005,007; tinted label/check/date/overdue text | Text/icon+role; never equate configured with connected or score with hiring decision; loading not success |
| Stats cards | REF-003; count, label, tint, trend/update | 2–4 metric grid per width, tabular values, timestamp and valid denominator; skeleton/empty/error; no fake trends |
| Workflow/timeline | REF-004,007; icon nodes, connecting line, task list | Real checkpoint sequence, state/time/reason; failed stage details, retry via server contract, no synthetic success |
| Structured result/evidence | REF-005,007,008; compact result cards and revised-content panel, action row | Criterion score, supporting evidence/source, missing information, rubric version, evaluation status; no automatic HR publication |
| Selector/tabs | REF-004–008; example buttons, divider, expanded content; ~69/125px selector height | Actual tab semantics + keyboard if tabs; selected announced; retain focus/data on switching; avoid chat clone |
| Loading | REF-006 vs 007; animated dots then checks | Stable layout, spinner/skeleton or progress read from real backend; polite status, timeout/retry; reduced motion |
| Policy/long text | REF-015,016; constrained line length/date/header | 65–85 characters per line where practical, RTL/LTR blocks, scrollable source evidence |
| Shell/sidebar/breadcrumb | PENDING (not observed signed-in) | Existing right navigation; label/current item, collapsed/overflow behavior, breadcrumb only for actual hierarchy; mobile nav reachable |
| Search/filter/dropdown | PENDING (marketing discovery result is not live search) | One clear query, 44px labeled field, chips with accessible remove, apply/reset, preserving URL/state, keyboard list, no stale results |
| Tables/pagination | PENDING | Semantic headers with sort announced, 48–56px rows, 8–12px cell padding, tabular numeric alignment, cursor/page controls, empty/loading/error, mobile essential columns |
| Row/icon actions | PENDING | Named target, no accidental row activation, overflow menu accessible, real permissions, 44px hit area |
| Profile/avatar | PENDING | Name + source + concise metadata; initials only if approved, no external avatar upload; long name wraps |
| Dialog/drawer | PENDING | Retain native dialog, focus trap/restore, Escape, safe cancel, max width 680–860 on desktop, full width mobile with safe scroll |
| Alerts/toasts/tooltip | Public form has status regions, actual success/error not exercised | Semantic alert/status, actionable recovery; tooltip supplemental only, keyboard accessible; don't leak internal paths |
| Charts/file links | REF-003 tiny marketing sparklines; actual HR reports unobserved | Charts only with actual data, text/table equivalent; named CV/Excel links, authorized retrieval, filename/type/availability, not clickable when unavailable |

For untested states (hover, keyboard focus, active, disabled, validation, error, reduced motion and responsive) no reference behavior is asserted. For every JobInja component use default, hover, focus-visible, pressed, selected where relevant, disabled, loading, empty, error and success variants; keep focus and layout stable. Verify keyboard, contrast, long Persian strings and small widths.


## Figma-first evidence update — 2026-12-26

Fresh measured auth input 373.98×48px, radius 12.0006px, inline pad 16.0002px. Login section 439.98×553.91px and registration 439.98×543.41px, radius 23.9994px. AI demo selection 466.67×124.95px expanded and 466.67×68.97px collapsed. Full geometry in [measurement addendum](FIGMA_FIRST_MEASUREMENT_ADDENDUM.md). Private UI components and real state variants remain blocked.


## Figma-connected update — 2026-12-26

[Figma component library](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-245): 10 editable, original JobInja study components and annotated inventory of unobserved private patterns. [State board](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=5-291) labels demonstrated disabled/loading states separately from proposed future states. Full variants, rigorous bindings audit and exact private components remain pending.
