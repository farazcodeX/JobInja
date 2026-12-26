# Responsive behavior

## Actual evidence and limits
Only 1363×936 CSS px DPR 1 was available, verified by runtime measurement. No documented browser resize/emulation API exposed in this session. Full-page capture is not a mobile or tablet capture. Exact sizes 1440×1000, 1280×800, 768×1024, 390×844, 360×800 remain PENDING. The two registration directions and landing direction are verified, not breakpoint transformations. No fabricated resized/cropped screenshots.

## Proposed JobInja rules
Keep existing breakpoint series documented in JobInja standard (1050, 900, 760, 620, 420, 370px) until actual recovered CSS reviewed. Desktop: persistent RTL module nav, page title/actions, multi-column cards, semantic tables and split detail if supported. Tablet: compact navigation without obscuring active location; 2-column metrics; wrap filters with accessible reset; preserve context. Mobile: single-column, 12–16px gutters, horizontal existing nav or accessible disclosure, keep essential candidate name/score/process/HR stage/date and detail action, wrap long strings, local table scroll only if meaningful, never page overflow. Native modal fills width with scrollable content and close/cancel provided. Sticky actions must not cover data/keyboard or intercept scroll. Controls 44px target preferred; WCAG 2.2 AA minimum and exceptions to verify. Use logical CSS properties and safe areas.

## Later acceptance matrix
At all five exact target widths for each major page: screenshot first viewport and relevant detail states, ensure no document overflow/overlap, keyboard and touch interactions, long Persian names, mixed dates/IDs, dialogs, loading and error, zoom 200%, reduced motion, browser back/forward. Real Flask with safe synthetic dataset, not only fixture; screenshots tagged with actual viewport, source, state and UTC timestamp.


## Figma-first evidence update — 2026-12-26

Direct local Playwright launch attempted; /usr/bin/chromium wrapper points to missing /usr/lib/chromium/chromium. Cloud browser Playwright recorded 1363×936 only, no viewport resize API. Auth scrollWidth 1411 vs innerWidth 1363: possible desktop horizontal overflow, not a responsive acceptance result. Five target widths BLOCKED. See [measurements](FIGMA_FIRST_MEASUREMENT_ADDENDUM.md).


## Figma-connected update — 2026-12-26

[Responsive evidence board](https://www.figma.com/design/HKFwHPa5rzXzNNzJixq78t?node-id=4-108) documents 1363×936 only, DPR 1. Local Playwright Chromium install attempted; official download denied HTTP 403. All target widths remain BLOCKED. No cropped/rescaled screenshots used as responsive evidence.
