from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import zipfile

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "verify_wheelhouse.py"
SPEC = importlib.util.spec_from_file_location("verify_wheelhouse", MODULE_PATH)
verify_wheelhouse = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(verify_wheelhouse)


def make_wheel(directory: Path, filename: str, name: str, version: str, requires_python: str = ">=3.9") -> Path:
    path = directory / filename
    dist_info = f"{name.replace('-', '_')}-{version}.dist-info"
    metadata = (
        "Metadata-Version: 2.3\n"
        f"Name: {name}\n"
        f"Version: {version}\n"
        f"Requires-Python: {requires_python}\n"
        "\n"
        "Synthetic metadata fixture for verifier unit tests.\n"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"{dist_info}/METADATA", metadata)
    return path


def test_nested_requirement_files_resolve_to_direct_pins(tmp_path: Path):
    (tmp_path / "requirements.txt").write_text("Flask==3.1.3\nWerkzeug==3.1.9\n", encoding="utf-8")
    (tmp_path / "requirements-dev.txt").write_text("-r requirements.txt\npytest==9.2.0\n", encoding="utf-8")
    (tmp_path / "requirements-verification.txt").write_text(
        "-r requirements-dev.txt\ncoverage==7.18.0\n", encoding="utf-8"
    )
    parsed = verify_wheelhouse.parse_requirement_files([tmp_path / "requirements-verification.txt"])
    assert set(parsed) == {"flask", "werkzeug", "pytest", "coverage"}


def test_python_313_target_tags_accept_universal_wheels():
    linux = verify_wheelhouse.target_tags("linux-x86_64")
    windows = verify_wheelhouse.target_tags("windows-x86_64")
    assert any(str(tag) == "py3-none-any" for tag in linux)
    assert any(str(tag) == "py3-none-any" for tag in windows)
    assert any(tag.platform == "win_amd64" for tag in windows)
    assert any("manylinux" in tag.platform for tag in linux)


def test_wheel_metadata_and_sha256_are_inspected(tmp_path: Path):
    wheel = make_wheel(tmp_path, "flask-3.1.3-py3-none-any.whl", "Flask", "3.1.3")
    result = verify_wheelhouse.inspect_wheel(
        wheel, verify_wheelhouse.target_tags("linux-x86_64"), "linux-x86_64"
    )
    assert result["normalized_name"] == "flask"
    assert result["version"] == "3.1.3"
    assert len(result["sha256"]) == 64
    assert "py3-none-any" in result["wheel_tags"]


def test_wheel_metadata_rejects_python_version_exclusion(tmp_path: Path):
    wheel = make_wheel(
        tmp_path, "oldlib-1.0-py3-none-any.whl", "oldlib", "1.0", "<3.13"
    )
    try:
        verify_wheelhouse.inspect_wheel(
            wheel, verify_wheelhouse.target_tags("windows-x86_64"), "windows-x86_64"
        )
    except ValueError as exc:
        assert "excludes Python 3.13" in str(exc)
    else:
        raise AssertionError("Expected Python-version incompatibility to be rejected")


def test_direct_requirement_pin_mismatch_is_reported():
    direct = {"flask": ["Flask==3.1.3"]}
    packages = {"flask": {"version": "3.1.2"}}
    errors = verify_wheelhouse.verify_direct_requirements(direct, packages)
    assert any("does not satisfy" in error for error in errors)


def test_windows_wheel_is_rejected_for_linux_target(tmp_path: Path):
    wheel = make_wheel(
        tmp_path, "flask-3.1.3-cp313-cp313-win_amd64.whl", "Flask", "3.1.3"
    )
    try:
        verify_wheelhouse.inspect_wheel(
            wheel, verify_wheelhouse.target_tags("linux-x86_64"), "linux-x86_64"
        )
    except ValueError as exc:
        assert "No compatible" in str(exc)
    else:
        raise AssertionError("Windows-only wheel must not pass Linux validation")


def test_metadata_only_manifest_does_not_claim_dependency_closure(tmp_path: Path, monkeypatch):
    wheelhouse = tmp_path / "wheels"
    wheelhouse.mkdir()
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("Flask==3.1.3\n", encoding="utf-8")
    make_wheel(wheelhouse, "flask-3.1.3-py3-none-any.whl", "Flask", "3.1.3")
    monkeypatch.setattr(sys, "argv", [
        "verify_wheelhouse.py", "--wheelhouse", str(wheelhouse),
        "--requirements", str(requirements), "--target-platform", "native",
        "--write-manifest",
    ])

    assert verify_wheelhouse.main() == 0
    manifest = json.loads((wheelhouse / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["metadata_validated"] is True
    assert manifest["dependency_closure_verified"] is False
    assert manifest["complete"] is False
