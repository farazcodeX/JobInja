"""Private per-user directories for employer files and browser session state."""

import os
from pathlib import Path
import stat
import subprocess
from tempfile import NamedTemporaryFile


class PrivateDirectoryError(ValueError):
    """The directory could not be restricted to the current user."""


def _windows_current_sid() -> str:
    """Get the current token's SID without recording an account name."""
    import re

    system = Path(os.environ["SystemRoot"]) / "System32"
    identity = subprocess.run([str(system / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
                              capture_output=True, check=True, timeout=15).stdout
    matches = re.findall(rb"S-1-(?:[0-9]+-)*[0-9]+", identity)
    if len(matches) != 1:
        raise PrivateDirectoryError("Could not identify the Windows directory owner.")
    return matches[0].decode("ascii")


def _create_private_windows_directory(path: Path, sid: str) -> None:
    """Create the final directory atomically with a current-user-only DACL."""
    import ctypes
    from ctypes import wintypes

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



def _verify_private_windows_directory(path: Path, sid: str) -> None:
    """Read the actual NTFS owner and DACL without PowerShell or changing them."""
    import ctypes
    from ctypes import wintypes

    class ACLSizeInfo(ctypes.Structure):
        _fields_ = [("AceCount", wintypes.DWORD), ("AclBytesInUse", wintypes.DWORD),
                    ("AclBytesFree", wintypes.DWORD)]

    class ACEHeader(ctypes.Structure):
        _fields_ = [("AceType", wintypes.BYTE), ("AceFlags", wintypes.BYTE),
                    ("AceSize", wintypes.WORD)]

    pointer = ctypes.c_void_p
    ppointer = ctypes.POINTER(pointer)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    query = advapi.GetNamedSecurityInfoW
    query.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ppointer, ppointer,
                      ppointer, ppointer, ppointer]
    query.restype = wintypes.DWORD
    convert = advapi.ConvertStringSidToSidW
    convert.argtypes = [wintypes.LPCWSTR, ppointer]
    convert.restype = wintypes.BOOL
    equal = advapi.EqualSid
    equal.argtypes = [pointer, pointer]
    equal.restype = wintypes.BOOL
    valid = advapi.IsValidSid
    valid.argtypes = [pointer]
    valid.restype = wintypes.BOOL
    sid_length = advapi.GetLengthSid
    sid_length.argtypes = [pointer]
    sid_length.restype = wintypes.DWORD
    acl_info = advapi.GetAclInformation
    acl_info.argtypes = [pointer, pointer, wintypes.DWORD, wintypes.DWORD]
    acl_info.restype = wintypes.BOOL
    get_ace = advapi.GetAce
    get_ace.argtypes = [pointer, wintypes.DWORD, ppointer]
    get_ace.restype = wintypes.BOOL
    free = kernel.LocalFree
    free.argtypes = [pointer]
    free.restype = pointer

    owner, dacl, descriptor, current = pointer(), pointer(), pointer(), pointer()
    if not convert(sid, ctypes.byref(current)):
        raise PrivateDirectoryError("Windows directory owner identity could not be validated.")
    try:
        # SE_FILE_OBJECT and OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION.
        result = query(str(path), 1, 5, ctypes.byref(owner), None,
                       ctypes.byref(dacl), None, ctypes.byref(descriptor))
        if result:
            raise PrivateDirectoryError(f"Windows private directory ACL could not be read (error {result}).")
        if not owner.value or not equal(owner, current):
            raise PrivateDirectoryError("Windows private directory owner does not match the current user.")
        info = ACLSizeInfo()
        if not dacl.value or not acl_info(dacl, ctypes.byref(info), ctypes.sizeof(info), 2):
            raise PrivateDirectoryError("Windows private directory has no verifiable access list.")
        allowed = False
        for index in range(info.AceCount):
            ace = pointer()
            if not get_ace(dacl, index, ctypes.byref(ace)) or not ace.value:
                raise PrivateDirectoryError("Windows private directory has an invalid access entry.")
            header = ACEHeader.from_address(ace.value)
            # Basic deny ACEs cannot grant access. Reject unsupported/conditional
            # ACE variants rather than guessing whether they grant access.
            if header.AceType == 1:
                continue
            if header.AceType != 0 or header.AceSize < 16:
                raise PrivateDirectoryError("Windows private directory has an unsupported access entry.")
            trustee = pointer(ace.value + 8)  # ACE_HEADER + ACCESS_MASK
            if not valid(trustee) or sid_length(trustee) > header.AceSize - 8:
                raise PrivateDirectoryError("Windows private directory has an invalid access identity.")
            if not equal(trustee, current):
                raise PrivateDirectoryError("Windows private directory grants access to another identity.")
            allowed = True
        if not allowed:
            raise PrivateDirectoryError("Windows private directory has no permitted access for the current user.")
    finally:
        if descriptor.value:
            free(descriptor)
        free(current)



def private_directory(path: Path, *, create: bool = True) -> Path:
    """Validate a private directory; observational callers must use create=False."""
    try:
        path = Path(os.path.abspath(os.fspath(path)))
        cursor = Path(path.anchor)
        for part in path.parts[1:]:
            cursor = cursor / part
            if cursor.is_symlink() or cursor.is_junction():
                raise PrivateDirectoryError("Use a private directory without redirected path components.")
        if os.name == "nt":
            sid = _windows_current_sid()
            if create and not path.exists():
                _create_private_windows_directory(path, sid)
        elif create:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = path.resolve(strict=True)
        if not path.is_dir():
            raise PrivateDirectoryError("The configured private path must be a directory.")
        if os.name == "nt":
            _verify_private_windows_directory(path, sid)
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


def directory_accessible(path: Path) -> bool:
    """Check existing directory permissions without creating a write-probe file.

    This is metadata-only: success does not prove a future write will succeed.
    Reject redirected components and known read-only filesystems.
    """
    try:
        path = Path(os.path.abspath(os.fspath(path)))
        cursor = Path(path.anchor)
        for part in path.parts[1:]:
            cursor /= part
            if cursor.is_symlink() or cursor.is_junction():
                return False
        if not path.is_dir() or not os.access(path, os.R_OK | os.W_OK | os.X_OK):
            return False
        if hasattr(os, "statvfs") and getattr(os, "ST_RDONLY", 0):
            if os.statvfs(path).f_flag & os.ST_RDONLY:
                return False
        return True
    except (OSError, ValueError, RuntimeError):
        return False
