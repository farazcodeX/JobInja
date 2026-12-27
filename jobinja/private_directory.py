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
try {
    if ($env:JOBINJA_ACL_NEW -eq '1') {
        # Python 3.13 creates Windows 0700 directories with explicit
        # administrator/system rules. Build a fresh DACL for NEW paths only
        # instead of retaining those rules or relying on the inherited owner.
        $acl = [Security.AccessControl.DirectorySecurity]::new()
        $acl.SetOwner($sid)
        $acl.SetAccessRuleProtection($true, $false)
        $inheritance = [Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            $sid, [Security.AccessControl.FileSystemRights]::FullControl,
            $inheritance, [Security.AccessControl.PropagationFlags]::None,
            [Security.AccessControl.AccessControlType]::Allow)
        $acl.AddAccessRule($rule)
        Set-Acl -LiteralPath $path -AclObject $acl
    }
    $acl = Get-Acl -LiteralPath $path
    if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) { exit 21 }
    $allowed = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) |
        Where-Object { $_.AccessControlType -eq 'Allow' })
    if (!$allowed.Count -or @($allowed | Where-Object {
        $_.IdentityReference.Value -ne $sid.Value
    }).Count) { exit 22 }
} catch { exit 23 }

"""


def private_directory(path: Path) -> Path:
    try:
        path = Path(os.path.abspath(os.fspath(path)))
        cursor = Path(path.anchor)
        for part in path.parts[1:]:
            cursor = cursor / part
            if cursor.is_symlink() or cursor.is_junction():
                raise PrivateDirectoryError("Use a private directory without redirected path components.")
        try:
            path.mkdir(mode=0o700, parents=True)
            created = True
        except FileExistsError:
            created = False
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
                    "JOBINJA_ACL_PATH": str(path), "JOBINJA_ACL_NEW": "1" if created else "0",
                },
                capture_output=True, check=False, timeout=15,
            )
            if result.returncode:
                message = {
                    21: "Windows private directory owner does not match the current user.",
                    22: "Windows private directory grants access to another identity.",
                    23: "Windows private directory ACL could not be read or set.",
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
