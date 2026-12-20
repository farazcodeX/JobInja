"""Validate the exact pinned packages required by the local Demo Mode runtime."""

from __future__ import annotations

import argparse
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import re
import sys

IMPORT_NAMES = {
    "lxml": "lxml.etree",
    "Flask": "flask",
    "Werkzeug": "werkzeug",
    "pydantic": "pydantic",
    "PyMuPDF": "pymupdf",
    "python-docx": "docx",
    "openpyxl": "openpyxl",
}


def pinned_requirements(path: Path) -> list[tuple[str, str]]:
    result = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)", line)
        if not match:
            raise ValueError(f"Unsupported Demo Mode requirement declaration: {line}")
        result.append(match.groups())
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quiet", action="store_true", help="Print only missing or mismatched packages.")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    requirements = pinned_requirements(root / "requirements-demo.txt")
    issues = []
    for distribution, expected in requirements:
        try:
            actual = version(distribution)
        except PackageNotFoundError:
            issues.append(f"{distribution}: missing (required {expected})")
            continue
        if actual != expected:
            issues.append(f"{distribution}: installed {actual}, required {expected}")
            continue
        import_name = IMPORT_NAMES.get(distribution)
        if import_name:
            try:
                import_module(import_name)
            except Exception as error:
                issues.append(f"{distribution}: version {actual} is installed but import failed ({type(error).__name__})")
    if issues:
        print("Demo Mode dependency validation failed:", file=sys.stderr)
        for issue in issues:
            print(f" - {issue}", file=sys.stderr)
        return 1
    if not args.quiet:
        print("Demo Mode dependencies match requirements-demo.txt:")
        for distribution, expected in requirements:
            print(f" - {distribution}=={expected}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
