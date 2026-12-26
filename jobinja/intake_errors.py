"""Private-data-safe intake events shared by the browser and scan pipeline."""


class EmployerCollectionError(RuntimeError):
    """The employer collection could not continue."""


class BrowserAccessError(RuntimeError):
    """A redacted, user-facing browser error."""


class BrowserLaunchError(BrowserAccessError):
    """Chromium failed to start before any employer navigation."""

    def __init__(self, *, profile_socket_denied: bool = False):
        if profile_socket_denied:
            super().__init__("Chromium could not start. The worker host denied creation of the browser "
                             "profile socket. Use a worker host that permits Chromium profile sockets.")
            return
        super().__init__("Chromium could not start. Check the installed executable, browser dependencies, "
                         "and private browser-profile permissions on the worker host.")


class EmployerAuthenticationRequired(EmployerCollectionError):
    """An authorized operator must complete verification."""


class IncompleteIntake(EmployerCollectionError):
    """Intake found a posting or application scope that needs operator review."""


class ResumeDownloadError(OSError, EmployerCollectionError):
    """A download failure with a message assembled from safe operator diagnostics."""
