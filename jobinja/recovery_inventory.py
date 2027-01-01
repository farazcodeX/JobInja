"""Read-only, metadata-only production recovery preflight.

This module can be streamed to Python in a legacy Linux container. It never
reads persistent payload contents, creates files or opens writer locks.
"""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

_MAX_ENTRIES = 100_000
_EXCLUDED_DIRS = {
    "__pycache__", ".pytest_cache", ".git", "tmp", "temp", "temporary",
    "logs", "log", "browser-state", "browser_state", "browser-profile",
    "browser_profile", "playwright", "sessions", "session", "cookies",
}
_EXCLUDED_NAME_PARTS = (
    ".env", "credential", "secret", "token", "browser-state", "browser_state",
    "browser-profile", "browser_profile", "playwright", "cookie", "session",
    "auth-state", "auth_state", "employer-contract", "employer_contract",
)
_EXCLUDED_SUFFIXES = {".tmp", ".part", ".crdownload", ".download", ".key", ".pem", ".p12", ".pfx", ".jks", ".kdbx"}


def _excluded(relative: Path, *, is_dir: bool) -> bool:
    parts = [part.casefold() for part in relative.parts]
    name = parts[-1] if parts else ""
    if is_dir and name in _EXCLUDED_DIRS:
        return True
    if name in {".env", ".env.local", ".env.production"} or name.startswith(".env."):
        return True
    if any(part == ".git" for part in parts):
        return True
    if any(token in name for token in _EXCLUDED_NAME_PARTS):
        return True
    if not is_dir and Path(name).suffix in _EXCLUDED_SUFFIXES:
        return True
    if not is_dir and name.endswith(".lock"):
        return True
    return False



def _configured_store_conflict(scan_name: str, workflow_name: str) -> bool:
    """Configured authoritative stores must never match privacy exclusions."""
    return any(_excluded(Path(name), is_dir=False) for name in (scan_name, workflow_name))


