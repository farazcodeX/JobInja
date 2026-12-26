from types import SimpleNamespace
import pytest
from jobinja.publication import publish


def test_collision_repeat_and_missing(tmp_path):
    data, share = tmp_path / "private", tmp_path / "shared"
    share.mkdir()
    (data / "resumes").mkdir(parents=True)
    cv = data / "resumes/cv.pdf"
    cv.write_bytes(b"original")
    (data / "report.xlsx").write_bytes(b"report")
    rows = [SimpleNamespace(resume_path=cv.name)]
    for _ in range(2):
        publish(data, share, rows)
    target = share / "resumes/cv.pdf"
    assert target.read_bytes() == cv.read_bytes()
    target.write_bytes(b"conflict")
    with pytest.raises(OSError, match="Conflicting"):
        publish(data, share, rows)
    assert target.read_bytes() == b"conflict"
    cv.unlink()
    with pytest.raises(OSError, match="Missing"):
        publish(data, share, rows)


def test_partial_copy(tmp_path, monkeypatch):
    data, share = tmp_path / "private", tmp_path / "shared"
    data.mkdir()
    share.mkdir()
    (data / "report.xlsx").write_bytes(b"new")
    target = share / "report.xlsx"
    target.write_bytes(b"old")
    monkeypatch.setattr("jobinja.publication.shutil.copyfile", lambda src, dst: dst.write_bytes(b"partial"))
    with pytest.raises(OSError, match="verification"):
        publish(data, share, [])
    assert list(share.iterdir()) == [target] and target.read_bytes() == b"old"


def test_publication_rejects_redirected_share_ancestor_and_report(tmp_path):
    data = tmp_path / "private"
    data.mkdir()
    (data / "report.xlsx").write_bytes(b"private report")
    outside = tmp_path / "outside"
    (outside / "share").mkdir(parents=True)
    alias = tmp_path / "alias"
    alias.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="redirected"):
        publish(data, alias / "share", [])
    assert not (outside / "share" / "report.xlsx").exists()
    (data / "report.xlsx").unlink()
    (data / "report.xlsx").symlink_to(outside / "anything.xlsx")
    with pytest.raises(ValueError, match="redirected"):
        publish(data, outside / "share", [])
