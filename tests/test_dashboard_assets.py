from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_dashboard_template_keeps_all_application_and_auth_hooks():
    html = (ROOT / "jobinja/templates/dashboard.html").read_text(encoding="utf-8")
    required_ids = {
        "gate", "login", "token", "workspace", "logout", "scan", "export",
        "refresh-run", "run-state", "run-meta", "total", "new", "analyzed",
        "pending", "average", "filters", "filter-name", "filter-job",
        "filter-status", "filter-review-stage", "filter-sort", "applicant-rows",
        "job-list", "pipeline-summary", "pipeline-list", "details", "detail-body",
    }
    for element_id in required_ids:
        assert f'id="{element_id}"' in html
    assert 'lang="fa" dir="rtl"' in html


def test_dashboard_mobile_layout_keeps_job_and_date_in_application_cards():
    css = (ROOT / "jobinja/static/dashboard.css").read_text(encoding="utf-8")
    js = (ROOT / "jobinja/static/dashboard.js").read_text(encoding="utf-8")
    assert "@media (max-width: 620px)" in css
    assert "tbody tr { display: grid" in css
    assert 'td:nth-child(5)::before { content: "مرحله استخدام"; }' in css
    assert 'td:nth-child(6)::before { content: "تاریخ درخواست"; }' in css
    assert 'td:nth-child(7)::before { content: "جزئیات"; }' in css
    assert 'dataset.label = "تاریخ درخواست"' in js
    assert 'dataset.label = "عنوان شغل"' in js
    assert ".compact-job { display: block" in css
    assert "th:nth-child(5), td:nth-child(5) { display: none" not in css


def test_browser_gemini_opt_in_and_hr_approval_are_documented():
    env = (ROOT / ".env.example").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    approval = (ROOT / "docs/HR_EVALUATION_APPROVAL.md").read_text(encoding="utf-8")
    assert "JOBINJA_BROWSER_AI_AUTHORIZED=0" in env
    assert "JOBINJA_BROWSER_AI_AUTHORIZED=0" in readme
    assert "navigation.rubrics" in approval
    assert "weights" in approval
    assert "not full anonymization" in approval


def test_dashboard_exposes_bounded_pagination_controls():
    html = (ROOT / "jobinja/templates/dashboard.html").read_text(encoding="utf-8")
    js = (ROOT / "jobinja/static/dashboard.js").read_text(encoding="utf-8")
    assert 'id="previous-page"' in html and 'id="next-page"' in html
    assert 'id="page-label"' in html
    assert 'query.set("limit", String(pageState.limit))' in js
    assert 'query.set("offset", String(pageState.offset))' in js



def test_dashboard_has_keyboard_skip_navigation_and_table_caption():
    html = (ROOT / "jobinja/templates/dashboard.html").read_text(encoding="utf-8")
    css = (ROOT / "jobinja/static/dashboard.css").read_text(encoding="utf-8")
    assert 'class="skip-link" href="#main-content"' in html
    assert 'id="main-content"' in html
    assert '<caption class="sr-only">' in html
    assert ".skip-link:focus" in css
    assert ":focus-visible" in css
    assert "@media (prefers-reduced-motion: reduce)" in css


def test_dashboard_navigation_tracks_history_and_accessible_current_page():
    html = (ROOT / "jobinja/templates/dashboard.html").read_text(encoding="utf-8")
    js = (ROOT / "jobinja/static/dashboard.js").read_text(encoding="utf-8")
    assert 'data-page="overview" aria-current="page"' in html
    assert 'setAttribute("aria-current", "page")' in js
    assert 'history.pushState' in js
    assert 'window.addEventListener("popstate"' in js
    assert 'activatePage(requestedPage, { history: false })' in js


def test_system_health_does_not_style_configuration_as_verified_success():
    css = (ROOT / "jobinja/static/dashboard.css").read_text(encoding="utf-8")
    js = (ROOT / "jobinja/static/dashboard.js").read_text(encoding="utf-8")
    assert '.system-state[data-state="available"]' in css
    assert '.system-state[data-state="configured"]' not in css
    assert 'NOT_VERIFIED: "تأیید نشده"' in js
    assert 'browser_installed_unverified: "فایل اجرایی مرورگر پیدا شد؛ اجرای واقعی هنوز آزموده نشده است."' in js
    assert '.system-state[data-state="NOT_VERIFIED"] { color: #315d9a' in css



def _relative_luminance(color):
    channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
              for value in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(foreground, background):
    lighter, darker = sorted(
        (_relative_luminance(foreground), _relative_luminance(background)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)


def test_primary_muted_and_state_text_tokens_meet_normal_text_contrast():
    css = (ROOT / "jobinja/static/dashboard.css").read_text(encoding="utf-8")
    assert "--muted: #6f6d82;" in css
    assert _contrast_ratio("#6f6d82", "#ffffff") >= 4.5
    assert _contrast_ratio("#6f6d82", "#f5f5fa") >= 4.5
    assert _contrast_ratio("#7a6332", "#fff9e9") >= 4.5
    assert _contrast_ratio("#6d6b80", "#f8fbf8") >= 4.5
