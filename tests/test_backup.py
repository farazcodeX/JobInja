import hashlib
import json
from pathlib import Path
import zipfile

import pytest

from jobinja.backup import BackupError, create_backup, restore_backup, verify_backup
from jobinja.storage import JsonApplicationStore, JsonWorkflowStore, ReviewStage, _lock_file


def _sidecar(archive: Path) -> None:
    archive.with_name(archive.name + ".sha256").write_text(
        hashlib.sha256(archive.read_bytes()).hexdigest() + "  " + archive.name + "\n",
        encoding="ascii",
    )


def test_backup_verifies_payload_excludes_secrets_and_restores_isolated(tmp_path):
    data = tmp_path / "data"
    (data / "resumes").mkdir(parents=True)
    (data / "applications.json").write_text('{"version":2,"records":[]}\n', encoding="utf-8")
    (data / "resumes" / "synthetic.pdf").write_bytes(b"synthetic-pdf")
    (data / "report.xlsx").write_bytes(b"synthetic-workbook")
    (data / ".env").write_text("GEMINI_API_KEY=must-not-be-backed-up", encoding="utf-8")
    (data / "browser-state").mkdir()
    (data / "browser-state" / "cookies.json").write_text("private session", encoding="utf-8")
    (data / "incomplete.part").write_bytes(b"partial")

    result = create_backup(data, tmp_path / "backups")
    archive = Path(result["archive_path"])
    assert result["verification_status"] == "verified"
    assert result["file_count"] == 3
    assert result["archive_size_bytes"] == archive.stat().st_size
    assert result["independent_destination"] is (archive.stat().st_dev != data.stat().st_dev)
    verified = verify_backup(archive)
    assert verified["verified"] and verified["file_count"] == 3

    with zipfile.ZipFile(archive) as bundle:
        names = set(bundle.namelist())
    assert names == {"applications.json", "resumes/synthetic.pdf", "report.xlsx",
                     "backup-manifest.json", "backup-metadata.json"}

    target = tmp_path / "restore-check"
    restored = restore_backup(archive, target)
    assert restored["restore_status"] == "verified"
    assert (target / "applications.json").read_bytes() == (data / "applications.json").read_bytes()
    assert (target / "resumes" / "synthetic.pdf").read_bytes() == b"synthetic-pdf"
    assert not (target / ".env").exists()
    assert not (target / "browser-state").exists()
    with pytest.raises(BackupError, match="already exists"):
        restore_backup(archive, target)


