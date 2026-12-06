"""Private per-user directories for employer files and browser session state."""

import os
from pathlib import Path
import stat
import subprocess


class PrivateDirectoryError(ValueError):
    """The directory could not be restricted to the current user."""


_WINDOWS_ACL = """
$ErrorActionPreference = 'Stop'
$path = $env:JOBINJA_ACL_PATH
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
$acl = Get-Acl -LiteralPath $path
if ($env:JOBINJA_ACL_NEW -eq '1') {
    $acl.SetAccessRuleProtection($true, $false)
    $rule = [Security.AccessControl.FileSystemAccessRule]::new(
        $sid, 'FullControl', 'ContainerInherit, ObjectInherit', 'None', 'Allow')
    $acl.SetAccessRule($rule)
    Set-Acl -LiteralPath $path -AclObject $acl
    $acl = Get-Acl -LiteralPath $path
}
if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) { exit 1 }
$allowed = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) |
    Where-Object { $_.AccessControlType -eq 'Allow' })
if (!$allowed.Count -or @($allowed | Where-Object {
    $_.IdentityReference.Value -ne $sid.Value
}).Count) { exit 1 }
"""


def private_directory(path: Path) -> Path:
    if path.is_symlink() or path.is_junction():
        raise PrivateDirectoryError("Use a private directory without a symbolic link or junction.")
    try:
        try:
            path.mkdir(mode=0o700, parents=True)
            created = True
        except FileExistsError:
            created = False
        path = path.resolve(strict=True)
        if not path.is_dir():
            raise PrivateDirectoryError("The configured private path must be a directory.")
        if os.name == "nt":
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _WINDOWS_ACL],
                env=os.environ | {
                    "JOBINJA_ACL_PATH": str(path), "JOBINJA_ACL_NEW": "1" if created else "0",
                },
                capture_output=True, check=True, timeout=15,
            )
        elif path.stat().st_uid != os.getuid() or stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise PrivateDirectoryError("Use a directory owned by the current user with mode 0700.")
    except (OSError, RuntimeError, subprocess.SubprocessError):
        raise PrivateDirectoryError("Could not verify a private per-user directory.") from None
    return path
