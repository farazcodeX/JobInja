"""Visible browser support for a verified, operator-supplied employer UI contract."""

from collections.abc import Iterator
import os
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import (
    BrowserContext, Error as PlaywrightError, Locator, Page as BrowserPage,
    TimeoutError as PlaywrightTimeout, sync_playwright,
)
from pydantic import BaseModel, ConfigDict, Field, model_validator

from jobinja.browser_download import (
    BrowserResumeDownload, MEDIA_TYPES as MEDIA_TYPES, download_origin, is_recaptcha_challenge_frame,
)
from jobinja.employer_collection import (
    EmployerApplicant, EmployerAuthenticationRequired, EmployerPosting, EmployerResume,
    Page, ResumeTransfer,
)
from jobinja.evaluation import JobRubric, NonEmpty
from jobinja.intake_errors import BrowserAccessError, BrowserLaunchError, ResumeDownloadError
from jobinja.private_directory import private_directory


PANEL = "https://panel.jobinja.ir/"
TIMEOUT_MS = 15_000


class _EmployerHTTPError(BrowserAccessError):
    """The browser reached the employer origin and received an HTTP error."""


class _ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Control(_ContractModel):
    role: str | None = Field(default=None, min_length=1)
    name: str | None = None
    label: str | None = Field(default=None, min_length=1)
    test_id: str | None = Field(default=None, min_length=1)
    css: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def check_strategy(self):
        if sum(value is not None for value in (self.role, self.label, self.test_id, self.css)) != 1:
            raise ValueError("Provide one selector strategy.")
        if self.name is not None and self.role is None:
            raise ValueError("Accessible name requires a role.")
        return self

    def find(self, root: BrowserPage | Locator) -> Locator:
        if self.css is not None:
            return root.locator(f"css={self.css}")
        if self.test_id is not None:
            return root.get_by_test_id(self.test_id)
        if self.label is not None:
            return root.get_by_label(self.label, exact=True)
        if self.name is None:
            return root.get_by_role(self.role)
        return root.get_by_role(self.role, name=self.name, exact=True)


class Listing(_ContractModel):
    ready: Control
    links: Control
    id_attribute: NonEmpty | None = None
    id_from_link_path: bool = False
    title: Control | None = None
    next: Control | None = None
    empty: Control | None = None

    @model_validator(mode="after")
    def check_identifier(self):
        if (self.id_attribute is not None) == self.id_from_link_path:
            raise ValueError("Configure a listing identifier attribute or a link path identifier.")
        return self


class ApplicantPreview(_ContractModel):
    open: Control
    dialog: Control
    ready: Control
    row_target_attribute: NonEmpty
    dialog_target_attribute: NonEmpty


class Navigation(_ContractModel):
    description: Control | None = None
    postings_link: Control
    postings: Listing
    applicants: Listing
    applicant_preview: ApplicantPreview | None = None
    download: Control
    filename_attribute: NonEmpty | None = None
    download_origins: tuple[NonEmpty, ...] = ()
    viewer_document_id: NonEmpty | None = None
    download_verification_paths: tuple[NonEmpty, ...] = ()

    @model_validator(mode="after")
    def check_download_scope(self):
        if self.applicant_preview and self.applicants.id_from_link_path:
            raise ValueError("An applicant preview requires a stable identifier on each listing row.")
        for origin in self.download_origins:
            download_origin(origin)
            parsed = urlsplit(origin)
            if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
                raise ValueError("Each download origin must contain only scheme, host and optional port.")
        for path in self.download_verification_paths:
            parsed = urlsplit(path)
            if (not path.startswith("/") or path.startswith("//") or parsed.netloc
                    or parsed.query or parsed.fragment):
                raise ValueError("Use exact same-origin verification paths.")
        return self
    rubrics: dict[str, JobRubric] = Field(default_factory=dict)
    posting_descriptions: dict[NonEmpty, NonEmpty] = Field(default_factory=dict)

    @property
    def approved_rubrics(self) -> dict[str, JobRubric | None]:
        return dict.fromkeys(self.posting_descriptions) | self.rubrics

    def job_description(self, posting_id: str) -> str:
        rubric = self.rubrics.get(posting_id)
        return rubric.description if rubric else self.posting_descriptions[posting_id]

    @model_validator(mode="after")
    def check_rubrics(self):
        for posting_id, rubric in self.rubrics.items():
            if (rubric.job_id != posting_id
                    or self.posting_descriptions.get(posting_id, rubric.description) != rubric.description):
                raise ValueError("The rubric must match its configured posting and job description.")
        return self


