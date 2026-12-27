import os
import stat

import pytest

from jobinja.private_directory import PrivateDirectoryError, private_directory


def test_private_directory_is_created_with_restricted_permissions(tmp_path):
    target = private_directory(tmp_path / "private")
    assert target.is_dir()
    if os.name == "posix":
        assert stat.S_IMODE(target.stat().st_mode) == 0o700


def test_private_directory_rejects_redirected_parent(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    redirected = tmp_path / "redirected"
    try:
        redirected.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation is unavailable on this platform.")
    with pytest.raises(PrivateDirectoryError, match="redirected path components"):
        private_directory(redirected / "employer")
    assert list(outside.iterdir()) == []


def test_directory_writable_performs_a_temporary_write_probe(tmp_path, monkeypatch):
    from jobinja.private_directory import directory_writable

    target = private_directory(tmp_path / "writable")
    assert directory_writable(target)
    assert list(target.iterdir()) == []

    def denied(*args, **kwargs):
        raise PermissionError("synthetic read-only directory")

    monkeypatch.setattr("jobinja.private_directory.NamedTemporaryFile", denied)
    assert not directory_writable(target)
    assert list(target.iterdir()) == []


def test_private_directory_can_be_reopened_without_acl_changes(tmp_path):
    target = private_directory(tmp_path / "private دوباره")
    (target / "synthetic.txt").write_text("synthetic", encoding="utf-8")
    assert private_directory(target) == target
    assert (target / "synthetic.txt").read_text(encoding="utf-8") == "synthetic"


def test_existing_directory_with_broader_access_is_rejected_not_rewritten(tmp_path):
    import subprocess
    target = private_directory(tmp_path / "synthetic-broader")
    if os.name == "nt":
        subprocess.run(["icacls.exe", str(target), "/grant", "*S-1-1-0:(RX)"],
                       capture_output=True, check=True, timeout=15)
    else:
        target.chmod(0o755)
    with pytest.raises(PrivateDirectoryError):
        private_directory(target)
    # A second check must still fail; verification must not alter existing ACLs.
    with pytest.raises(PrivateDirectoryError):
        private_directory(target)
