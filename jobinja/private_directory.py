"""Private per-user directories for employer files and browser session state."""

import base64
import os
from pathlib import Path
import stat
import subprocess
from tempfile import NamedTemporaryFile


class PrivateDirectoryError(ValueError):
    """The directory could not be restricted to the current user."""


_WINDOWS_ACL = """
$ErrorActionPreference = 'Stop'
$path = $env:JOBINJA_ACL_PATH
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
try { $acl = Get-Acl -LiteralPath $path } catch { exit 23 }
try {
    if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) { exit 21 }
    $allowed = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) |
        Where-Object { $_.AccessControlType -eq 'Allow' })
    if (!$allowed.Count -or @($allowed | Where-Object {
        $_.IdentityReference.Value -ne $sid.Value
    }).Count) { exit 22 }
} catch { exit 24 }
"""


def _create_private_windows_directory(path: Path) -> None:
    """Create the final directory with a protected, current-user-only DACL.

    Set the descriptor at creation, not after data could be written. Windows'
    Python mkdir(0700) grants administrator/system access as well, which is not
    sufficient for this application's stricter private-directory policy.
    """
    import ctypes
    from ctypes import wintypes
    import re

    system = Path(os.environ["SystemRoot"]) / "System32"
    identity = subprocess.run([str(system / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
                              capture_output=True, check=True, timeout=15).stdout
    matches = re.findall(rb"S-1-(?:[0-9]+-)*[0-9]+", identity)
    if len(matches) != 1:
        raise PrivateDirectoryError("Could not identify the Windows directory owner.")
    sid = matches[0].decode("ascii")

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [("nLength", wintypes.DWORD),
                    ("lpSecurityDescriptor", ctypes.c_void_p),
                    ("bInheritHandle", wintypes.BOOL)]

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    convert = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                        ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD)]
    convert.restype = wintypes.BOOL
    create = kernel.CreateDirectoryW
    create.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(SecurityAttributes)]
    create.restype = wintypes.BOOL
    free = kernel.LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    descriptor = ctypes.c_void_p()
    # Protected DACL, inherited by children, exactly one full-access trustee.
    if not convert(f"O:{sid}D:P(A;OICI;FA;;;{sid})", 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        attrs = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, False)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not create(str(path), ctypes.byref(attrs)):
            error = ctypes.get_last_error()
            if error not in (80, 183):  # Existing path: verify, never rewrite its ACL.
                raise ctypes.WinError(error)
    finally:
        free(descriptor)



def private_directory(path: Path) -> Path:
    try:
        path = Path(os.path.abspath(os.fspath(path)))
        cursor = Path(path.anchor)
        for part in path.parts[1:]:
            cursor = cursor / part
            if cursor.is_symlink() or cursor.is_junction():
                raise PrivateDirectoryError("Use a private directory without redirected path components.")
        if os.name == "nt":
            if not path.exists():
                _create_private_windows_directory(path)
        else:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = path.resolve(strict=True)
        if not path.is_dir():
            raise PrivateDirectoryError("The configured private path must be a directory.")
        if os.name == "nt":
            # EncodedCommand avoids Windows argument quoting/PowerShell
            # parsing differences; the path remains a literal environment value.
            encoded = base64.b64encode(_WINDOWS_ACL.encode("utf-16-le")).decode("ascii")
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                env=os.environ | {
                    "JOBINJA_ACL_PATH": str(path),
                },
                capture_output=True, check=False, timeout=15,
            )
            if result.returncode:
                message = {
                    21: "Windows private directory owner does not match the current user.",
                    22: "Windows private directory grants access to another identity.",
                    23: "Windows private directory ACL could not be read.",
                    24: "Windows private directory ACL could not be evaluated.",
                }.get(result.returncode, "Windows private directory ACL verification failed.")
                raise PrivateDirectoryError(message)
        elif path.stat().st_uid != os.getuid() or stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise PrivateDirectoryError("Use a directory owned by the current user with mode 0700.")
    except (OSError, RuntimeError, subprocess.SubprocessError):
        raise PrivateDirectoryError("Could not verify a private per-user directory.") from None
    return path



def directory_writable(path: Path) -> bool:
    """Perform a short private write probe without retaining application data."""
    path = Path(path)
    if path.is_symlink() or path.is_junction() or not path.is_dir():
        return False
    try:
        with NamedTemporaryFile(dir=path, prefix=".jobinja-health-", delete=True) as probe:
            probe.write(b"jobinja-health-check")
            probe.flush()
            os.fsync(probe.fileno())
        return True
    except OSError:
        return False