class BrowserContract(_ContractModel):
    username_css: str = 'input:is([type=email],[name=username],[name=email],[autocomplete=username]):visible'
    password_css: str = 'input[type=password]:visible'
    submit_css: str = 'form:has(input[type=password]) :is(button[type=submit],input[type=submit],button:not([type])):visible'
    employer_id: NonEmpty | None = None
    protected_url: str = Field(min_length=1)
    authenticated: Control
    login_required: Control | None = None
    challenge: Control | None = None
    navigation: Navigation | None = None
    approved_applicants: dict[str, set[str]] | None = None

    @model_validator(mode="after")
    def check_scope(self):
        scope = self.approved_applicants
        if scope is not None and (
            self.navigation is None or not scope or set(scope) != set(self.navigation.approved_rubrics)
            or any(not ids or any(not identity.strip() for identity in ids) for ids in scope.values())
        ):
            raise ValueError("Acceptance scope requires applicant IDs for every configured posting.")
        return self


def _origin(url: str) -> tuple[str, str | None, int | None]:
    parsed = urlsplit(url)
    return parsed.scheme, parsed.hostname, parsed.port


def _browser_error(error: PlaywrightError) -> BrowserAccessError:
    message = str(error)
    if "ERR_CERT_" in message:
        return BrowserAccessError("Chromium rejected the TLS certificate. Check the browser trust chain on the service host.")
    if any(code in message for code in (
        "ERR_TUNNEL_CONNECTION_FAILED", "ERR_PROXY_CONNECTION_FAILED",
        "ERR_NAME_NOT_RESOLVED", "ERR_CONNECTION", "ERR_TIMED_OUT", "ERR_EMPTY_RESPONSE",
    )):
        return BrowserAccessError("Network, DNS, TLS or proxy failure. Check the approved connection.")
    if isinstance(error, PlaywrightTimeout):
        return BrowserAccessError("A required browser action timed out.")
    return BrowserAccessError("Chromium could not complete the browser action.")


def open_page(page: BrowserPage, url: str) -> None:
    try:
        response = page.goto(url, wait_until="domcontentloaded")
    except PlaywrightError as error:
        raise _browser_error(error) from None
    if response and response.status >= 400:
        if response.status == 401:
            raise EmployerAuthenticationRequired("An authorized operator must sign in.")
        if response.status == 403:
            raise _EmployerHTTPError("Access denied. Confirm the network or employer permissions.")
        raise _EmployerHTTPError("The employer page returned an HTTP error.")


def _visible_control(control: Control | None, page: BrowserPage | Locator) -> bool:
    if control is None:
        return False
    locator = control.find(page)
    return locator.count() == 1 and locator.is_visible()


