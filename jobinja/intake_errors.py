"""Private-data-safe intake events shared by the browser and scan pipeline."""


class EmployerCollectionError(RuntimeError):
    """The employer collection could not continue."""


class EmployerAuthenticationRequired(EmployerCollectionError):
    """An authorized operator must complete verification."""


class IncompleteIntake(EmployerCollectionError):
    """Intake found a posting or application scope that needs operator review."""


class ResumeDownloadError(OSError, EmployerCollectionError):
    """A download failure with a message assembled from safe operator diagnostics."""
