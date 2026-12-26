"""Publish the workbook and its linked originals to an authorized HR share."""

import hashlib
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile

from jobinja.resume import resolve_archived_resume


class PublicationError(OSError):
    """The configured HR share could not be updated."""


def file_digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def publication_destination(data: Path, destination: Path, browser_state=None) -> Path:
    """Verify an existing dedicated share without following redirected components."""
    destination = Path(os.path.abspath(destination))
    cursor = Path(destination.anchor)
    for part in destination.parts[1:]:
        cursor /= part
        if cursor.is_symlink() or cursor.is_junction():
            raise ValueError("The configured HR share contains a redirected path component.")
    root = destination.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("The configured HR share must be an existing directory.")
    private_paths = [Path(data).resolve()]
    if browser_state:
        private_paths.append(Path(browser_state).resolve())
    if any(root.is_relative_to(path) or path.is_relative_to(root) for path in private_paths):
        raise ValueError("Separate private state and HR output.")
    return root


def publish(data, destination, records):
    """Publish only linked originals and the workbook to an existing HR directory."""
    data = Path(data).resolve(strict=True)
    root = publication_destination(data, destination)
    workbook = data / "report.xlsx"
    if workbook.is_symlink() or workbook.is_junction() or not workbook.is_file():
        raise ValueError("The private workbook is unavailable or redirected.")
    files = []
    for record in records:
        source = resolve_archived_resume(data / "resumes", record.resume_path)
        if record.resume_path and not source:
            raise OSError("Missing archived original. Restore it before publication.")
        if source:
            expected = source.stem.partition("-")[2]
            if expected and file_digest(source) != expected:
                raise OSError("Archived original failed its digest check.")
            files.append(source)
    files.append(data / "report.xlsx")
    for source in files:
        target = root / source.relative_to(data)
        for parent in target.relative_to(root).parents:
            folder = root / parent
            if folder.is_symlink() or folder.is_junction():
                raise ValueError("Unexpected shared folder redirect.")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() or target.is_junction():
            raise ValueError("Unexpected publication redirect.")
        digest = file_digest(source)
        if target.exists() and source != data / "report.xlsx":
            if file_digest(target) != digest:
                raise OSError("Conflicting shared original. Review before retrying.")
            continue
        with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temp = Path(stream.name)
        try:
            shutil.copyfile(source, temp)
            if file_digest(temp) != digest:
                raise OSError("Shared copy failed verification.")
            if os.name == "posix":
                temp.chmod(0o640)
            temp.replace(target)
            if os.name == "posix":
                directory_fd = os.open(target.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
        finally:
            temp.unlink(missing_ok=True)