def inventory_digest(root: Path, inventory: dict, *, scan_name="scans.json",
                     workflow_name="workflow.json", approval: Path | None = None) -> str:
    """Bind selected metadata to the root and effective persistent-store layout."""
    info = root.stat(follow_symlinks=False)
    h = hashlib.sha256()
    h.update(json.dumps([info.st_dev, info.st_ino, scan_name, workflow_name,
                         approval.as_posix() if approval is not None else None],
                        ensure_ascii=True).encode("ascii") + b"\n")
    for path in sorted(inventory, key=lambda p: p.relative_to(root).as_posix()):
        row = [path.relative_to(root).as_posix(), *inventory[path]]
        h.update(json.dumps(row, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n")
    return h.hexdigest()


def _category(relative: Path, scan_name: str, workflow_name: str, approval: Path | None) -> str:
    if relative == approval:
        return "approval_registry"
    if len(relative.parts) == 1:
        return {
            "applications.json": "applications", "applications.json.v1.bak": "legacy_applications",
            scan_name: "scans", workflow_name: "workflow", "jobs.json": "jobs",
            "rubric-revisions.json": "rubric_revisions", "report.xlsx": "excel",
            "applications.csv": "csv", "cvs.csv": "csv", "cv.csv": "csv",
            "gemini-evaluation-cache.sqlite3": "evaluation_cache",
            "gemini-evaluation-cache.sqlite3-wal": "evaluation_cache_auxiliary",
            "gemini-evaluation-cache.sqlite3-shm": "evaluation_cache_auxiliary",
            "gemini-evaluation-cache.sqlite3-journal": "evaluation_cache_auxiliary",
        }.get(relative.name, "other")
    if relative.parts[0] == "resumes":
        return {".pdf": "original_pdf", ".docx": "original_docx"}.get(relative.suffix.casefold(), "other_resume")
    return "other"


def _metadata(info: os.stat_result) -> tuple:
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def inspect_inventory(root: Path, *, scan_name="scans.json", workflow_name="workflow.json",
                      approval: Path | None = None) -> dict:
    """Count all regular entries including exclusions; do not emit names or hashes of contents."""
    root = Path(root)
    result = {"complete": False, "selected_file_count": 0, "selected_bytes": 0,
              "excluded_file_count": 0, "excluded_bytes": 0, "allocated_bytes": 0,
              "regular_file_count": 0, "directory_count": 0, "changed_entries": 0,
              "unsafe_entries": 0, "metadata_errors": 0, "categories": {},
              "inventory_sha256": None, "selected_inventory_sha256": None, "directories": {"other": 0, "excluded": 0, "resume_tree": 0}, "file_types": {},
              "expected": {},
              "configured_store_conflict": _configured_store_conflict(scan_name, workflow_name)}
    inventory = {}
    observed = {}
    seen = 0
    allocated = 0
    try:
        if not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir():
            raise OSError
        root_info = root.stat(follow_symlinks=False)
        device = root_info.st_dev
        observed[root] = _metadata(root_info)
        result["directory_count"] = 1  # Includes the inspected root.
        allocated = getattr(root_info, "st_blocks", 0) * 512
        def fail(_error):
            result["metadata_errors"] += 1
        for current, dirs, files in os.walk(root, topdown=True, followlinks=False, onerror=fail):
            current_path = Path(current)
            # Refuse to inspect entries of a directory whose identity changed
            # after it was enumerated. The final pass also checks exclusions.
            if (current_path.resolve(strict=True) != current_path
                    or _metadata(current_path.stat(follow_symlinks=False)) != observed.get(current_path)):
                result["changed_entries"] += 1
                dirs[:] = []
                continue
            for name in sorted(dirs + files):
                child = current_path / name
                rel = child.relative_to(root)
                seen += 1
                if seen > _MAX_ENTRIES:
                    raise OSError
                try:
                    info = child.stat(follow_symlinks=False)
                    if child.is_symlink() or child.is_junction() or info.st_dev != device:
                        result["unsafe_entries"] += 1
                        if name in dirs:
                            dirs.remove(name)
                        continue
                    observed[child] = _metadata(info)
                    allocated += getattr(info, "st_blocks", 0) * 512
                    if stat.S_ISDIR(info.st_mode):
                        result["directory_count"] += 1
                        if _excluded(rel, is_dir=True) or any(_excluded(parent, is_dir=True) for parent in rel.parents if parent != Path(".")):
                            result["directories"]["excluded"] += 1
                        elif rel.parts[0] == "resumes":
                            result["directories"]["resume_tree"] += 1
                        else:
                            result["directories"]["other"] += 1
                        continue
                    if stat.S_ISREG(info.st_mode):
                        result["regular_file_count"] += 1
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        result["unsafe_entries"] += 1
                        continue
                    excluded = _excluded(rel, is_dir=False) or any(
                        _excluded(parent, is_dir=True) for parent in rel.parents if parent != Path("."))
                    if excluded:
                        result["excluded_file_count"] += 1
                        result["excluded_bytes"] += info.st_size
                        continue
                    suffix = rel.suffix.casefold()
                    kind = suffix[1:] if suffix in {".pdf", ".docx", ".json", ".xlsx", ".csv", ".bak", ".sqlite3"} else "other"
                    result["file_types"][kind] = result["file_types"].get(kind, 0) + 1
                    cat = _category(rel, scan_name, workflow_name, approval)
                    counts = result["categories"].setdefault(cat, {"files": 0, "bytes": 0})
                    counts["files"] += 1
                    counts["bytes"] += info.st_size
                    inventory[child] = _metadata(info)
                except OSError:
                    result["metadata_errors"] += 1
                    if name in dirs:
                        dirs.remove(name)
        # A read-only walk is not a transactional snapshot. Detect ordinary
        # concurrent changes to the root, directories and selected/excluded
        # files; publish no approval digest if the observation changed.
        for path, before in observed.items():
            try:
                if path.resolve(strict=True) != path or _metadata(path.stat(follow_symlinks=False)) != before:
                    result["changed_entries"] += 1
            except OSError:
                result["metadata_errors"] += 1
        result["selected_file_count"] = len(inventory)
        result["selected_bytes"] = sum(row[2] for row in inventory.values())
        result["allocated_bytes"] = allocated if os.name == "posix" else None
        result["directories"]["resumes"] = (root / "resumes").is_dir() and not (root / "resumes").is_symlink()
        result["expected"] = {
            "applications": root / "applications.json" in inventory and inventory[root / "applications.json"][2] > 0,
            "scans": root / scan_name in inventory, "workflow": root / workflow_name in inventory,
            "jobs": root / "jobs.json" in inventory, "rubric_revisions": root / "rubric-revisions.json" in inventory,
            "excel": root / "report.xlsx" in inventory,
            "approval_registry": None if approval is None else root / approval in inventory,
        }
        result["complete"] = not (result["metadata_errors"] or result["unsafe_entries"] or result["changed_entries"]
                                  or result["configured_store_conflict"])
        if result["complete"] and result["expected"]["applications"]:
            # The approval binds every observed entry, not only the payload.
            # Keep a separate selected-file digest for the snapshot comparison.
            result["inventory_sha256"] = inventory_digest(root, observed, scan_name=scan_name,
                                                          workflow_name=workflow_name, approval=approval)
            result["selected_inventory_sha256"] = inventory_digest(root, inventory, scan_name=scan_name,
                                                                   workflow_name=workflow_name, approval=approval)
    except (OSError, ValueError, RuntimeError):
        result["metadata_errors"] += 1
        result["complete"] = False
        result["inventory_sha256"] = None
        result["selected_inventory_sha256"] = None
    return result


def _mount_for(path: Path, mounts: list[tuple[str, Path]]) -> tuple[str, Path] | None:
    matching = [(identifier, target) for identifier, target in mounts if path.is_relative_to(target)]
    if not matching:
        return None
    depth = max(len(target.parts) for _, target in matching)
    deepest = [entry for entry in matching if len(entry[1].parts) == depth]
    # Stacked mounts at the same path are ambiguous in mountinfo alone.
    return deepest[0] if len(deepest) == 1 else None


def _mounts(proc: Path) -> list[tuple[str, Path]]:
    def unescape(value):
        return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match.group(1), 8)), value)
    entries = []
    for line in (proc / "mountinfo").read_text(encoding="utf-8").splitlines():
        fields = line.split()
        entries.append((fields[0], Path(unescape(fields[4]))))
    return entries


