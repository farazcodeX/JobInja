"""Read the employer's rendered download controls within the authorized session."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from html.parser import HTMLParser
from ipaddress import ip_address
from pathlib import Path
from time import monotonic
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import (
    BrowserContext, Error as PlaywrightError, Locator, Page, TimeoutError as PlaywrightTimeout,
)

from jobinja.employer_collection import ResumeTransfer
from jobinja.intake_errors import EmployerAuthenticationRequired, ResumeDownloadError


MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
_REDIRECTS = {301, 302, 303, 307, 308}
_VIEWER_ATTRIBUTES = {"a": "href", "embed": "src", "iframe": "src", "object": "data"}
_CHUNK_SIZE = 64 * 1024
_MAX_HTML_BYTES = 512 * 1024


def _loopback(hostname: str) -> bool:
    if hostname == "localhost":
        return True
    with suppress(ValueError):
        return ip_address(hostname).is_loopback
    return False


def download_origin(url: str) -> tuple[str, str, int]:
    if any(ord(char) < 33 or char == "\\" for char in url):
        raise ValueError("Invalid download URL.")
    parsed = urlsplit(url)
    host = parsed.hostname
    if (not host or parsed.username is not None or parsed.password is not None
            or not (parsed.scheme == "https" or (parsed.scheme == "http" and _loopback(host)))):
        raise ValueError("Downloads require an HTTPS origin or a loopback test origin.")
    default = 443 if parsed.scheme == "https" else 80
    return parsed.scheme, host, parsed.port if parsed.port is not None else default


def is_recaptcha_challenge_frame(src: str) -> bool:
    """Recognize a rendered reCAPTCHA challenge without opening or interacting with it."""
    try:
        frame = urlsplit(src, scheme="https")
    except ValueError:
        return False
    return (
        frame.scheme == "https"
        and frame.netloc.lower() in {"google.com", "www.google.com", "recaptcha.net", "www.recaptcha.net"}
        and frame.path in {"/recaptcha/api2/anchor", "/recaptcha/enterprise/anchor"}
    )


class _ViewerHTML(HTMLParser):
    def __init__(self, document_id: str | None, verification_ids: frozenset[str]) -> None:
        super().__init__(convert_charrefs=True)
        self.document_id = document_id
        self.verification_ids = verification_ids
        self.requires_verification = False
        self.document_links: list[str] = []
        self.has_base = False

    def handle_starttag(self, tag: str, attributes: list[tuple[str, str | None]]) -> None:
        attrs = dict(attributes)
        if tag == "input" and (attrs.get("type") or "").lower() == "password":
            self.requires_verification = True
        if (attrs.get("data-testid") in self.verification_ids
                or (tag == "iframe" and is_recaptcha_challenge_frame(attrs.get("src") or ""))):
            self.requires_verification = True
        if tag == "base" and attrs.get("href") is not None:
            self.has_base = True
        if self.document_id is not None and attrs.get("id") == self.document_id:
            self.document_links.append(attrs.get(_VIEWER_ATTRIBUTES.get(tag)) or "")


class BrowserResumeDownload:
    """Acquire one CV through a rendered URL or normal browser download event."""

    def __init__(
        self, context: BrowserContext, panel: str, origins: tuple[str, ...], *,
        max_bytes: int, timeout_ms: int, viewer_document_id: str | None,
        verification_paths: tuple[str, ...], verification_ids: frozenset[str],
    ) -> None:
        self.context = context
        self.panel_origin = download_origin(panel)
        self.origins = {self.panel_origin, *(download_origin(origin) for origin in origins)}
        if self.panel_origin[0] == "https" and any(origin[0] != "https" for origin in self.origins):
            raise ValueError("An HTTPS employer panel requires HTTPS download origins.")
        self.max_bytes = max_bytes
        self.timeout_ms = timeout_ms
        self.viewer_document_id = viewer_document_id
        self.verification_paths = verification_paths
        self.verification_ids = verification_ids

    def _url(self, base: str, href: str) -> str:
        try:
            if not href or any(ord(char) < 33 or char == "\\" for char in href):
                raise ValueError
            target = urljoin(base, href)
            origin = download_origin(target)
            if origin not in self.origins:
                raise ValueError
        except ValueError:
            raise ResumeDownloadError("The CV link or redirect uses an unapproved download origin.") from None
        parsed = urlsplit(target)
        if origin == self.panel_origin and parsed.path in self.verification_paths:
            raise EmployerAuthenticationRequired("Complete employer verification in the authorized browser.")
        return parsed._replace(fragment="").geturl()

    @staticmethod
    def _transport_error(error: PlaywrightError) -> ResumeDownloadError:
        message = str(error).lower()
        if isinstance(error, PlaywrightTimeout) or "timeout" in message or "timed out" in message:
            return ResumeDownloadError("The CV download timed out. Retry from the authorized session.")
        if "cert" in message and any(word in message for word in ("tls", "ssl", "cert_")):
            return ResumeDownloadError("TLS validation failed for the CV download. Check the trusted connection.")
        return ResumeDownloadError("The CV transfer was interrupted or the connection closed.")

    def _read_url(self, url: str, content_type: str) -> bytes:
        deadline = monotonic() + self.timeout_ms / 1000
        followed_viewer = False
        visited = set()
        for _ in range(8):
            left = int((deadline - monotonic()) * 1000)
            if left < 1:
                raise ResumeDownloadError("The CV download timed out. Retry from the authorized session.")
            if url in visited:
                break
            visited.add(url)
            try:
                response = self.context.request.get(url, timeout=left, max_redirects=0, max_retries=0)
            except PlaywrightError as error:
                raise self._transport_error(error) from None
            try:
                status = response.status
                headers = response.headers
                response_origin = download_origin(url)
                media_type = headers.get("content-type", "").partition(";")[0].strip().lower()
                if status in _REDIRECTS:
                    url = self._url(url, headers.get("location", ""))
                    continue
                if status == 401 and response_origin == self.panel_origin:
                    raise EmployerAuthenticationRequired("Complete employer sign-in in the authorized browser.")
                length = headers.get("content-length", "")
                is_html = media_type in {"text/html", "application/xhtml+xml"}
                panel_html = response_origin == self.panel_origin and status in {403, 429}
                if is_html and (status == 200 or panel_html):
                    cap = min(self.max_bytes, _MAX_HTML_BYTES)
                    body = self._body(response, length, cap, headers.get("content-encoding", ""))
                    viewer = _ViewerHTML(self.viewer_document_id, self.verification_ids)
                    viewer.feed(body.decode("utf-8", errors="replace"))
                    if response_origin == self.panel_origin and viewer.requires_verification:
                        raise EmployerAuthenticationRequired("Complete employer verification in the authorized browser.")
                    if status == 200 and not followed_viewer and not viewer.has_base and len(viewer.document_links) == 1:
                        url = self._url(url, viewer.document_links[0])
                        followed_viewer = True
                        continue
                if status != 200:
                    raise ResumeDownloadError(f"The CV server returned HTTP {status}.")
                acceptable = {content_type, "application/octet-stream", ""}
                if content_type == "application/pdf":
                    acceptable.add("application/x-pdf")
                if media_type not in acceptable:
                    raise ResumeDownloadError("The CV response is neither the expected document nor a configured viewer.")
                return self._body(response, length, self.max_bytes, headers.get("content-encoding", ""))
            finally:
                with suppress(PlaywrightError):
                    response.dispose()
        raise ResumeDownloadError("The CV redirect or viewer chain exceeded the permitted limit.")

    def _body(self, response, length: str, cap: int, encoding: str) -> bytes:
        expected = int(length) if length.isascii() and length.isdecimal() and len(length) <= 16 else None
        if expected is not None and expected > cap:
            raise ResumeDownloadError("The CV response exceeded its configured size limit.")
        try:
            body = response.body()
        except PlaywrightError as error:
            raise self._transport_error(error) from None
        if len(body) > cap:
            raise ResumeDownloadError("The CV response exceeded its configured size limit.")
        if not body or (encoding.lower() in {"", "identity"} and expected is not None and len(body) != expected):
            raise ResumeDownloadError("The CV response was empty or incomplete.")
        return body

    @contextmanager
    def open(
        self, page: Page, control: Locator, suffix: str, verification_visible: Callable[[], bool],
    ) -> Iterator[ResumeTransfer]:
        content_type = MEDIA_TYPES[suffix]
        try:
            href = control.get_attribute("href", timeout=self.timeout_ms)
        except PlaywrightError as error:
            raise self._transport_error(error) from None
        if href and href != "#" and not href.startswith("blob:"):
            body = self._read_url(self._url(page.url, href), content_type)
            yield ResumeTransfer(content_type, (body[i:i + _CHUNK_SIZE] for i in range(0, len(body), _CHUNK_SIZE)))
            return
        if href and href.startswith("blob:"):
            self._url(page.url, href.removeprefix("blob:"))
            if download_origin(href.removeprefix("blob:")) != self.panel_origin:
                raise ResumeDownloadError("The browser Blob is outside the verified employer origin.")
        with self._browser_file(page, control, verification_visible) as path, path.open("rb") as source:
            yield ResumeTransfer(content_type, iter(lambda: source.read(_CHUNK_SIZE), b""))

    @contextmanager
    def _browser_file(
        self, page: Page, control: Locator, verification_visible: Callable[[], bool],
    ) -> Iterator[Path]:
        # Download.path() has no deadline. Observe the Chromium page's download
        # progress before calling it so a started but stalled download can be canceled.
        cdp = self.context.new_cdp_session(page)
        begins = {}
        progress = {}
        statuses = []
        download = None

        def on_response(response):
            if response.request.is_navigation_request() and response.frame == page.main_frame:
                with suppress(ValueError):
                    statuses.append((response.status, download_origin(response.url)))

        page.on("response", on_response)
        deadline = monotonic() + self.timeout_ms / 1000
        try:
            cdp.on("Page.downloadWillBegin", lambda event: begins.setdefault(event["url"], event["guid"]))
            cdp.on("Page.downloadProgress", lambda event: progress.update({event["guid"]: event}))
            cdp.send("Page.enable")
            with page.expect_download(timeout=self.timeout_ms) as pending:
                control.click(timeout=self.timeout_ms)
            download = pending.value
            self._url(page.url, download.url.removeprefix("blob:"))
            while True:
                event = progress.get(begins.get(download.url), {})
                if event.get("receivedBytes", 0) > self.max_bytes:
                    raise ResumeDownloadError("The browser download exceeded the intake size limit.")
                if event.get("state") == "completed":
                    break
                if event.get("state") == "canceled":
                    raise ResumeDownloadError("The CV transfer was interrupted or canceled.")
                remaining = (deadline - monotonic()) * 1000
                if remaining <= 0:
                    raise ResumeDownloadError("The browser CV download timed out before it finished.")
                # Pump events while Chromium owns the transfer.
                page.wait_for_timeout(min(remaining, 50))
            path = Path(download.path())
            if path.stat().st_size > self.max_bytes:
                raise ResumeDownloadError("The browser download exceeded the intake size limit.")
            yield path
        except PlaywrightError as error:
            with suppress(PlaywrightError):
                if verification_visible():
                    raise EmployerAuthenticationRequired("Complete employer verification in the authorized browser.") from None
            if statuses:
                status, origin = statuses[-1]
                if status == 401 and origin == self.panel_origin:
                    raise EmployerAuthenticationRequired("Complete employer sign-in in the authorized browser.") from None
                if status >= 400:
                    raise ResumeDownloadError(f"The CV server returned HTTP {status}.") from None
            raise self._transport_error(error) from None
        finally:
            page.remove_listener("response", on_response)
            with suppress(PlaywrightError):
                cdp.detach()
            if download is not None:
                with suppress(PlaywrightError):
                    download.cancel()
                with suppress(PlaywrightError):
                    download.delete()
