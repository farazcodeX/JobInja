#!/usr/bin/env python3
"""Validate a CPython 3.13 x86_64 wheelhouse and write/check its SHA-256 manifest.

The native pip resolver is the authority for dependency closure. For a cross-target
wheelhouse, pip download must have completed successfully first; this script checks
wheel metadata, direct pins, platform tags, duplicate versions, and file integrity.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from email.parser import Parser
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import zipfile

from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.specifiers import SpecifierSet
from pip._vendor.packaging.tags import compatible_tags, cpython_tags, sys_tags
from pip._vendor.packaging.utils import canonicalize_name, parse_wheel_filename
from pip._vendor.packaging.version import Version


def parse_requirement_files(paths: list[Path]) -> dict[str, list[str]]:
    direct: dict[str, list[str]] = {}
    visited: set[Path] = set()

    def visit(path: Path) -> None:
        path = path.resolve()
        if path in visited:
            return
        if not path.is_file():
            raise FileNotFoundError(f"Requirement file not found: {path}")
        visited.add(path)
        for number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            line = line.split(" #", 1)[0].strip()
            if line.startswith(("-r ", "--requirement ")):
                include = line.split(None, 1)[1].strip()
                visit(path.parent / include)
                continue
            if line.startswith(("--requirement=", "-r=")):
                include = line.split("=", 1)[1].strip()
                visit(path.parent / include)
                continue
            if line.startswith(("-", "--")):
                # Index/trusted-host/find-links options are handled by pip, not package metadata.
                continue
            try:
                req = Requirement(line)
            except Exception as exc:
                raise ValueError(f"{path}:{number}: unsupported requirement line {line!r}: {exc}") from exc
            direct.setdefault(canonicalize_name(req.name), []).append(str(req))
    for item in paths:
        visit(item)
    return direct


def target_tags(target: str):
    if target == "native":
        return set(sys_tags())
    if target == "linux-x86_64":
        platforms = [
            "manylinux_2_28_x86_64",
            "manylinux_2_17_x86_64",
            "manylinux2014_x86_64",
        ]
    elif target == "windows-x86_64":
        platforms = ["win_amd64"]
    else:
        raise ValueError(f"Unsupported target platform: {target}")
    tags = set(cpython_tags((3, 13), abis=["cp313", "abi3"], platforms=platforms))
    tags.update(compatible_tags((3, 13), interpreter="cp313", platforms=platforms))
    return tags


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_wheel(path: Path, allowed_tags: set, target: str) -> dict:
    name, version, build, tags = parse_wheel_filename(path.name)
    with zipfile.ZipFile(path) as archive:
        bad_member = archive.testzip()
        if bad_member:
            raise ValueError(f"Corrupt ZIP member {bad_member!r}")
        metadata_files = [n for n in archive.namelist() if re.fullmatch(r"[^/]+\.dist-info/METADATA", n)]
        if len(metadata_files) != 1:
            raise ValueError("Expected exactly one .dist-info/METADATA")
        metadata_text = archive.read(metadata_files[0]).decode("utf-8", errors="strict")
        metadata = Parser().parsestr(metadata_text)
        if canonicalize_name(metadata.get("Name", "")) != canonicalize_name(str(name)):
            raise ValueError("Wheel filename and METADATA Name disagree")
        if Version(metadata.get("Version", "0")) != version:
            raise ValueError("Wheel filename and METADATA Version disagree")
        requires_python = metadata.get("Requires-Python")
        if requires_python and not SpecifierSet(requires_python).contains(Version("3.13.0"), prereleases=True):
            raise ValueError(f"Requires-Python {requires_python!r} excludes Python 3.13")
        incompatible = sorted(str(tag) for tag in tags if tag not in allowed_tags)
        if not (tags & allowed_tags):
            raise ValueError(
                f"No compatible {target} / CPython 3.13 wheel tag; wheel tags: "
                + ", ".join(sorted(map(str, tags))[:12])
            )
        return {
            "name": str(name),
            "normalized_name": canonicalize_name(str(name)),
            "version": str(version),
            "filename": path.name,
            "sha256": sha256_file(path),
            "size_bytes": path.stat().st_size,
            "wheel_tags": sorted(map(str, tags)),
            "requires_python": requires_python,
            "requires_dist": metadata.get_all("Requires-Dist", []),
            "compatible_tag_count": len(tags & allowed_tags),
        }


def verify_direct_requirements(direct: dict[str, list[str]], packages: dict[str, dict]) -> list[str]:
    errors = []
    for normalized, declarations in sorted(direct.items()):
        package = packages.get(normalized)
        if package is None:
            errors.append(f"Direct requirement missing from wheelhouse: {normalized} ({'; '.join(declarations)})")
            continue
        for declaration in declarations:
            req = Requirement(declaration)
            if req.specifier and not req.specifier.contains(Version(package["version"]), prereleases=True):
                errors.append(
                    f"Direct pin mismatch for {normalized}: wheel {package['version']} does not satisfy {req.specifier}"
                )
    return errors


def run_native_resolver(requirement_paths: list[Path], wheelhouse: Path) -> tuple[bool, str, dict | None]:
    if not requirement_paths:
        return False, "No requirement files supplied for dependency resolution.", None
    with tempfile.TemporaryDirectory(prefix="jobinja-wheelhouse-") as temp:
        report = Path(temp) / "pip-resolution-report.json"
        command = [
            sys.executable, "-m", "pip", "install",
            "--dry-run", "--ignore-installed",
            "--no-index", "--only-binary=:all:",
            "--find-links", str(wheelhouse),
            "--report", str(report),
        ]
        for req in requirement_paths:
            command.extend(["-r", str(req.resolve())])
        completed = subprocess.run(command, capture_output=True, text=True)
        output = (completed.stdout + "\n" + completed.stderr).strip()
        if completed.returncode != 0:
            return False, output, None
        parsed = json.loads(report.read_text(encoding="utf-8")) if report.exists() else None
        return True, output, parsed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelhouse", required=True, type=Path)
    parser.add_argument("--requirements", action="append", required=True, type=Path)
    parser.add_argument("--target-platform", choices=["native", "linux-x86_64", "windows-x86_64"], default="native")
    parser.add_argument("--write-manifest", action="store_true")
    parser.add_argument("--verify-manifest", action="store_true")
    parser.add_argument("--resolve", action="store_true", help="Run pip's offline dry-run resolver (native target only).")
    parser.add_argument("--manifest-name", default="manifest.json")
    args = parser.parse_args()

    wheelhouse = args.wheelhouse.resolve()
    errors: list[str] = []
    if not wheelhouse.is_dir():
        print(f"ERROR: wheelhouse directory does not exist: {wheelhouse}", file=sys.stderr)
        return 2
    try:
        direct = parse_requirement_files([p.resolve() for p in args.requirements])
        allowed = target_tags(args.target_platform)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    wheel_paths = sorted(wheelhouse.glob("*.whl"))
    if not wheel_paths:
        errors.append("No .whl files found; wheelhouse is empty.")
    packages: dict[str, dict] = {}
    for wheel in wheel_paths:
        try:
            item = inspect_wheel(wheel, allowed, args.target_platform)
            key = item["normalized_name"]
            if key in packages:
                old = packages[key]
                if old["version"] != item["version"]:
                    errors.append(f"Conflicting versions for {key}: {old['version']} and {item['version']}")
                else:
                    errors.append(f"Duplicate distribution wheel for {key}=={item['version']}")
            else:
                item["dependency_class"] = "direct" if key in direct else "transitive-or-extra"
                packages[key] = item
        except Exception as exc:
            errors.append(f"{wheel.name}: {type(exc).__name__}: {exc}")

    errors.extend(verify_direct_requirements(direct, packages))
    resolver_report = None
    resolver_output = "Not run (cross-target metadata validation only)."
    resolver_passed = None
    if args.resolve:
        if args.target_platform != "native":
            errors.append("--resolve requires --target-platform native.")
        else:
            resolver_passed, resolver_output, resolver_report = run_native_resolver(
                [p.resolve() for p in args.requirements], wheelhouse
            )
            if not resolver_passed:
                errors.append("pip offline dependency resolver failed; see resolver_output in manifest.")

    manifest = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "target_platform": args.target_platform,
        "python": "CPython 3.13",
        "architecture": "x86_64",
        "wheelhouse": str(wheelhouse),
        "requirement_files": [str(p.resolve()) for p in args.requirements],
        "direct_requirements": {k: v for k, v in sorted(direct.items())},
        "packages": [packages[k] for k in sorted(packages)],
        "package_count": len(packages),
        "resolver": {
            "method": "pip install --dry-run --ignore-installed --no-index --only-binary=:all:",
            "executed": bool(args.resolve),
            "passed": resolver_passed,
            "resolved_distribution_count": len(resolver_report.get("install", [])) if resolver_report else None,
            "output": resolver_output[-12000:],
        },
        "metadata_validated": not errors,
        "dependency_closure_verified": bool(args.resolve and resolver_passed is True),
        "errors": errors,
        # A metadata-only cross-target inspection is not a complete wheelhouse.
        # Completion requires pip's native, offline dependency resolver to pass.
        "complete": not errors and args.resolve and resolver_passed is True,
    }

    manifest_path = wheelhouse / args.manifest_name
    if args.write_manifest:
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.verify_manifest:
        if not manifest_path.is_file():
            errors.append(f"Manifest not found: {manifest_path}")
        else:
            try:
                expected = json.loads(manifest_path.read_text(encoding="utf-8"))
                expected_hashes = {p["filename"]: p["sha256"] for p in expected.get("packages", [])}
                actual_hashes = {p["filename"]: p["sha256"] for p in manifest["packages"]}
                if expected_hashes != actual_hashes:
                    errors.append("Manifest file set or SHA-256 values do not match the wheelhouse.")
            except Exception as exc:
                errors.append(f"Cannot verify manifest: {type(exc).__name__}: {exc}")
    if errors:
        print("WHEELHOUSE VALIDATION: FAILED", file=sys.stderr)
        for error in errors:
            print(f" - {error}", file=sys.stderr)
        if args.write_manifest:
            manifest["errors"] = errors
            manifest["metadata_validated"] = False
            manifest["dependency_closure_verified"] = False
            manifest["complete"] = False
            manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return 1
    if args.resolve:
        print(f"WHEELHOUSE VALIDATION: PASSED ({len(packages)} unique wheels; target={args.target_platform})")
        print(f"Offline dependency closure: PASSED ({manifest['resolver']['resolved_distribution_count']} distributions)")
    else:
        print(f"WHEELHOUSE METADATA VALIDATION: PASSED ({len(packages)} unique wheels; target={args.target_platform})")
        print("Offline dependency closure: NOT VERIFIED (run with --target-platform native --resolve).")
    print(f"Manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