def test_backup_refuses_active_application_writer(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    store = JsonApplicationStore(data / "applications.json")
    with store.run():
        with pytest.raises(BackupError, match="writer is active"):
            create_backup(data, tmp_path / "backups")


def test_backup_includes_persistent_hr_workflow_and_restores_it(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    workflow = JsonWorkflowStore(data / "workflow.json")
    workflow.update("a" * 64, ReviewStage.SHORTLISTED, "برای مصاحبه")

    archive = Path(create_backup(data, tmp_path / "backups")["archive_path"])
    with zipfile.ZipFile(archive) as bundle:
        assert "workflow.json" in bundle.namelist()

    restored = tmp_path / "restored"
    restore_backup(archive, restored)
    entry = JsonWorkflowStore(restored / "workflow.json").get("a" * 64)
    assert entry.stage is ReviewStage.SHORTLISTED
    assert entry.note == "برای مصاحبه"


def test_backup_refuses_active_hr_workflow_writer(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    lock_path = data / "workflow.json.lock"
    with lock_path.open("a+") as lock:
        _lock_file(lock)
        with pytest.raises(BackupError, match="writer is active"):
            create_backup(data, tmp_path / "backups")


def test_backup_refuses_destination_inside_data_tree(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    with pytest.raises(BackupError, match="outside the persistent-data tree"):
        create_backup(data, data / "backups")


def test_backup_detects_archive_corruption(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "record.json").write_text("{}", encoding="utf-8")
    archive = Path(create_backup(data, tmp_path / "backups")["archive_path"])
    raw = bytearray(archive.read_bytes())
    raw[len(raw) // 2] ^= 0x01
    archive.write_bytes(raw)
    with pytest.raises(BackupError, match="checksum"):
        verify_backup(archive)


def test_restore_rejects_path_traversal_even_with_valid_sidecar(tmp_path):
    archive_dir = tmp_path / "malicious"
    archive_dir.mkdir()
    archive = archive_dir / "backup.zip"
    manifest = {"schema_version": 1, "files": [
        {"path": "../escape.txt", "sha256": hashlib.sha256(b"owned").hexdigest(), "size_bytes": 5}
    ]}
    metadata = {"schema_version": 1, "file_count": 1}
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("../escape.txt", b"owned")
        bundle.writestr("backup-manifest.json", json.dumps(manifest))
        bundle.writestr("backup-metadata.json", json.dumps(metadata))
    _sidecar(archive)
    with pytest.raises(BackupError, match="path traversal"):
        restore_backup(archive, tmp_path / "restore")
    assert not (tmp_path / "escape.txt").exists()
    assert not (tmp_path / "restore").exists()


def test_backup_does_not_replace_existing_backup_directory(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "one.json").write_text("1", encoding="utf-8")
    destination = tmp_path / "backups"
    first = create_backup(data, destination)
    assert Path(first["archive_path"]).is_file()
    assert len(list(destination.glob("jobinja-backup-*"))) == 1


def test_backup_aborts_when_a_source_file_changes_during_snapshot(tmp_path, monkeypatch):
    import jobinja.backup as backup

    data = tmp_path / "data"
    data.mkdir()
    source = data / "applications.json"
    source.write_text('{"version":2}', encoding="utf-8")
    original_digest = backup._sha256

    def mutate_before_source_recheck(path):
        if path == source:
            source.write_text('{"version":2,"changed":true}', encoding="utf-8")
        return original_digest(path)

    monkeypatch.setattr(backup, "_sha256", mutate_before_source_recheck)
    with pytest.raises(BackupError, match="changed while being copied"):
        create_backup(data, tmp_path / "backups")
    assert not list((tmp_path / "backups").glob("jobinja-backup-*"))


def test_restore_rejects_reserved_platform_names(tmp_path):
    archive_dir = tmp_path / "reserved"
    archive_dir.mkdir()
    archive = archive_dir / "backup.zip"
    manifest = {"schema_version": 1, "files": [
        {"path": "CON.txt", "sha256": hashlib.sha256(b"x").hexdigest(), "size_bytes": 1}
    ]}
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("CON.txt", b"x")
        bundle.writestr("backup-manifest.json", json.dumps(manifest))
        bundle.writestr("backup-metadata.json", json.dumps({"file_count": 1}))
    _sidecar(archive)
    with pytest.raises(BackupError, match="reserved platform filename"):
        verify_backup(archive)

@pytest.mark.parametrize("change", ["add", "remove", "modify"])
def test_backup_rejects_out_of_band_changes_after_a_file_was_copied(tmp_path, monkeypatch, change):
    import jobinja.backup as backup

    data = tmp_path / "data"
    data.mkdir()
    first = data / "a.json"
    first.write_text("{}", encoding="utf-8")
    (data / "b.json").write_text("{}", encoding="utf-8")
    copy_stable = backup._copy_stable

    def change_after_copy(source, destination):
        result = copy_stable(source, destination)
        if source == data / "b.json":
            if change == "add":
                (data / "c.json").write_text("{}", encoding="utf-8")
            elif change == "remove":
                first.unlink()
            else:
                first.write_text('{"changed": true}', encoding="utf-8")
        return result

    monkeypatch.setattr(backup, "_copy_stable", change_after_copy)
    with pytest.raises(BackupError, match="changed during the snapshot"):
        create_backup(data, tmp_path / "backups")
    assert not list((tmp_path / "backups").iterdir())


@pytest.mark.parametrize("destination", ["/data", "/data/isolated", "/tmp/../data/restore"])
def test_restore_never_targets_railway_mount(destination, tmp_path):
    # Reject before checking/reading an archive or touching the production mount.
    with pytest.raises(BackupError, match="outside the live data directory"):
        restore_backup(tmp_path / "nonexistent.zip", destination)


def test_restore_never_targets_configured_live_root(tmp_path, monkeypatch):
    live = tmp_path / "live"
    monkeypatch.setenv("JOBINJA_DATA_DIR", str(live))
    with pytest.raises(BackupError, match="outside the live data directory"):
        restore_backup(tmp_path / "nonexistent.zip", live / "restore")
    assert not live.exists()


@pytest.mark.parametrize("excluded_only", [False, True])
def test_backup_refuses_unexplained_empty_inventory(tmp_path, excluded_only):
    data = tmp_path / "source"
    data.mkdir()
    if excluded_only:
        (data / ".env").write_text("synthetic-secret", encoding="utf-8")
    destination = tmp_path / "backup"
    with pytest.raises(BackupError, match="empty persistent-data inventory"):
        create_backup(data, destination)
    assert not list(destination.iterdir())


def test_backup_refuses_unreadable_subtree_even_with_other_files(tmp_path, monkeypatch):
    import jobinja.backup as backup

    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}', encoding="utf-8")
    (data / "resumes").mkdir()
    walk = backup.os.walk

    def incomplete_walk(path, *, topdown, followlinks, onerror=None):
        for current, dirs, files in walk(path, topdown=topdown, followlinks=followlinks):
            if Path(current).name == "resumes":
                if onerror is not None:
                    onerror(PermissionError("synthetic denied directory"))
                continue
            yield current, dirs, files

    monkeypatch.setattr(backup.os, "walk", incomplete_walk)
    destination = tmp_path / "backup"
    with pytest.raises(BackupError, match="inventory could not be enumerated"):
        create_backup(data, destination)
    assert not list(destination.iterdir())


def test_verify_rejects_empty_manifest_even_with_valid_sidecar(tmp_path):
    archive = tmp_path / "backup.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("backup-manifest.json", json.dumps({"schema_version": 1, "files": []}))
        bundle.writestr("backup-metadata.json", json.dumps({"file_count": 0}))
    _sidecar(archive)
    with pytest.raises(BackupError, match="empty persistent-data inventory"):
        verify_backup(archive)
    with pytest.raises(BackupError, match="empty persistent-data inventory"):
        restore_backup(archive, tmp_path / "restore")
    assert not (tmp_path / "restore").exists()


def test_explicit_empty_application_store_is_valid_payload(tmp_path):
    data = tmp_path / "source"
    data.mkdir()
    payload = b'{"version":2,"records":[]}'
    (data / "applications.json").write_bytes(payload)
    archive = Path(create_backup(data, tmp_path / "backup")["archive_path"])
    assert verify_backup(archive)["file_count"] == 1
    target = tmp_path / "restore"
    restore_backup(archive, target)
    assert (target / "applications.json").read_bytes() == payload
