"""Verified application-data backups and safe, isolated restore operations.

Backups are deliberately offline: this module never uploads data. Configure
JOBINJA_BACKUP_DIR to a separately mounted destination for off-volume copies.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
from typing import Iterator
from uuid import uuid4
import zipfile

from jobinja.private_directory import private_directory
from jobinja.recovery_inventory import _configured_store_conflict, _excluded, inventory_digest, inspect_inventory, _mount_for, _mounts
from jobinja.scans import scan_lock_path
from jobinja.storage import InvalidStore, RunInProgress, _lock_file, _reject_redirected_path


class BackupError(RuntimeError):
    """A backup or restore could not be completed safely."""


_MANIFEST = "backup-manifest.json"
_ARCHIVE_METADATA = "backup-metadata.json"
_MAX_FILES = 100_000
_MAX_RESTORE_BYTES = 10 * 1024**3
_MAX_MANIFEST_BYTES = 64 * 1024**2
_MAX_METADATA_BYTES = 64 * 1024

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fsync_directory(path: Path) -> None:
    if os.name == "posix":
        descriptor = os.open(path, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)




def _safe_member(name: str) -> PurePosixPath:
    if not isinstance(name, str) or not name or "\\" in name or "\x00" in name:
        raise BackupError("Backup contains an unsafe archive path.")
    posix = PurePosixPath(name)
    windows = PureWindowsPath(name)
    if posix.is_absolute() or windows.is_absolute() or windows.drive:
        raise BackupError("Backup contains an absolute archive path.")
    if any(part in {"", ".", ".."} for part in posix.parts):
        raise BackupError("Backup contains a path traversal entry.")
    if any(part.rstrip(" .") != part or any(ord(char) < 32 or char in '<>:"|?*' for char in part)
           for part in posix.parts):
        raise BackupError("Backup contains a platform-unsafe archive path.")
    reserved = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                *(prefix + digit for prefix in ("COM", "LPT") for digit in "123456789¹²³")}
    if any(part.split(".", 1)[0].rstrip(" ").upper() in reserved for part in posix.parts):
        raise BackupError("Backup contains a reserved platform filename.")
    if posix.as_posix() != name:
        raise BackupError("Backup contains a non-canonical archive path.")
    return posix


def _unredirected(path: str | Path) -> Path:
    try:
        return _reject_redirected_path(Path(path))
    except (InvalidStore, OSError):
        raise BackupError("A backup or restore path is redirected or inaccessible.") from None


def _overlaps(a: Path, b: Path) -> bool:
    return a.is_relative_to(b) or b.is_relative_to(a)


def _live_mount() -> Path:
    return Path(os.path.abspath("/data"))


def _protected_roots() -> list[Path]:
    roots = [_live_mount()]
    if configured := os.getenv("JOBINJA_DATA_DIR"):
        roots.append(_unredirected(configured))
    return roots


def _railway_context() -> bool:
    # Provider metadata is a conservative safety hint, not proof of provenance.
    return any(os.getenv(name) for name in
               ("RAILWAY_PROJECT_ID", "RAILWAY_SERVICE_ID", "RAILWAY_ENVIRONMENT_NAME"))


def _live_source(source: Path) -> bool:
    return _overlaps(source, _live_mount()) or _railway_context()


def _require_live_source(source: Path, guarded: bool) -> bool:
    if not _live_source(source):
        return False
    if not guarded:
        raise BackupError("A live-mount backup requires a reviewed inventory and existing writer locks.")
    configured = os.getenv("JOBINJA_DATA_DIR")
    if (not configured or _unredirected(configured) != source
            or not source.is_relative_to(_live_mount()) or not sys.platform.startswith("linux")):
        raise BackupError("The live source must match the configured root on the reviewed persistent mount.")
    try:
        mounts = _mounts(Path("/proc/self"))
        actual = _mount_for(source, mounts)
        expected = _mount_for(_live_mount(), mounts)
        if (not actual or actual != expected or actual[1] != _live_mount()
                or source.stat().st_dev != _live_mount().stat().st_dev
                or any(target != _live_mount() and target.is_relative_to(source) for _, target in mounts)):
            raise OSError
    except (OSError, ValueError, IndexError):
        raise BackupError("The reviewed persistent mount is missing or ambiguous; refusing live backup.") from None
    return True


def _check_destination(path: Path, *, source: Path | None = None, live=False) -> None:
    if any(_overlaps(path, root) for root in _protected_roots()):
        raise BackupError("Keep recovery storage outside the live data directory and mount.")
    if live and source is not None:
        # Reject aliases on the source filesystem before creating any directory.
        ancestor = path
        while not ancestor.exists() and ancestor != ancestor.parent:
            ancestor = ancestor.parent
        try:
            if ancestor.stat().st_dev == source.stat().st_dev:
                raise BackupError("Keep live recovery staging on a separate filesystem.")
        except OSError:
            raise BackupError("Could not verify the recovery destination filesystem.") from None


def _verify_reviewed_inventory(source: Path, digest: str) -> tuple[dict, str]:
    scan_name = os.getenv("JOBINJA_SCAN_STORE_NAME", "scans.json")
    workflow_name = os.getenv("JOBINJA_WORKFLOW_STORE_NAME", "workflow.json")
    approval = None
    if configured := os.getenv("JOBINJA_RUBRIC_APPROVALS"):
        path = _unredirected(configured)
        if not path.is_relative_to(source):
            raise BackupError("An external approval registry is not covered by this snapshot.")
        approval = path.relative_to(source)
    policy = {"scan_name": scan_name, "workflow_name": workflow_name, "approval": approval}
    observation = inspect_inventory(source, **policy)
    if (not observation["complete"] or observation["inventory_sha256"] != digest
            or observation["expected"]["approval_registry"] is False):
        raise BackupError("Persistent data no longer matches the complete reviewed inventory.")
    return policy, observation["selected_inventory_sha256"]


def _publish_directory(staging: Path, target: Path) -> None:
    """Publish atomically without replacing even an empty directory on Linux/Windows."""
    if os.name == "nt":
        os.rename(staging, target)  # Windows rename fails if the destination exists.
    elif sys.platform.startswith("linux"):
        # POSIX rename can replace an empty directory after a check-then-rename race.
        try:
            rename = ctypes.CDLL(None, use_errno=True).renameat2
        except AttributeError:
            raise BackupError("Atomic no-replace publication is unavailable on this system.") from None
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        if rename(-100, os.fsencode(staging), -100, os.fsencode(target), 1) != 0:
            code = ctypes.get_errno()
            if code in {errno.EEXIST, errno.ENOTEMPTY}:
                raise BackupError("Backup or restore destination already exists; refusing to replace it.")
            raise BackupError("Atomic no-replace publication failed; no data was replaced.")
    else:
        raise BackupError("Atomic no-replace publication is supported on Linux and Windows only.")


def _validate_path_set(names: list[str]) -> None:
    # Reject aliases and file/directory conflicts on all platforms, even when
    # the archive happens to be created on a case-sensitive filesystem.
    files = set()
    directories = {}
    for name in names:
        path = _safe_member(name)
        key = name.casefold()
        if key in files or key in directories:
            raise BackupError("The backup contains conflicting or case-aliased paths.")
        files.add(key)
        for parent in path.parents:
            if parent == PurePosixPath("."):
                continue
            spelling = parent.as_posix()
            key = spelling.casefold()
            if key in files or (key in directories and directories[key] != spelling):
                raise BackupError("The backup contains conflicting or case-aliased paths.")
            directories[key] = spelling


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0xFFFF
    return stat.S_ISLNK(mode)


@contextmanager
def _consistent_snapshot_locks(data_dir: Path, *, existing_only=False, lock_profile="current") -> Iterator[None]:
    """Block the application and scan writers while the data tree is snapshotted."""
    workflow_name = os.getenv("JOBINJA_WORKFLOW_STORE_NAME", "workflow.json")
    if (not isinstance(workflow_name, str) or Path(workflow_name).name != workflow_name
            or "/" in workflow_name or "\\" in workflow_name or not workflow_name.endswith(".json")
            or workflow_name in {"applications.json", "scans.json"}):
        raise BackupError("The configured workflow store name is invalid; refusing an inconsistent backup.")
    scan_name = os.getenv("JOBINJA_SCAN_STORE_NAME", "scans.json")
    if (not isinstance(scan_name, str) or Path(scan_name).name != scan_name
            or "/" in scan_name or "\\" in scan_name or not scan_name.endswith(".json")
            or scan_name in {"applications.json", workflow_name}):
        raise BackupError("The configured scan store name is invalid; refusing an inconsistent backup.")
    if _configured_store_conflict(scan_name, workflow_name):
        raise BackupError("A configured persistent store conflicts with backup privacy exclusions; refusing an incomplete backup.")
    workflow_lock_names = {f"{workflow_name}.lock", "workflow.json.lock"}
    scan_lock_names = {scan_lock_path(Path(scan_name)).name, "scans.lock"}
    lock_paths = sorted((
        data_dir / "applications.json.lock",
        *(data_dir / name for name in scan_lock_names),
        *(data_dir / name for name in workflow_lock_names),
    ), key=str)
    if (data_dir / "demo-applications.json").exists():
        if (data_dir / "applications.json").exists():
            raise BackupError("Mixed demo and real stores are not supported.")
        lock_paths = [data_dir / name for name in sorted((
            "demo-applications.json.lock", "demo-workflow.json.lock", scan_lock_path(Path("demo-scans.json")).name, "demo-jobs.json.lock"
        ))]
    else:
        lock_paths = sorted([*lock_paths, data_dir / "jobs.json.lock"])
    if lock_profile == "legacy":
        # The verified legacy deployment uses exactly these two lock names.
        # Never use this profile for a newer deployment or a custom layout.
        if (scan_name != "scans.json" or workflow_name != "workflow.json"
                or any((data_dir / name).exists() for name in (
                    "workflow.json", "jobs.json", "rubric-revisions.json", "workflow.json.lock", "jobs.json.lock",
                    "demo-applications.json", "demo-workflow.json", "demo-jobs.json", "demo-scans.json",
                    "demo-applications.json.lock", "demo-workflow.json.lock", "demo-jobs.json.lock", "demo-scans.lock"))):
            raise BackupError("The reviewed legacy lock profile cannot coordinate this persistent layout.")
        lock_paths = [data_dir / "applications.json.lock", data_dir / "scans.lock"]
    elif existing_only:
        # A reviewed current profile uses the effective configured names;
        # do not invent alternate lock files during a production snapshot.
        lock_paths = sorted((data_dir / "applications.json.lock",
                             data_dir / scan_lock_path(Path(scan_name)).name,
                             data_dir / f"{workflow_name}.lock",
                             data_dir / "jobs.json.lock"), key=str)
    with ExitStack() as stack:
        for path in lock_paths:
            if path.is_symlink() or path.is_junction():
                raise BackupError("A persistent-data lock path is redirected.")
            if existing_only and not path.is_file():
                raise BackupError("A required existing writer lock is missing; refusing to create a production lock.")
            lock = stack.enter_context(open(path, "r+b" if existing_only else "a+",
                                            opener=lambda name, flags: os.open(name, flags | getattr(os, "O_NOFOLLOW", 0), 0o600)))
            opened = os.fstat(lock.fileno())
            current = path.stat(follow_symlinks=False)
            if not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1 or (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
                raise BackupError("A persistent-data lock path is redirected or non-regular.")
            try:
                _lock_file(lock)
            except RunInProgress:
                raise BackupError("A scan or application writer is active; retry the backup when it finishes.") from None
        yield


def _copy_stable(source: Path, destination: Path) -> tuple[str, int]:
    before = source.stat(follow_symlinks=False)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise BackupError("Persistent data contains a non-regular file.")
    digest = hashlib.sha256()
    size = 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    with open(source, "rb", opener=lambda name, flags: os.open(name, flags | getattr(os, "O_NOFOLLOW", 0))) as incoming, destination.open("xb") as outgoing:
        opened = os.fstat(incoming.fileno())
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino) or opened.st_nlink != 1:
            raise BackupError("A persistent file was replaced during backup.")
        for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
            outgoing.write(chunk)
            digest.update(chunk)
            size += len(chunk)
        outgoing.flush()
        os.fsync(outgoing.fileno())
    after = source.stat(follow_symlinks=False)
    copied_hash = digest.hexdigest()
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
        raise BackupError("A persistent file changed during backup; no backup was published.")
    if size != before.st_size or _sha256(source) != copied_hash:
        raise BackupError("A persistent file changed while being copied; no backup was published.")
    return copied_hash, size


def _collect_files(data_dir: Path) -> list[Path]:
    selected: list[Path] = []

    def fail_walk(_error: OSError) -> None:
        # os.walk normally ignores scandir failures, which could silently omit
        # an entire directory and publish a seemingly valid partial backup.
        raise BackupError("Persistent-data inventory could not be enumerated.") from None

    for current, dirs, files in os.walk(data_dir, topdown=True, followlinks=False, onerror=fail_walk):
        current_path = Path(current)
        relative_dir = current_path.relative_to(data_dir)
        kept_dirs = []
        for name in sorted(dirs):
            child = current_path / name
            relative = relative_dir / name
            if _excluded(relative, is_dir=True):
                continue
            if child.is_symlink() or child.is_junction():
                raise BackupError("Persistent data contains a redirected directory.")
            kept_dirs.append(name)
        dirs[:] = kept_dirs
        for name in sorted(files):
            source = current_path / name
            relative = relative_dir / name
            if _excluded(relative, is_dir=False):
                continue
            if source.is_symlink() or source.is_junction():
                raise BackupError("Persistent data contains a redirected file.")
            if not stat.S_ISREG(source.stat(follow_symlinks=False).st_mode):
                raise BackupError("Persistent data contains a non-regular file.")
            selected.append(source)
            if len(selected) > _MAX_FILES:
                raise BackupError("Persistent data contains too many files for one backup.")
    if not selected:
        # An initialized empty applications store is still a nonempty payload.
        # A missing mount, incorrect root or entirely excluded tree is not.
        raise BackupError("Refusing an unexplained empty persistent-data inventory.")
    return selected


def _snapshot_inventory(data_dir: Path) -> dict[Path, tuple[int, int, int, int, int]]:
    """Detect ordinary out-of-band additions, removals and writes during the snapshot."""
    inventory = {}
    for path in _collect_files(data_dir):
        info = path.stat(follow_symlinks=False)
        inventory[path] = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return inventory


def create_backup(data_dir: str | Path, destination: str | Path, *,
                  expected_inventory_sha256: str | None = None, lock_profile="current",
                  _encrypted_staging=False) -> dict:
    """Create and verify an immutable backup directory; never replace an existing one."""
    source_root = _unredirected(data_dir)
    try:
        source_root = source_root.resolve(strict=True)
    except OSError:
        raise BackupError("The persistent-data directory does not exist.") from None
    if not source_root.is_dir():
        raise BackupError("The persistent-data path must be a directory.")

    guarded = expected_inventory_sha256 is not None
    live = _require_live_source(source_root, guarded)
    if live and not _encrypted_staging:
        raise BackupError("A live backup must use the encrypted recovery command and private staging.")
    if lock_profile not in {"legacy", "current"} or (lock_profile == "legacy" and not guarded):
        raise BackupError("A legacy lock profile requires a reviewed inventory digest.")
    if guarded and (not isinstance(expected_inventory_sha256, str) or len(expected_inventory_sha256) != 64
                    or any(char not in "0123456789abcdef" for char in expected_inventory_sha256)):
        raise BackupError("A valid reviewed inventory SHA-256 is required.")
    destination_root = _unredirected(destination)
    _check_destination(destination_root, source=source_root, live=live)
    if _overlaps(destination_root, source_root):
        raise BackupError("Keep the backup destination outside the persistent-data tree.")
    try:
        destination_root = private_directory(destination_root)
    except (OSError, ValueError):
        raise BackupError("The backup destination is unavailable or not writable.") from None
    if not destination_root.is_dir() or destination_root.is_relative_to(source_root) or source_root.is_relative_to(destination_root):
        raise BackupError("Keep the backup destination outside the persistent-data tree.")

    created_at = datetime.now(UTC).isoformat()
    identifier = uuid4().hex[:10]
    folder_name = "jobinja-backup-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + identifier
    final_dir = destination_root / folder_name
    if final_dir.exists():
        raise BackupError("A backup with this identifier already exists; refusing to replace it.")

    try:
        temp_dir = Path(tempfile.mkdtemp(prefix=".jobinja-backup-", dir=destination_root))
    except OSError:
        raise BackupError("Could not create a temporary backup directory on the destination.") from None
    if os.name == "posix":
        temp_dir.chmod(0o700)
    try:
        payload_dir = temp_dir / "payload"
        payload_dir.mkdir(mode=0o700)
        entries = []
        with _consistent_snapshot_locks(source_root, existing_only=guarded, lock_profile=lock_profile):
            policy, selected_digest = _verify_reviewed_inventory(source_root, expected_inventory_sha256) if guarded else ({}, None)
            inventory = _snapshot_inventory(source_root)
            if guarded and (source_root / "applications.json" not in inventory
                            or inventory[source_root / "applications.json"][2] <= 0
                            or inventory_digest(source_root, inventory, **policy) != selected_digest):
                raise BackupError("Persistent data no longer matches the complete reviewed inventory.")
            payload_bytes = sum(row[2] for row in inventory.values())
            if payload_bytes > _MAX_RESTORE_BYTES:
                raise BackupError("The persistent-data inventory exceeds the configured restore size limit.")
            if shutil.disk_usage(destination_root).free < 2 * payload_bytes + len(inventory) * 1024 + 1024**2:
                raise BackupError("Insufficient recovery staging capacity for a consistent snapshot.")
            _validate_path_set([p.relative_to(source_root).as_posix() for p in inventory] + [_MANIFEST, _ARCHIVE_METADATA])
            for source in inventory:
                relative = source.relative_to(source_root)
                digest, size = _copy_stable(source, payload_dir / relative)
                entries.append({"path": relative.as_posix(), "sha256": digest, "size_bytes": size})
            if inventory != _snapshot_inventory(source_root):
                raise BackupError("Persistent data changed during the snapshot; no backup was published.")
            if guarded:
                _verify_reviewed_inventory(source_root, expected_inventory_sha256)
            if live:
                _require_live_source(source_root, True)

        manifest = {"schema_version": 1, "files": entries}
        archive_metadata = {
            "schema_version": 1,
            "created_at": created_at,
            "application": "JobInja",
            "application_version": os.getenv("JOBINJA_APP_VERSION", "unknown"),
            "commit": os.getenv("RAILWAY_GIT_COMMIT_SHA") or os.getenv("GIT_COMMIT") or "unknown",
            "file_count": len(entries),
            "verification_status": "pending",
        }
        manifest_bytes = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")
        metadata_bytes = json.dumps(archive_metadata, ensure_ascii=False, sort_keys=True).encode("utf-8")
        if len(manifest_bytes) > _MAX_MANIFEST_BYTES or len(metadata_bytes) > _MAX_METADATA_BYTES:
            raise BackupError("Backup metadata exceeds the configured inspection limit.")
        archive = temp_dir / "backup.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as bundle:
            for entry in entries:
                path = payload_dir / Path(entry["path"])
                info = zipfile.ZipInfo(entry["path"])
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (stat.S_IFREG | 0o600) << 16
                with path.open("rb") as stream, bundle.open(info, "w", force_zip64=True) as output:
                    shutil.copyfileobj(stream, output, length=1024 * 1024)
            bundle.writestr(_MANIFEST, manifest_bytes)
            bundle.writestr(_ARCHIVE_METADATA, metadata_bytes)

        verify_archive(archive)
        archive_digest = _sha256(archive)
        sidecar = temp_dir / "backup.zip.sha256"
        sidecar.write_text(f"{archive_digest}  backup.zip\n", encoding="ascii")
        verify_backup(archive)
        metadata = archive_metadata | {
            "archive": "backup.zip",
            "archive_size_bytes": archive.stat().st_size,
            "archive_sha256": archive_digest,
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "uncompressed_size_bytes": sum(entry["size_bytes"] for entry in entries),
            "reviewed_inventory_sha256": expected_inventory_sha256,
            "verification_status": "verified",
            "independent_destination": None,  # Separate device does not establish independent retention or retrieval.
            "destination_device_matches_data": os.stat(destination_root).st_dev == os.stat(source_root).st_dev,
        }
        (temp_dir / "metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        if os.name == "posix":
            for path in (archive, sidecar, temp_dir / "metadata.json"):
                path.chmod(0o600)
        for item in (archive, sidecar, temp_dir / "metadata.json"):
            with item.open("r+b") as stream:
                os.fsync(stream.fileno())
        shutil.rmtree(payload_dir)
        _fsync_directory(temp_dir)
        if final_dir.exists() or final_dir.is_symlink() or final_dir.is_junction():
            raise BackupError("A backup with this identifier already exists; refusing to replace it.")
        _publish_directory(temp_dir, final_dir)
        _fsync_directory(destination_root)
        return metadata | {"backup_directory": str(final_dir), "archive_path": str(final_dir / "backup.zip")}
    except BackupError:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as error:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise BackupError("Backup failed before publication. Review storage capacity and permissions, then retry.") from None
    finally:
        if temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)


def verify_archive(archive_path: str | Path, *, expected_sha256: str | None = None) -> dict:
    """Verify archive CRCs, safe paths, file manifest, and every payload digest."""
    archive = _unredirected(archive_path)
    if not archive.is_file():
        raise BackupError("The backup archive is missing or redirected.")
    try:
        actual_archive_hash = _sha256(archive)
    except OSError:
        raise BackupError("The backup archive could not be read.") from None
    if expected_sha256 is not None and actual_archive_hash != expected_sha256:
        raise BackupError("The backup archive checksum does not match its sidecar.")
    try:
        with zipfile.ZipFile(archive, "r") as bundle:
            infos = bundle.infolist()
            if len(infos) > _MAX_FILES + 2:
                raise BackupError("The backup archive contains too many entries.")
            if any(info.orig_filename != info.filename for info in infos):
                raise BackupError("The backup archive contains a non-canonical archive path.")
            names = [info.filename for info in infos]
            _validate_path_set(names)
            for info in infos:
                if info.is_dir():
                    raise BackupError("The backup archive contains unexpected directory entries.")
                _safe_member(info.filename)
                if _is_symlink(info):
                    raise BackupError("The backup archive contains a symbolic link.")
                mode = (info.external_attr >> 16) & 0xFFFF
                if stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                    raise BackupError("The backup archive contains a non-regular file.")
            declared_size = sum(info.file_size for info in infos)
            if declared_size > _MAX_RESTORE_BYTES:
                raise BackupError("The backup exceeds the configured restore size limit.")
            if _MANIFEST not in names or _ARCHIVE_METADATA not in names:
                raise BackupError("The backup archive is incomplete; its manifest or metadata is missing.")
            if (bundle.getinfo(_MANIFEST).file_size > _MAX_MANIFEST_BYTES
                    or bundle.getinfo(_ARCHIVE_METADATA).file_size > _MAX_METADATA_BYTES):
                raise BackupError("Backup metadata exceeds the configured inspection limit.")
            bad = bundle.testzip()
            if bad is not None:
                raise BackupError("The backup archive failed its CRC integrity check.")
            manifest_bytes = bundle.read(_MANIFEST)
            manifest = json.loads(manifest_bytes)
            metadata = json.loads(bundle.read(_ARCHIVE_METADATA))
            if not isinstance(manifest, dict) or not isinstance(metadata, dict):
                raise BackupError("The backup manifest or metadata is malformed.")
            if type(manifest.get("schema_version")) is not int or manifest["schema_version"] != 1 or not isinstance(manifest.get("files"), list):
                raise BackupError("The backup manifest has an unsupported schema.")
            if not manifest["files"]:
                raise BackupError("Refusing an unexplained empty persistent-data inventory.")
            expected = {}
            for row in manifest["files"]:
                if not isinstance(row, dict) or set(row) != {"path", "sha256", "size_bytes"}:
                    raise BackupError("The backup manifest contains an invalid file record.")
                path = _safe_member(row["path"]).as_posix()
                if path in expected or type(row["size_bytes"]) is not int or row["size_bytes"] < 0:
                    raise BackupError("The backup manifest contains a duplicate or invalid file record.")
                if not isinstance(row["sha256"], str) or len(row["sha256"]) != 64 or any(c not in "0123456789abcdef" for c in row["sha256"]):
                    raise BackupError("The backup manifest contains an invalid checksum.")
                expected[path] = row
            payload_names = set(names) - {_MANIFEST, _ARCHIVE_METADATA}
            for name in payload_names:
                relative = Path(name)
                if _excluded(relative, is_dir=False) or any(_excluded(parent, is_dir=True) for parent in relative.parents if parent != Path(".")):
                    raise BackupError("The backup contains excluded sensitive or temporary data.")
            if payload_names != set(expected):
                raise BackupError("The archive contents do not match the backup manifest.")
            total_bytes = 0
            for name, row in expected.items():
                info = bundle.getinfo(name)
                total_bytes += info.file_size
                if info.file_size != row["size_bytes"]:
                    raise BackupError("A backed-up file has an unexpected size.")
                digest = hashlib.sha256()
                size = 0
                with bundle.open(info, "r") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                        size += len(chunk)
                if size != row["size_bytes"] or digest.hexdigest() != row["sha256"]:
                    raise BackupError("A backed-up file failed SHA-256 verification.")
            if total_bytes > _MAX_RESTORE_BYTES:
                raise BackupError("The backup exceeds the configured restore size limit.")
            if type(metadata.get("schema_version")) is not int or metadata["schema_version"] != 1:
                raise BackupError("The backup metadata has an unsupported schema.")
            if type(metadata.get("file_count")) is not int or metadata["file_count"] != len(expected):
                raise BackupError("Backup metadata and manifest file counts disagree.")
            return {
                "verified": True,
                "file_count": len(expected),
                "uncompressed_size_bytes": total_bytes,
                "archive_size_bytes": archive.stat().st_size,
                "archive_sha256": actual_archive_hash,
                "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
                "metadata": metadata,
            }
    except BackupError:
        raise
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, zipfile.BadZipFile, json.JSONDecodeError):
        raise BackupError("The backup is corrupted or incomplete and cannot be restored.") from None


def verify_backup(archive_path: str | Path) -> dict:
    """Verify a backup archive against its adjacent SHA-256 sidecar."""
    archive = Path(archive_path)
    sidecar = archive.with_name(archive.name + ".sha256")
    if sidecar.is_symlink() or sidecar.is_junction() or not sidecar.is_file():
        raise BackupError("The backup SHA-256 sidecar is missing or redirected.")
    try:
        digest = sidecar.read_text(encoding="ascii").strip().split()[0]
    except (OSError, UnicodeError, IndexError):
        raise BackupError("The backup SHA-256 sidecar is invalid.") from None
    if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
        raise BackupError("The backup SHA-256 sidecar is invalid.")
    return verify_archive(archive, expected_sha256=digest)


def restore_backup(archive_path: str | Path, destination: str | Path) -> dict:
    """Restore only into a new isolated directory; never merge or overwrite data."""
    if _railway_context():
        raise BackupError("Restore requires an isolated runtime without Railway service configuration.")
    target = Path(os.path.abspath(destination))
    # Never stage a restoration on the Railway live mount, even if the mount
    # is absent, or inside a differently configured application's live root.
    if any(_overlaps(target, root) for root in _protected_roots()):
        raise BackupError("Restore destination must be outside the live data directory.")
    archive = Path(archive_path)
    verification = verify_backup(archive)
    if target.exists() or target.is_symlink() or target.is_junction():
        raise BackupError("Restore destination already exists; choose a new empty path.")
    parent = target.parent
    for ancestor in (parent, *parent.parents):
        if ancestor.is_symlink() or ancestor.is_junction():
            raise BackupError("Restore parent directory must not be redirected.")
    try:
        parent.mkdir(parents=True, exist_ok=True)
        parent = parent.resolve(strict=True)
    except OSError:
        raise BackupError("Restore parent directory is unavailable or not writable.") from None
    target = parent / target.name
    if target.exists() or target.is_symlink() or target.is_junction():
        raise BackupError("Restore destination already exists; choose a new empty path.")
    try:
        staging = private_directory(parent / f".{target.name}.restore-{uuid4().hex}")
    except (OSError, ValueError):
        raise BackupError("Could not create an isolated restore staging directory.") from None
    if os.name == "posix":
        staging.chmod(0o700)
    copy_root = None
    try:
        copy_root = private_directory(parent / (".jobinja-restore-input-" + uuid4().hex))
        safe_archive = copy_root / "backup.zip"
        digest, _ = _copy_stable(archive, safe_archive)
        if digest != verification["archive_sha256"]:
            raise BackupError("The backup archive changed during restore.")
        verify_archive(safe_archive, expected_sha256=digest)
        with zipfile.ZipFile(safe_archive, "r") as bundle:
            for info in bundle.infolist():
                if info.filename in {_MANIFEST, _ARCHIVE_METADATA}:
                    continue
                relative = _safe_member(info.filename)
                output_path = staging.joinpath(*relative.parts)
                output_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                if output_path.exists() or output_path.is_symlink():
                    raise BackupError("The backup contains a conflicting restore path.")
                with bundle.open(info, "r") as incoming, output_path.open("xb") as outgoing:
                    for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
                        outgoing.write(chunk)
                    outgoing.flush()
                    os.fsync(outgoing.fileno())
                if os.name == "posix":
                    output_path.chmod(0o600)
        # Detect replacement of the archive between initial verification and extraction.
        if _sha256(archive) != verification["archive_sha256"]:
            raise BackupError("The backup archive changed during restore.")
        # verify the staged tree against the manifest before publishing it
        with zipfile.ZipFile(safe_archive, "r") as bundle:
            manifest = json.loads(bundle.read(_MANIFEST))
        for row in manifest["files"]:
            restored = staging.joinpath(*_safe_member(row["path"]).parts)
            if not restored.is_file() or restored.stat().st_size != row["size_bytes"] or _sha256(restored) != row["sha256"]:
                raise BackupError("The restored directory failed checksum verification.")
        if target.exists() or target.is_symlink() or target.is_junction():
            raise BackupError("Restore destination appeared during extraction; refusing to replace it.")
        _publish_directory(staging, target)
        _fsync_directory(parent)
        return verification | {"restore_destination": str(target), "restore_status": "verified"}
    except BackupError:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        shutil.rmtree(staging, ignore_errors=True)
        raise BackupError("Restore failed. The target directory was not published.") from None
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if copy_root is not None and copy_root.exists():
            shutil.rmtree(copy_root, ignore_errors=True)


# Standard CMS AuthEnvelopedData, AES-256-GCM. The small DER header reader
# enforces our envelope profile; OpenSSL performs all cryptographic operations.
_CMS_AUTH_ENVELOPE = bytes.fromhex("2a864886f70d0109100117")
_CMS_DATA = bytes.fromhex("2a864886f70d010701")
_AES256_GCM = bytes.fromhex("60864801650304012e")
_RSA_OAEP = bytes.fromhex("2a864886f70d010107")
_MGF1 = bytes.fromhex("2a864886f70d010108")
_SHA256 = bytes.fromhex("608648016503040201")
_MAX_CMS_BYTES = _MAX_RESTORE_BYTES + 1024 * 1024


def _require_authenticated_cms(path: Path) -> None:
    """Reject non-AEAD CMS (including CBC), short tags and trailing data before decryption."""
    try:
        size = path.stat().st_size
        if not 0 < size <= _MAX_CMS_BYTES:
            raise ValueError
        with path.open("rb") as stream:
            def tlv(tag: int, limit: int) -> int:
                if stream.read(1) != bytes([tag]):
                    raise ValueError
                encoded = stream.read(1)
                if not encoded:
                    raise ValueError
                length = encoded[0]
                if length >= 128:
                    count = length & 127
                    if not 1 <= count <= 8:
                        raise ValueError
                    raw = stream.read(count)
                    if len(raw) != count or raw[0] == 0:
                        raise ValueError
                    length = int.from_bytes(raw, "big")
                    if length < 128:
                        raise ValueError
                end = stream.tell() + length
                if end > limit:
                    raise ValueError
                return end

            def literal(tag: int, value: bytes, limit: int) -> None:
                end = tlv(tag, limit)
                if end - stream.tell() != len(value) or stream.read(len(value)) != value:
                    raise ValueError

            outer = tlv(0x30, size)
            if outer != size:
                raise ValueError
            literal(0x06, _CMS_AUTH_ENVELOPE, outer)
            wrapper = tlv(0xA0, outer)
            body = tlv(0x30, wrapper)
            if body != wrapper or wrapper != outer:
                raise ValueError
            literal(0x02, b"\x00", body)
            # Enforce the single RSA certificate recipient profile emitted by
            # our backup command, including both OAEP and MGF1 SHA-256. Merely
            # checking AES-GCM would also accept legacy RSA PKCS#1/SHA-1 wrapping.
            def sha256_algorithm(limit: int) -> None:
                end = tlv(0x30, limit)
                literal(0x06, _SHA256, end)
                if stream.tell() < end:
                    literal(0x05, b"", end)
                if stream.tell() != end:
                    raise ValueError

            recipients_end = tlv(0x31, body)
            recipient_end = tlv(0x30, recipients_end)
            literal(0x02, b"\x00", recipient_end)
            issuer_end = tlv(0x30, recipient_end)
            stream.seek(issuer_end)
            wrap_end = tlv(0x30, recipient_end)
            literal(0x06, _RSA_OAEP, wrap_end)
            oaep_end = tlv(0x30, wrap_end)
            hash_end = tlv(0xA0, oaep_end)
            sha256_algorithm(hash_end)
            if stream.tell() != hash_end:
                raise ValueError
            mask_end = tlv(0xA1, oaep_end)
            mgf_end = tlv(0x30, mask_end)
            literal(0x06, _MGF1, mgf_end)
            sha256_algorithm(mgf_end)
            if not stream.tell() == mgf_end == mask_end == oaep_end == wrap_end:
                raise ValueError
            wrapped_key_end = tlv(0x04, recipient_end)
            if wrapped_key_end <= stream.tell() or wrapped_key_end != recipient_end or recipient_end != recipients_end:
                raise ValueError
            stream.seek(wrapped_key_end)
            content_end = tlv(0x30, body)
            literal(0x06, _CMS_DATA, content_end)
            algorithm_end = tlv(0x30, content_end)
            literal(0x06, _AES256_GCM, algorithm_end)
            parameters_end = tlv(0x30, algorithm_end)
            nonce_end = tlv(0x04, parameters_end)
            if nonce_end - stream.tell() != 12:
                raise ValueError
            stream.seek(nonce_end)
            literal(0x02, b"\x10", parameters_end)
            if stream.tell() != algorithm_end or parameters_end != algorithm_end:
                raise ValueError
            cipher_end = tlv(0x80, content_end)
            if cipher_end != content_end:
                raise ValueError
            stream.seek(cipher_end)
            tag_end = tlv(0x04, body)
            if tag_end - stream.tell() != 16 or tag_end != body:
                raise ValueError
    except (OSError, ValueError, OverflowError):
        raise BackupError("Encrypted backup is not a supported authenticated AES-256-GCM CMS envelope.") from None


def _cms_command(args: list[str], *, passphrase: str | None = None) -> None:
    executable = shutil.which("openssl")
    if not executable:
        raise BackupError("OpenSSL 3 with CMS support is required for encrypted recovery.")
    try:
        result = subprocess.run([executable, "cms", *args], input=(passphrase + "\n").encode() if passphrase is not None else b"",
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    except (OSError, ValueError):
        raise BackupError("OpenSSL could not run the encrypted recovery operation.") from None
    if result.returncode:
        raise BackupError("Encrypted recovery operation failed; check the recipient, key, envelope and available storage.")


def _private_scratch(path: str | Path) -> Path:
    root = _unredirected(path)
    try:
        return private_directory(root, create=False)
    except (ValueError, OSError):
        raise BackupError("Encrypted recovery requires an existing owner-only private directory.") from None


def _private_file(path: Path) -> None:
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)):
        pass


def _recipient_fingerprint(certificate: Path) -> str:
    """Check public certificate validity and return its canonical SHA-256 fingerprint."""
    executable = shutil.which("openssl")
    if not executable:
        raise BackupError("OpenSSL 3 with CMS support is required for encrypted recovery.")
    try:
        result = subprocess.run([executable, "x509", "-in", str(certificate), "-noout",
                                 "-dates", "-fingerprint", "-sha256"], capture_output=True,
                                check=True, timeout=10, text=True)
        fields = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        now = datetime.now(UTC).timestamp()
        if not ssl.cert_time_to_seconds(fields["notBefore"]) <= now < ssl.cert_time_to_seconds(fields["notAfter"]):
            raise ValueError
        fingerprint = next(value for name, value in fields.items() if name.lower() == "sha256 fingerprint")
        digest = fingerprint.replace(":", "").lower()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError
        return digest
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError):
        raise BackupError("The public recovery certificate is invalid or outside its validity interval.") from None


def create_encrypted_backup(data_dir: str | Path, destination: str | Path, recipient_certificate: str | Path,
                            scratch_dir: str | Path, *, expected_inventory_sha256: str | None = None,
                            lock_profile="current", expected_recipient_sha256: str | None = None) -> dict:
    """Create a verified snapshot locally; publish only recipient-encrypted CMS bytes.

    This is not a recovery acceptance: the offline key holder must independently
    retrieve, authenticate and restore the ciphertext before relying on it.
    """
    source, target, scratch = _unredirected(data_dir), _unredirected(destination), _unredirected(scratch_dir)
    live = _require_live_source(source, expected_inventory_sha256 is not None)
    _check_destination(target, source=source, live=live)
    _check_destination(scratch, source=source, live=live)
    scratch = _private_scratch(scratch)
    certificate = _unredirected(recipient_certificate)
    if not certificate.is_file() or any(_overlaps(a, b) for a, b in ((source, target), (source, scratch), (target, scratch))):
        raise BackupError("Keep source, private scratch and encrypted destination separate; supply a recipient certificate.")
    fingerprint = _recipient_fingerprint(certificate)
    if expected_inventory_sha256 is not None and not expected_recipient_sha256:
        raise BackupError("A reviewed production inventory requires an approved recipient certificate fingerprint.")
    if expected_recipient_sha256 is not None and expected_recipient_sha256.replace(":", "").lower() != fingerprint:
        raise BackupError("Public recovery certificate fingerprint does not match the approved recipient.")
    try:
        private_directory(target)
        with tempfile.TemporaryDirectory(prefix=".jobinja-plaintext-", dir=scratch) as temporary:
            # Canonicalize the public certificate in private scratch and confirm
            # the fingerprint again; OpenSSL must encrypt to these exact bytes.
            frozen_certificate = Path(temporary) / "recipient.crt"
            try:
                subprocess.run([shutil.which("openssl"), "x509", "-in", str(certificate),
                                "-out", str(frozen_certificate)], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=10)
            except (OSError, ValueError, subprocess.SubprocessError, TypeError):
                raise BackupError("Could not pin the approved public certificate.") from None
            if _recipient_fingerprint(frozen_certificate) != fingerprint:
                raise BackupError("Public recovery certificate changed during backup.")
            receipt = create_backup(source, Path(temporary) / "snapshot",
                                    expected_inventory_sha256=expected_inventory_sha256, lock_profile=lock_profile,
                                    _encrypted_staging=True)
            archive = Path(receipt["archive_path"])
            if shutil.disk_usage(target).free < archive.stat().st_size + 1024**2:
                raise BackupError("Insufficient ciphertext destination capacity.")
            staging = Path(tempfile.mkdtemp(prefix=".jobinja-encrypted-", dir=target))
            try:
                encrypted = staging / "backup.cms"
                _private_file(encrypted)
                _cms_command(["-encrypt", "-binary", "-aes-256-gcm", "-in", str(archive), "-outform", "DER",
                              "-out", str(encrypted), "-recip", str(frozen_certificate), "-keyopt", "rsa_padding_mode:oaep",
                              "-keyopt", "rsa_oaep_md:sha256", "-keyopt", "rsa_mgf1_md:sha256"])
                _require_authenticated_cms(encrypted)
                digest = _sha256(encrypted)
                with encrypted.open("r+b") as stream:
                    os.fsync(stream.fileno())
                result = {"ciphertext_sha256": digest, "ciphertext_size_bytes": encrypted.stat().st_size,
                          "encryption": "CMS AuthEnvelopedData AES-256-GCM / RSA-OAEP-SHA256",
                          "recovery_status": "requires_independent_restore",
                          "recipient_sha256": fingerprint,
                          "manifest_sha256": receipt["manifest_sha256"],
                          "archive_sha256": receipt["archive_sha256"],
                          "file_count": receipt["file_count"],
                          "uncompressed_size_bytes": receipt["uncompressed_size_bytes"],
                          "reviewed_inventory_sha256": receipt["reviewed_inventory_sha256"]}
                _fsync_directory(staging)
                final = target / ("jobinja-encrypted-" + uuid4().hex)
                _publish_directory(staging, final)
                _fsync_directory(target)
                return result | {"encrypted_archive_path": str(final / "backup.cms")}
            finally:
                if staging.exists():
                    shutil.rmtree(staging, ignore_errors=True)
    except BackupError:
        raise
    except (OSError, ValueError):
        raise BackupError("Encrypted backup could not be completed; check private storage and permissions.") from None


def restore_encrypted_backup(ciphertext: str | Path, destination: str | Path, recipient_certificate: str | Path,
                             private_key: str | Path, scratch_dir: str | Path, *, expected_sha256: str,
                             passphrase: str | None = None) -> dict:
    """Authenticate encrypted bytes and restore only to a new isolated directory."""
    if _railway_context():
        raise BackupError("Restore requires an isolated runtime without Railway service configuration.")
    encrypted, target, scratch = _unredirected(ciphertext), _unredirected(destination), _private_scratch(scratch_dir)
    certificate, key = _unredirected(recipient_certificate), _unredirected(private_key)
    if (not key.is_file() or not certificate.is_file() or key.is_relative_to(encrypted.parent)
            or key.is_relative_to(scratch) or key.is_relative_to(target)
            or (os.name == "posix" and (key.stat().st_mode & 0o077 or key.stat().st_uid != os.getuid()))):
        raise BackupError("Keep the owner-only recovery key separate from encrypted data, scratch and restore destination.")
    _private_scratch(key.parent)
    if _overlaps(scratch, target) or _overlaps(scratch, encrypted.parent):
        raise BackupError("Keep encrypted input, private scratch and restore destination separate.")
    if any(_overlaps(root, scratch) or _overlaps(target, root) for root in _protected_roots()):
        raise BackupError("Restore destination and scratch must be outside the live data directory.")
    if target.exists():
        raise BackupError("Restore destination already exists; choose a new empty path.")
    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64 or any(c not in "0123456789abcdef" for c in expected_sha256):
        raise BackupError("An independently retained encrypted archive SHA-256 is required.")
    try:
        if encrypted.stat().st_size > _MAX_CMS_BYTES:
            raise BackupError("Encrypted backup exceeds the supported size limit.")
        with tempfile.TemporaryDirectory(prefix=".jobinja-decrypt-", dir=scratch) as temporary:
            working = Path(temporary)
            sealed = working / "input.cms"
            digest, _ = _copy_stable(encrypted, sealed)
            if digest != expected_sha256:
                raise BackupError("Encrypted backup SHA-256 differs from the independently retained digest.")
            _require_authenticated_cms(sealed)
            archive = working / "backup.zip"
            _private_file(archive)
            args = ["-decrypt", "-binary", "-inform", "DER", "-in", str(sealed), "-out", str(archive),
                    "-recip", str(certificate), "-inkey", str(key)]
            if passphrase is not None:
                args += ["-passin", "stdin"]
            _cms_command(args, passphrase=passphrase)
            verified = verify_archive(archive)
            archive.with_name("backup.zip.sha256").write_text(verified["archive_sha256"] + "  backup.zip\n", encoding="ascii")
            result = restore_backup(archive, target)
            return result | {"ciphertext_sha256": digest, "encryption_authenticated": True}
    except BackupError:
        raise
    except (OSError, ValueError):
        raise BackupError("Encrypted restore failed; no unverified restore was published.") from None
