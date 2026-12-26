# JobInja UI/UX Standard — Adopted NOCTA Guide Principles

## Scope and governance

The supplied NOCTA UI/UX guide is adopted as a set of transferable engineering standards, not as a request to change JobInja's brand or product domain. Music-player, artist, album, playlist, queue, audio, React, Django, PostgreSQL, and Nginx-specific requirements do not apply.

JobInja remains a Persian-first, RTL HR workspace. Existing visual identity, semantic color roles, typography, and lightweight HTML/CSS/vanilla-JavaScript architecture remain authoritative. The current design tokens are centralized in `jobinja/static/dashboard.css` under `:root`; no second component system or UI framework is introduced.

## Existing design system

| Role | Current implementation |
|---|---|
| Typeface stack | Vazirmatn, SF Pro Text, Segoe UI, Tahoma, Arial |
| Canvas | `#f5f5fa` |
| Surface | `#ffffff` |
| Primary ink | `#24213f` |
| Muted text | `#6f6d82` |
| Accent | `#5146b7` |
| Strong accent | `#40369f` |
| Success | `#167451` |
| Warning | `#926b19` |
| Error | `#a63c4a` |
| Radius | `--radius: 20px` for the shared card role; controls use the existing 12px radius |
| Spacing | `--space-1` through `--space-6` are defined in 4px increments; most existing components still use established component-level values, so reuse current patterns rather than adding a parallel scale |
| Responsive breakpoints | 1050px, 900px, 760px, 620px, 420px, 370px |

The muted text token was darkened from `#77758b` to `#6f6d82` to clear the WCAG AA 4.5:1 normal-text contrast threshold against white (measured 5.02:1) and the canvas (4.62:1). Additional low-contrast metadata colors were replaced with the shared token or darker role-specific text. The demo-banner text uses `#7a6332` on `#fff9e9` (5.46:1); privacy metadata uses `#6d6b80` on `#f8fbf8` (4.96:1). This is a targeted contrast correction, not a full automated WCAG audit.

## Implemented UX and accessibility refinements

- Added a keyboard-first skip link to the main workspace.
- Added a screen-reader-only table caption describing the applicant listing.
- Kept the initial overview navigation item marked with `aria-current="page"`.
- Navigation changes now update the URL hash and browser history; Back/Forward restores the previous module.
- Recruitment postings and HR recruitment pipeline are separate navigation modules; imported posting status is never inferred when the source omits it.
- HR-owned review stages are visually distinct from technical CV-processing checkpoints and can be changed from the applicant detail dialog.
- Existing page-heading focus behavior is retained after navigation.
- Error notices switch to `role="alert"`; non-error notices remain `role="status"`.
- System Status updates announce completion through a polite live region.
- Configuration-only service states are no longer styled as successful/healthy. `requires_verification` and `degraded` states receive a warning treatment.
- Existing visible `:focus-visible` styles, responsive table adaptation, reduced-motion handling, and minimum touch-control heights are preserved.

## Interaction and responsive rules

- Navigation must correspond to an implemented page; no music-player or NOCTA-only feature is introduced.
- Buttons remain semantic buttons with visible text labels or accessible names.
- Applicant detail uses the native modal dialog and its keyboard behavior.
- Loading, error, empty, and unavailable states must remain explicit.
- Mobile navigation remains horizontally scrollable and keyboard reachable.
- Applicant table columns are simplified on mobile without losing candidate, score, processing status, HR stage, date, and detail information.
- No fixed player, autoplay, sound effects, or continuous decorative motion is introduced.

## Verification and limitations

The current product-shell Playwright fixture exercises the actual HTML/CSS/JavaScript with stubbed API responses at 1440×900, 1280×800, 768×1024, and 375×812. It also checks the keyboard skip link and browser history navigation. This is frontend fixture verification only.

The earlier Flask dependency blocker is historical. The 25 December 2026 run verified live local HTTP, original CV and report downloads; Chromium visual acceptance and screenshots remain blocked in that environment. See [current acceptance](../LOCAL_ACCEPTANCE.md). The existing token system was preserved; the HR share status and publication feedback use the existing system-card and notice patterns.

## Design review checklist

- [x] Existing JobInja visual identity and Persian RTL preserved.
- [x] Existing tokens reused; no parallel UI framework or component system.
- [x] Keyboard skip link and visible focus retained.
- [x] Navigation current state and browser history supported.
- [x] Reduced-motion media query preserved.
- [x] Key low-contrast metadata colors corrected.
- [x] Desktop/tablet/mobile frontend fixture coverage executed.
- [ ] Full WCAG 2.2 AA audit with assistive technology.
- [ ] Actual Flask-backed visual QA and screenshots after dependency recovery.