def inspect_runtime(pid: int, expected_mount: Path = Path("/data")) -> dict:
    """Read only the allowlisted process settings; never emit its environment/cmdline."""
    result = {"timestamp_utc": datetime.now(UTC).isoformat(), "status": "UNVERIFIED",
              "runtime_revision_metadata": None, "runtime_source_sha256": {},
              "mount_matches": False, "runtime_entrypoint_confirmed": False, "inventory": None,
              "backup_readiness": "NOT_ESTABLISHED"}
    try:
        if not sys.platform.startswith("linux") or pid <= 0:
            raise OSError
        proc = Path("/proc") / str(pid)
        if (not os.path.samestat((proc / "ns/mnt").stat(), Path("/proc/self/ns/mnt").stat())
                or not os.path.samestat((proc / "root").stat(), Path("/").stat())):
            raise OSError
        # PID selection is an operator check, not a cryptographic source claim.
        # Compare the exact target in an actual Gunicorn argv or process title.
        args = (proc / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
        target = b"jobinja.api:create_app()"
        executable = args[0].rsplit(b"/", 1)[-1]
        title = args[0].rstrip()
        result["runtime_entrypoint_confirmed"] = (
            target in args[1:] and (executable == b"gunicorn" or
                                    (executable.startswith(b"python") and
                                     (args[1:3] == [b"-m", b"gunicorn"] or
                                      args[1].rsplit(b"/", 1)[-1] == b"gunicorn")))
        ) or title in (b"gunicorn: worker [" + target + b"]", b"gunicorn: master [" + target + b"]")
        if not result["runtime_entrypoint_confirmed"]:
            raise OSError
        wanted = {b"JOBINJA_DATA_DIR", b"RAILWAY_GIT_COMMIT_SHA", b"JOBINJA_SCAN_STORE_NAME",
                  b"JOBINJA_WORKFLOW_STORE_NAME", b"JOBINJA_RUBRIC_APPROVALS"}
        settings = {}
        for field in (proc / "environ").read_bytes().split(b"\0"):
            name, sep, value = field.partition(b"=")
            if sep and name in wanted:
                settings[name.decode("ascii")] = os.fsdecode(value)
        configured = Path(settings.get("JOBINJA_DATA_DIR", ""))
        if not configured.is_absolute() or configured.resolve(strict=True) != configured:
            raise OSError
        mounts = _mounts(proc)
        actual = _mount_for(configured, mounts)
        expected = _mount_for(expected_mount, mounts)
        result["mount_matches"] = bool(actual and expected and actual == expected and expected[1] == expected_mount
                                        and configured.stat().st_dev == expected_mount.stat().st_dev
                                        and not any(target != expected_mount and target.is_relative_to(configured)
                                                    for _, target in mounts))
        revision = settings.get("RAILWAY_GIT_COMMIT_SHA", "")
        if re.fullmatch(r"[a-fA-F0-9]{40}", revision) and revision != "0"*40:
            result["runtime_revision_metadata"] = revision.lower()
        # Hash only fixed application source files, never environment, data or documents.
        cwd = (proc / "cwd").resolve(strict=True)
        for name in ("jobinja/api.py", "jobinja/storage.py", "jobinja/scans.py", "deploy/start-flask.sh", "jobinja/provenance.py"):
            path = cwd / name
            if path.is_relative_to(configured) or (expected_mount != Path("/") and path.is_relative_to(expected_mount)):
                continue
            if path.is_file() and not path.is_symlink() and path.resolve() == path:
                before = path.stat(follow_symlinks=False)
                if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > 2 * 1024**2:
                    continue
                with open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW)) as stream:
                    if _metadata(os.fstat(stream.fileno())) != _metadata(before):
                        raise OSError
                    content = stream.read(2 * 1024**2 + 1)
                    if len(content) != before.st_size:
                        raise OSError
                    digest = hashlib.sha256(content).hexdigest()
                    if _metadata(path.stat(follow_symlinks=False)) != _metadata(before):
                        raise OSError
                    result["runtime_source_sha256"][name] = digest
        scan_name = settings.get("JOBINJA_SCAN_STORE_NAME", "scans.json")
        workflow_name = settings.get("JOBINJA_WORKFLOW_STORE_NAME", "workflow.json")
        if any(Path(name).name != name or not name.endswith(".json") or "\\" in name
               for name in (scan_name, workflow_name)):
            raise OSError
        reserved = {"applications.json", "jobs.json", "rubric-revisions.json", "demo-applications.json",
                    "demo-jobs.json", "demo-scans.json", "demo-workflow.json"}
        if scan_name.casefold() == workflow_name.casefold() or any(
                name.casefold() in reserved for name in (scan_name, workflow_name)):
            raise OSError
        approval = settings.get("JOBINJA_RUBRIC_APPROVALS")
        approval_path = (cwd / approval) if approval else None
        if approval_path and approval_path.resolve(strict=False) != approval_path:
            # Do not silently normalize a redirected or ambiguous registry.
            raise OSError
        if approval_path and not approval_path.is_relative_to(configured):
            result["external_approval_registry"] = True
        else:
            result["external_approval_registry"] = False
        result["data_root_relation"] = "mount_root" if configured == expected_mount else "mount_subdirectory" if configured.is_relative_to(expected_mount) else "outside_mount"
        result["effective_data_root"] = str(configured)  # PRIVATE operator evidence, never GitHub.
        usage = os.statvfs(configured)
        result["filesystem"] = {"total_bytes": usage.f_blocks * usage.f_frsize, "free_bytes": usage.f_bavail * usage.f_frsize,
                                "used_bytes": (usage.f_blocks - usage.f_bfree) * usage.f_frsize}
        # Do not crawl a misconfigured, ephemeral or potentially unrelated root.
        if not result["mount_matches"]:
            return result
        # Process-local evidence for deleted-but-open files on the data device.
        # This is not a host-wide scan; no descriptor targets are disclosed.
        deleted = {"files": 0, "bytes": 0, "metadata_errors": 0}
        seen_deleted = set()
        for fd in (proc / "fd").iterdir():
            try:
                info = fd.stat()
                key = (info.st_dev, info.st_ino)
                if (stat.S_ISREG(info.st_mode) and info.st_nlink == 0
                        and info.st_dev == configured.stat().st_dev and key not in seen_deleted):
                    seen_deleted.add(key)
                    deleted["files"] += 1
                    deleted["bytes"] += info.st_size
            except OSError:
                deleted["metadata_errors"] += 1
        result["process_deleted_open_files"] = deleted
        result["inventory"] = inspect_inventory(configured, scan_name=scan_name, workflow_name=workflow_name,
            approval=approval_path.relative_to(configured) if approval_path and approval_path.is_relative_to(configured) else None)
        # Existing lock paths only. No acquisition and no creation at preflight.
        def existing_lock(name):
            path = configured / name
            try:
                info = path.stat(follow_symlinks=False)
                return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not path.is_junction()
            except OSError:
                return False
        result["lock_presence"] = {"applications": existing_lock("applications.json.lock"),
            "scans": existing_lock(Path(scan_name).with_suffix(".lock")),
            "workflow": existing_lock(workflow_name + ".lock"),
            "jobs": existing_lock("jobs.json.lock")}
        if (_mounts(proc) != mounts or not os.path.samestat((proc / "ns/mnt").stat(), Path("/proc/self/ns/mnt").stat())
                or not os.path.samestat((proc / "root").stat(), Path("/").stat())):
            result["mount_matches"] = False
            result["inventory"]["complete"] = False
            result["inventory"]["inventory_sha256"] = None
            result["inventory"]["selected_inventory_sha256"] = None
        if (result["mount_matches"] and result["inventory"]["inventory_sha256"]
                and not result["external_approval_registry"]
                and result["inventory"]["expected"]["approval_registry"] is not False):
            result["status"] = "PREFLIGHT_METADATA_COMPLETE"
    except (OSError, ValueError, RuntimeError, IndexError):
        pass
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", required=True, type=int, help="Verified Gunicorn worker PID in the same container")
    args = parser.parse_args()
    print(json.dumps(inspect_runtime(args.pid), sort_keys=True))


if __name__ == "__main__":
    main()