class EmployerBrowser:
    """Role-based navigation mapped to observed controls, with no default selectors."""

    reuse_verified_originals = True

    def __init__(
        self, context: BrowserContext, page: BrowserPage, contract: BrowserContract,
        *, panel: str = PANEL, limit: int | None = None, max_download_bytes: int = 20 * 1024 * 1024,
        download_timeout_ms: int = TIMEOUT_MS,
    ) -> None:
        self.context = context
        self.page = page
        self.contract = contract
        self.panel = panel
        self.protected_url = self._approved_url(panel, contract.protected_url)
        if urlsplit(self.protected_url).path in ("", "/"):
            raise BrowserAccessError("Configure a verified protected page beyond the panel homepage.")
        self.navigation = contract.navigation
        self.remaining = limit
        spec = self.navigation
        self._downloader = BrowserResumeDownload(
            context, panel, spec.download_origins if spec else (),
            max_bytes=max_download_bytes, timeout_ms=download_timeout_ms,
            viewer_document_id=spec.viewer_document_id if spec else None,
            verification_paths=spec.download_verification_paths if spec else (),
            verification_ids=frozenset(control.test_id for control in
                                       (contract.login_required, contract.challenge)
                                       if control and control.test_id),
        )
        self.missing_resume_actions = 0
        self.observed_postings = set()
        self.observed_applicants = set()
        self.downloads_completed = 0
        self._posting_links: dict[str, str] = {}
        self._applicant_references: dict[str, tuple[str, str]] = {}
        self._preview_rows: dict[str, tuple[str, str]] = {}
        self._preview_targets: dict[str, tuple[str, str]] = {}
        self._preview_row_targets: dict[str, str] = {}
        self._download_formats: dict[str, str] = {}

    def _approved_url(self, base: str, href: str) -> str:
        try:
            url = urljoin(base, href)
            parsed = urlsplit(url)
            if parsed.username is not None or parsed.password is not None or _origin(url) != _origin(self.panel):
                raise ValueError
        except ValueError:
            raise BrowserAccessError("The UI link is outside the configured employer origin.") from None
        return url

    def _verification_visible(self) -> bool:
        return (
            _visible_control(self.contract.challenge, self.page)
            or _visible_control(self.contract.login_required, self.page)
            or self.page.locator(self.contract.password_css).first.is_visible()
            or any(is_recaptcha_challenge_frame(src) for src in self.page.locator(
                "iframe[src]:visible"
            ).evaluate_all("frames => frames.map(frame => frame.src)"))
        )

    def _require_session(self, *, wait: bool = True) -> None:
        self._approved_url(self.panel, self.page.url)
        if self._verification_visible():
            raise EmployerAuthenticationRequired("Sign in again or complete the challenge manually.")
        marker = self.contract.authenticated.find(self.page)
        if wait:
            try:
                marker.wait_for(state="visible")
            except PlaywrightTimeout:
                if self._verification_visible():
                    raise EmployerAuthenticationRequired("Sign in again or complete the challenge manually.") from None
                raise BrowserAccessError("Authenticated UI state could not be verified.") from None
        elif marker.count() != 1 or not marker.is_visible():
            raise BrowserAccessError("Authenticated UI state could not be verified.")

    def _open_employer_page(self, url: str) -> None:
        try:
            open_page(self.page, url)
        except _EmployerHTTPError:
            self._approved_url(self.panel, self.page.url)
            if self._verification_visible():
                raise EmployerAuthenticationRequired("Complete employer verification manually.") from None
            raise

    def _goto(self, destination: str) -> None:
        approved = self._approved_url(self.panel, destination)
        self._open_employer_page(approved)
        # Match the observed route so a redirect cannot stand in for the protected page.
        self._require_session()
        if urlsplit(self.page.url).path != urlsplit(approved).path:
            raise BrowserAccessError("The browser did not reach the verified employer page.")

    def sign_in(self, credentials, *, interactive=False, progress=lambda message: None):
        """Reuse a verified session or submit one same-origin password form."""
        page = self.page
        progress("Browser started. Checking protected session.")
        self._open_employer_page(self.protected_url)
        marker = self.contract.authenticated.find(page)
        password = page.locator(self.contract.password_css)
        try:
            marker.or_(password).first.wait_for(state="visible", timeout=6000)
        except PlaywrightTimeout:
            progress("Interactive verification pending or login controls unavailable.")
            if not interactive:
                if self._verification_visible():
                    raise EmployerAuthenticationRequired("Complete employer verification manually.") from None
                raise BrowserAccessError("Could not verify the protected page or login controls.") from None
            input("Complete verification or open the sign-in form, then press Enter: ")
        if _visible_control(self.contract.challenge, page):
            if not interactive:
                raise EmployerAuthenticationRequired("Complete employer verification in a visible browser.")
            input("Complete employer verification, then press Enter: ")
        if not marker.is_visible():
            self._approved_url(self.panel, page.url)
            username = page.locator(self.contract.username_css)
            submit = page.locator(self.contract.submit_css)
            if not password.is_visible() or password.get_attribute("type") != "password":
                raise EmployerAuthenticationRequired("Password form unavailable.")
            target = submit.evaluate("""button => button.form && {
                action: button.hasAttribute('formaction') ? button.formAction : button.form.action,
                method: button.getAttribute('formmethod') || button.form.method
            }""")
            if not target or target["method"].lower() != "post":
                raise BrowserAccessError("Expected a POST login form.")
            self._approved_url(page.url, target["action"])
            user, secret = credentials()
            if not user or not secret:
                raise EmployerAuthenticationRequired("Sign in again using the authorized visible browser.")
            username.fill(user)
            self._approved_url(self.panel, page.url)
            password.fill(secret)
            submit.click()
            progress("Login submitted. Waiting for authentication.")
            try:
                marker.wait_for(state="visible", timeout=10000)
            except PlaywrightTimeout:
                progress("Session expired, rejected or awaiting verification.")
                if not interactive:
                    raise EmployerAuthenticationRequired("Authentication incomplete.") from None
                input("Check sign-in and complete any verification, then press Enter: ")
        progress("Checking protected employer dashboard.")
        self.verify_session()
        progress("Authenticated session verified. Employer dashboard loaded.")

    def verify_session(self) -> None:
        self._goto(self.protected_url)

    def has_postings_link(self) -> bool:
        return self.navigation is not None and _visible_control(self.navigation.postings_link, self.page)

    def _link(self, locator: Locator) -> str:
        href = locator.get_attribute("href")
        if not href:
            raise BrowserAccessError("The observed control did not expose a navigable link.")
        return self._approved_url(self.page.url, href)

    def _listing(self, listing: Listing, *, row_preview: bool = False
                 ) -> tuple[list[tuple[str, str, str | None]], str | None]:
        container = listing.ready.find(self.page)
        container.wait_for(state="visible")
        rows = []
        for locator in listing.links.find(container).all():
            if not locator.is_visible():
                continue
            href = None if row_preview else self._link(locator)
            if listing.id_from_link_path:
                identity = urlsplit(href).path.rstrip("/").rsplit("/", 1)[-1]
            else:
                identity = locator.get_attribute(listing.id_attribute)
            title = (listing.title.find(locator) if listing.title else locator).inner_text().strip()
            if not identity or not title:
                raise BrowserAccessError("The rendered listing lacks a verified identifier or label.")
            rows.append((identity, title, href))
        if not rows and listing.empty is not None:
            listing.empty.find(container).wait_for(state="visible")
        next_url = None
        if listing.next is not None:
            control = listing.next.find(self.page).filter(visible=True)
            count = control.count()
            if count > 1:
                raise BrowserAccessError("Pagination control matched multiple visible elements.")
            if count == 1 and control.is_enabled():
                next_url = self._link(control)
        return rows, next_url

    def postings(self, cursor: str | None) -> Page[EmployerPosting]:
        spec = self.navigation
        if spec is None:
            raise BrowserAccessError("Collection requires a verified navigation contract and approved rubrics.")
        if self.remaining == 0:
            return Page(())
        if cursor is None:
            self.verify_session()
            cursor = self._link(spec.postings_link.find(self.page))
        self._goto(cursor)
        rows, next_url = self._listing(spec.postings)
        result = []
        for identity, title, href in rows:
            self.observed_postings.add(identity)
            if identity in spec.approved_rubrics:
                self._posting_links[identity] = href
                result.append(EmployerPosting(identity, title, spec.job_description(identity)))
        return Page(tuple(result), next_url)

    def _open_applicant_detail(self, reference: str) -> BrowserPage | Locator:
        if reference in self._preview_rows:
            return self._open_applicant_preview(reference)
        self._goto(reference)
        requested, observed = urlsplit(reference), urlsplit(self.page.url)
        if (requested.query, requested.fragment) != (observed.query, observed.fragment):
            raise ResumeDownloadError("The applicant detail navigation changed its application identifier.")
        return self.page

    def _open_applicant_preview(self, reference: str) -> Locator:
        listing_url, identity = self._preview_rows[reference]
        spec = self.navigation
        preview = spec.applicant_preview
        self._goto(listing_url)
        container = spec.applicants.ready.find(self.page)
        container.wait_for(state="visible")
        visible = spec.applicants.links.find(container).filter(visible=True).all()
        rows = [row for row in visible
                if row.get_attribute(spec.applicants.id_attribute) == identity]
        if len(rows) != 1:
            raise ResumeDownloadError("The approved application row is missing or ambiguous.")
        row, = rows
        target = row.get_attribute(preview.row_target_attribute)
        if not target:
            raise ResumeDownloadError("The application row lacks its verified preview target.")
        verified_target = self._approved_url(self.page.url, target)
        if self._preview_row_targets.setdefault(reference, verified_target) != verified_target:
            raise ResumeDownloadError("The application preview target changed before download.")
        for other in visible:
            if other.get_attribute(spec.applicants.id_attribute) == identity:
                continue
            other_target = other.get_attribute(preview.row_target_attribute)
            if other_target and self._approved_url(self.page.url, other_target) == verified_target:
                raise ResumeDownloadError("An application preview target is shared by distinct records.")
        key = self._applicant_references[reference]
        if self._preview_targets.setdefault(verified_target, key) != key:
            raise ResumeDownloadError("An application preview target is shared by distinct records.")
        action = preview.open.find(row).filter(visible=True)
        if action.count() != 1:
            raise ResumeDownloadError("The application row has no unique preview control.")
        try:
            action.click()
            dialog = preview.dialog.find(self.page).filter(visible=True)
            preview.ready.find(dialog).wait_for(state="visible")
        except PlaywrightTimeout:
            self._require_session(wait=False)
            raise ResumeDownloadError("The application preview did not open.") from None
        self._require_session(wait=False)
        if dialog.count() != 1 or dialog.get_attribute(preview.dialog_target_attribute) != target:
            raise ResumeDownloadError("The opened preview does not match the approved application row.")
        return dialog

    def applicants(self, posting_id: str, cursor: str | None) -> Page[EmployerApplicant]:
        if self.remaining == 0:
            return Page(())
        spec = self.navigation
        self._goto(cursor or self._posting_links[posting_id])
        if cursor is None and spec.description:
            actual = spec.description.find(self.page).inner_text()
            if actual.split() != spec.job_description(posting_id).split():
                raise BrowserAccessError("Posting description changed. Review the rubric.")
        listing_url = self.page.url
        rows, next_url = self._listing(spec.applicants, row_preview=spec.applicant_preview is not None)
        result = []
        # Read only the number of details the operator explicitly authorized.
        for identity, name, href in rows:
            if self.remaining == 0:
                break
            scope = self.contract.approved_applicants
            if scope is not None and identity not in scope[posting_id]:
                continue
            key = (posting_id, identity)
            if href is None:
                href = f"preview:{len(self._preview_rows)}"
                self._preview_rows[href] = (listing_url, identity)
            if self._applicant_references.setdefault(href, key) != key:
                raise BrowserAccessError("An applicant detail link is shared by distinct application IDs.")
            detail = self._open_applicant_detail(href)
            self.observed_applicants.add(key)
            resume = None
            if _visible_control(spec.download, detail):
                control = spec.download.find(detail)
                filename = control.get_attribute(spec.filename_attribute) if spec.filename_attribute else None
                if filename is not None and (PureWindowsPath(filename).name != filename or
                                             any(ord(char) < 32 for char in filename)):
                    raise BrowserAccessError("The CV control has an unsafe filename attribute.")
                suffix = ".docx" if PureWindowsPath(filename or "").suffix.lower() == ".docx" else ".pdf"
                self._download_formats[href] = suffix
                resume = EmployerResume("resume" + suffix, href)
            if resume is None:
                self.missing_resume_actions += 1
            result.append(EmployerApplicant(identity, name, resume))
            if self.remaining is not None:
                self.remaining -= 1
        return Page(tuple(result), next_url if self.remaining != 0 else None)

    @contextmanager
    def open_resume(self, reference: str) -> Iterator[ResumeTransfer]:
        suffix = self._download_formats.get(reference)
        if suffix is None:
            raise ResumeDownloadError("No permitted resume download action was observed.")
        detail = self._open_applicant_detail(reference)
        self._require_session(wait=False)
        control = self.navigation.download.find(detail)
        if not _visible_control(self.navigation.download, detail):
            raise ResumeDownloadError("The applicant's verified CV control is unavailable.")
        with self._downloader.open(self.page, control, suffix, self._verification_visible) as transfer:
            yield transfer
        self.downloads_completed += 1

    def close(self) -> None:
        self.context.close()


@contextmanager
def chromium(
    state: Path, *, executable_path: str | None = None, headless: bool = False,
) -> Iterator[tuple[BrowserContext, BrowserPage]]:
    channel = os.getenv("JOBINJA_BROWSER_CHANNEL") or None
    if channel not in (None, "msedge", "chrome") or (channel and executable_path):
        raise BrowserAccessError("Choose one installed browser channel or Chromium executable.")
    profile = private_directory(state / "browser-profile")
    # Keep Chromium's temporary download files inside the private local state.
    with TemporaryDirectory(prefix="browser-downloads-", dir=state) as directory, sync_playwright() as pw:
        try:
            context = pw.chromium.launch_persistent_context(
                profile, executable_path=executable_path, channel=channel, headless=headless,
                accept_downloads=True, downloads_path=directory,
                env={k: v for k, v in os.environ.items()
                     if not k.startswith(("JOBINJA_", "OPENAI_", "GEMINI_"))},
            )
        except PlaywrightError as error:
            profile_socket_denied = any(
                "process_singleton_posix.cc" in line and "socket() failed: Operation not permitted" in line
                for line in str(error).splitlines()
            )
            raise BrowserLaunchError(profile_socket_denied=profile_socket_denied) from None
        try:
            context.set_default_timeout(TIMEOUT_MS)
            pages = context.pages
            yield context, pages[0] if pages else context.new_page()
        finally:
            context.close()
