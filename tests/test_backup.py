import hashlib
import json
import subprocess
import sys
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
    assert result["independent_destination"] is None
    assert result["destination_device_matches_data"] is (archive.stat().st_dev == data.stat().st_dev)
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


def test_backup_rejects_inside_source_without_creating_directory(tmp_path):
    data = tmp_path / "source"
    data.mkdir()
    with pytest.raises(BackupError, match="outside the persistent-data tree"):
        create_backup(data, data / "new-backup")
    assert not (data / "new-backup").exists()


def test_backup_does_not_copy_recovery_keys(tmp_path):
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text("{}")
    (data / "recovery.key").write_text("synthetic key")
    (data / "recovery.pem").write_text("synthetic key")
    archive = Path(create_backup(data, tmp_path / "backup")["archive_path"])
    with zipfile.ZipFile(archive) as bundle:
        assert set(bundle.namelist()) == {"applications.json", "backup-manifest.json", "backup-metadata.json"}


@pytest.mark.parametrize("names", [("Resume.pdf", "resume.pdf"), ("one", "one/file"), ("One/a", "one/b")])
def test_archive_rejects_cross_platform_aliases(tmp_path, names):
    archive = tmp_path / "backup.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        for name in names:
            bundle.writestr(name, b"synthetic")
    _sidecar(archive)
    with pytest.raises(BackupError, match="conflicting or case-aliased"):
        verify_backup(archive)


def test_atomic_publication_never_replaces_empty_destination(tmp_path):
    from jobinja.backup import _publish_directory
    staging, destination = tmp_path / "staging", tmp_path / "destination"
    staging.mkdir()
    (staging / "payload").write_text("synthetic")
    destination.mkdir()
    identity = destination.stat().st_ino
    with pytest.raises((BackupError, FileExistsError)):
        _publish_directory(staging, destination)
    assert destination.stat().st_ino == identity
    assert not list(destination.iterdir())
    assert (staging / "payload").is_file()


@pytest.mark.parametrize("failure", ["manifest", "missing", "symlink"])
def test_archive_rejects_untrusted_inventory(tmp_path, failure):
    import stat
    payload = b"synthetic PDF"
    archive = tmp_path / "backup.zip"
    manifest = {"schema_version": 1, "files": [{"path": "resume.pdf", "size_bytes": len(payload),
                                                "sha256": hashlib.sha256(payload).hexdigest()}]}
    if failure == "manifest":
        manifest["files"][0]["sha256"] = "0" * 64
    with zipfile.ZipFile(archive, "w") as bundle:
        if failure != "missing":
            info = zipfile.ZipInfo("resume.pdf")
            if failure == "symlink":
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
            bundle.writestr(info, payload)
        bundle.writestr("backup-manifest.json", json.dumps(manifest))
        bundle.writestr("backup-metadata.json", json.dumps({"schema_version": 1, "file_count": 1}))
    _sidecar(archive)  # malicious producer can recompute an unauthenticated sidecar
    with pytest.raises(BackupError):
        restore_backup(archive, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


@pytest.mark.parametrize("phase", ["backup", "restore"])
def test_interruption_cleans_private_staging(tmp_path, monkeypatch, phase):
    import jobinja.backup as backup
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text("{}")
    dest = tmp_path / "backups"
    if phase == "restore":
        archive = Path(create_backup(data, dest)["archive_path"])
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr(backup, "_copy_stable", interrupted)
    with pytest.raises(KeyboardInterrupt):
        if phase == "backup":
            create_backup(data, dest)
        else:
            restore_backup(archive, tmp_path / "restored")
    assert not list(dest.glob(".jobinja-backup-*"))
    assert not list(tmp_path.glob(".*.restore-*"))
    assert not list(tmp_path.glob(".jobinja-restore-input-*"))
    assert not (tmp_path / "restored").exists()


@pytest.fixture
def encrypted_recovery_fixture(tmp_path):
    import shutil
    import subprocess
    from jobinja.backup import create_encrypted_backup
    from jobinja.private_directory import private_directory
    openssl = shutil.which("openssl")
    assert openssl, "OpenSSL CMS must be installed for encrypted recovery acceptance"
    data = tmp_path / "source"
    data.mkdir()
    payload = b'{"version":2,"records":[]}'
    (data / "applications.json").write_bytes(payload)
    (data / "resumes").mkdir()
    (data / "resumes" / "synthetic.pdf").write_bytes(b"synthetic original")
    scratch = private_directory(tmp_path / "scratch")
    keys = private_directory(tmp_path / "keys")
    certificate, key = keys / "public.crt", keys / "private.key"
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-noenc", "-days", "1", "-subj", "/CN=Synthetic recovery",
                    "-keyout", str(key), "-out", str(certificate)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    key.chmod(0o600)
    result = create_encrypted_backup(data, tmp_path / "encrypted", certificate, scratch)
    archive = Path(result["encrypted_archive_path"])
    assert set(p.name for p in archive.parent.iterdir()) == {"backup.cms"}
    assert not list(scratch.iterdir())
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == result["ciphertext_sha256"]
    return data, scratch, certificate, key, archive, result


def test_operator_encrypted_recovery_roundtrip(encrypted_recovery_fixture, tmp_path):
    from jobinja.backup import create_encrypted_backup, restore_encrypted_backup
    data, scratch, certificate, key, archive, result = encrypted_recovery_fixture
    second = create_encrypted_backup(data, tmp_path / "encrypted", certificate, scratch)
    assert second["ciphertext_sha256"] != result["ciphertext_sha256"]  # fresh CEK/nonce
    restored = tmp_path / "restored"
    answer = restore_encrypted_backup(archive, restored, certificate, key, scratch, expected_sha256=result["ciphertext_sha256"])
    assert answer["encryption_authenticated"] and answer["restore_status"] == "verified"
    assert (restored / "applications.json").read_bytes() == (data / "applications.json").read_bytes()
    assert (restored / "resumes" / "synthetic.pdf").read_bytes() == (data / "resumes" / "synthetic.pdf").read_bytes()
    assert not list(scratch.iterdir())
    with pytest.raises(BackupError, match="already exists"):
        restore_encrypted_backup(archive, restored, certificate, key, scratch, expected_sha256=result["ciphertext_sha256"])


@pytest.mark.parametrize("failure", ["digest", "tag", "wrong_key", "missing_key", "cbc"])
def test_operator_encrypted_restore_rejects_invalid_envelope(encrypted_recovery_fixture, tmp_path, failure):
    import subprocess
    from jobinja.backup import restore_encrypted_backup
    data, scratch, certificate, key, archive, result = encrypted_recovery_fixture
    expected = result["ciphertext_sha256"]
    if failure == "digest":
        expected = "0" * 64
    elif failure == "tag":
        payload = bytearray(archive.read_bytes())
        payload[-1] ^= 1
        archive.write_bytes(payload)
        expected = hashlib.sha256(payload).hexdigest()  # require tag validation, not just digest failure
    elif failure == "wrong_key":
        key = key.parent / "wrong.key"
        subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(key)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        key.chmod(0o600)
    elif failure == "missing_key":
        key = key.parent / "absent.key"
    elif failure == "cbc":
        subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-aes-256-cbc", "-in", str(data / "applications.json"),
                        "-outform", "DER", "-out", str(archive), str(certificate)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        expected = hashlib.sha256(archive.read_bytes()).hexdigest()
    target = tmp_path / "restored"
    with pytest.raises(BackupError):
        restore_encrypted_backup(archive, target, certificate, key, scratch, expected_sha256=expected)
    assert not target.exists()
    assert not list(scratch.iterdir())


def test_backup_cli_is_importable_outside_project(tmp_path):
    import subprocess
    import sys
    script = Path(__file__).resolve().parents[1] / "scripts" / "jobinja_backup.py"
    result = subprocess.run([sys.executable, str(script), "--help"], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0
    assert "backup-encrypted" in result.stdout and "restore-encrypted" in result.stdout


@pytest.mark.parametrize("name", ["bad?.pdf", "bad|name.pdf", "bad<name>.pdf", "bad\x01.pdf",
                                  "COM¹.txt", "CONOUT$.txt", "NUL .txt"])
def test_verify_rejects_windows_unsafe_archive_paths(tmp_path, name):
    archive = tmp_path / "backup.zip"
    payload = b"synthetic"
    manifest = {"schema_version": 1, "files": [
        {"path": name, "sha256": hashlib.sha256(payload).hexdigest(), "size_bytes": len(payload)}
    ]}
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(name, payload)
        bundle.writestr("backup-manifest.json", json.dumps(manifest))
        bundle.writestr("backup-metadata.json", json.dumps({"schema_version": 1, "file_count": 1}))
    _sidecar(archive)
    with pytest.raises(BackupError, match="platform"):
        verify_backup(archive)


@pytest.mark.parametrize("mode", ["pkcs1", "oaep-sha1", "mgf1-sha1"])
def test_encrypted_restore_rejects_unsupported_rsa_wrapping(encrypted_recovery_fixture, tmp_path, mode):
    import subprocess
    from jobinja.backup import restore_encrypted_backup
    data, scratch, certificate, key, archive, _ = encrypted_recovery_fixture
    plain = create_backup(data, tmp_path / "plain-backup")["archive_path"]
    args = ["openssl", "cms", "-encrypt", "-binary", "-aes-256-gcm", "-in", plain,
            "-outform", "DER", "-out", str(archive), "-recip", str(certificate)]
    if mode != "pkcs1":
        args += ["-keyopt", "rsa_padding_mode:oaep", "-keyopt", "rsa_oaep_md:" + ("sha1" if mode == "oaep-sha1" else "sha256")]
        if mode == "mgf1-sha1":
            args += ["-keyopt", "rsa_mgf1_md:sha1"]
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    expected = hashlib.sha256(archive.read_bytes()).hexdigest()
    target = tmp_path / "unsupported-restore"
    with pytest.raises(BackupError, match="supported authenticated"):
        restore_encrypted_backup(archive, target, certificate, key, scratch, expected_sha256=expected)
    assert not target.exists() and not list(scratch.iterdir())


def test_archive_rejects_embedded_nul_filename(tmp_path):
    archive = tmp_path / "backup.zip"
    payload = b"synthetic"
    manifest = {"schema_version": 1, "files": [
        {"path": "resume.pdf", "size_bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
    ]}
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("resume.pdfXsuffix", payload)
        bundle.writestr("backup-manifest.json", json.dumps(manifest))
        bundle.writestr("backup-metadata.json", json.dumps({"file_count": 1}))
    archive.write_bytes(archive.read_bytes().replace(b"resume.pdfXsuffix", b"resume.pdf\x00suffix"))
    _sidecar(archive)
    with pytest.raises(BackupError, match="non-canonical"):
        verify_backup(archive)


def test_backup_rejects_hard_link(tmp_path):
    import os
    data = tmp_path / "source"
    data.mkdir()
    original = tmp_path / "synthetic.pdf"
    original.write_bytes(b"synthetic")
    os.link(original, data / "resume.pdf")
    with pytest.raises(BackupError, match="non-regular"):
        create_backup(data, tmp_path / "backups")
    assert not list((tmp_path / "backups").iterdir())


def test_backup_rejects_redirected_subtree(tmp_path):
    import os
    import subprocess
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text("{}")
    external = tmp_path / "external"
    external.mkdir()
    (external / "synthetic.pdf").write_bytes(b"synthetic")
    redirected = data / "redirected"
    if os.name == "nt":
        subprocess.run(["cmd.exe", "/c", "mklink", "/J", str(redirected), str(external)],
                       check=True, capture_output=True)
        assert redirected.is_junction()
    else:
        redirected.symlink_to(external, target_is_directory=True)
        assert redirected.is_symlink()
    with pytest.raises(BackupError, match="redirected directory"):
        create_backup(data, tmp_path / "backups")
    assert not list((tmp_path / "backups").iterdir())


def test_verify_rejects_invalid_or_missing_sidecar(tmp_path):
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text("{}")
    archive = Path(create_backup(data, tmp_path / "backups")["archive_path"])
    sidecar = archive.with_name(archive.name + ".sha256")
    sidecar.write_text("invalid digest")
    with pytest.raises(BackupError, match="sidecar is invalid"):
        verify_backup(archive)
    sidecar.unlink()
    with pytest.raises(BackupError, match="sidecar is missing"):
        verify_backup(archive)


def test_reviewed_inventory_binds_snapshot_without_changing_source_locks(tmp_path):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    (data / "resumes").mkdir()
    (data / "resumes" / "SYNTHETIC_PRIVATE_NAME.pdf").write_bytes(b"synthetic pdf")
    (data / ".env").write_text("SYNTHETIC_PRIVATE_SECRET")
    for name in ("applications.json.lock", "scans.lock"):
        (data / name).touch()
    initial = {p.relative_to(data): (p.stat().st_mtime_ns, p.read_bytes())
               for p in data.rglob("*") if p.is_file()}
    inventory = inspect_inventory(data)
    assert inventory["complete"] and inventory["expected"]["applications"]
    assert inventory["selected_file_count"] == 2 and inventory["excluded_file_count"] == 3
    assert inventory["categories"]["original_pdf"]["files"] == 1
    assert "SYNTHETIC_PRIVATE" not in json.dumps(inventory)
    digest = inventory["inventory_sha256"]
    result = create_backup(data, tmp_path / "backups", expected_inventory_sha256=digest, lock_profile="legacy")
    assert result["reviewed_inventory_sha256"] == digest
    assert result["file_count"] == 2
    assert verify_backup(result["archive_path"])["manifest_sha256"] == result["manifest_sha256"]
    assert initial == {p.relative_to(data): (p.stat().st_mtime_ns, p.read_bytes())
                       for p in data.rglob("*") if p.is_file()}
    (data / "resumes" / "SYNTHETIC_PRIVATE_NAME.pdf").write_bytes(b"changed")
    with pytest.raises(BackupError, match="reviewed inventory"):
        create_backup(data, tmp_path / "changed", expected_inventory_sha256=digest, lock_profile="legacy")
    assert not list((tmp_path / "changed").iterdir())


def test_guarded_backup_refuses_missing_writer_locks_and_unexplained_partial_inventory(tmp_path):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "report.xlsx").write_bytes(b"fixture")
    incomplete = inspect_inventory(data)
    assert incomplete["complete"] and not incomplete["expected"]["applications"]
    assert incomplete["inventory_sha256"] is None
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    guard = inspect_inventory(data)["inventory_sha256"]
    with pytest.raises(BackupError, match="existing writer lock"):
        create_backup(data, tmp_path / "backup", expected_inventory_sha256=guard, lock_profile="legacy")
    assert not list(data.glob("*.lock"))
    assert not list((tmp_path / "backup").iterdir())


@pytest.mark.parametrize("member,limit", [("backup-manifest.json", "_MAX_MANIFEST_BYTES"),
                                           ("backup-metadata.json", "_MAX_METADATA_BYTES")])
def test_archive_rejects_oversized_metadata_before_decompression(tmp_path, monkeypatch, member, limit):
    from jobinja import backup
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    result = create_backup(data, tmp_path / "backups")
    archive = Path(result["archive_path"])
    with zipfile.ZipFile(archive) as bundle:
        size = bundle.getinfo(member).file_size
    monkeypatch.setattr(backup, limit, size - 1)
    def unsafe_crc(*args, **kwargs):
        pytest.fail("oversized manifest or metadata was decompressed")
    monkeypatch.setattr(zipfile.ZipFile, "testzip", unsafe_crc)
    with pytest.raises(BackupError, match="metadata exceeds"):
        verify_backup(archive)


def test_inventory_refuses_redirected_tree_and_never_opens_payload(tmp_path, monkeypatch):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    other = tmp_path / "private"
    other.mkdir()
    try:
        (data / "redirect").symlink_to(other, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation unavailable on this platform")
    def forbid(*args, **kwargs):
        pytest.fail("metadata-only preflight read a payload")
    monkeypatch.setattr(Path, "open", forbid)
    result = inspect_inventory(data)
    assert not result["complete"] and result["unsafe_entries"] == 1
    assert result["inventory_sha256"] is None


def test_encrypted_backup_rejects_recipient_mismatch_before_snapshot(encrypted_recovery_fixture, tmp_path, monkeypatch):
    from jobinja import backup
    data, scratch, certificate, _, _, receipt = encrypted_recovery_fixture
    assert len(receipt["recipient_sha256"]) == 64
    def forbidden(*args, **kwargs):
        pytest.fail("unapproved certificate reached plaintext backup")
    monkeypatch.setattr(backup, "create_backup", forbidden)
    with pytest.raises(BackupError, match="fingerprint"):
        backup.create_encrypted_backup(data, tmp_path / "mismatch", certificate, scratch,
                                       expected_recipient_sha256="0" * 64)
    assert not (tmp_path / "mismatch").exists()
    assert not list(scratch.iterdir())


def test_backup_rejects_inventory_over_restore_limit_before_copy(tmp_path, monkeypatch):
    from jobinja import backup
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_bytes(b"x" * 100)
    monkeypatch.setattr(backup, "_MAX_RESTORE_BYTES", 99)
    def forbidden(*args, **kwargs):
        pytest.fail("over-limit source was copied")
    monkeypatch.setattr(backup, "_copy_stable", forbidden)
    with pytest.raises(BackupError, match="size limit"):
        backup.create_backup(data, tmp_path / "backup")
    assert not list((tmp_path / "backup").iterdir())


def test_legacy_guard_rejects_current_writer_state(tmp_path):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":1,"records":[]}')
    (data / "jobs.json").write_text('{}')
    for lock in ("applications.json.lock", "scans.lock"):
        (data / lock).touch()
    digest = inspect_inventory(data)["inventory_sha256"]
    with pytest.raises(BackupError, match="legacy lock profile"):
        create_backup(data, tmp_path / "backup", expected_inventory_sha256=digest, lock_profile="legacy")
    assert not list((tmp_path / "backup").iterdir())


def test_runtime_preflight_rejects_unrelated_process():
    import os
    from jobinja.recovery_inventory import inspect_runtime, _mount_for
    result = inspect_runtime(os.getpid())
    assert result["status"] == "UNVERIFIED"
    assert result["inventory"] is None
    mounts = [("1", Path("/")), ("2", Path("/data")), ("3", Path("/data/nested"))]
    assert _mount_for(Path("/data/apps"), mounts) == mounts[1]
    assert _mount_for(Path("/data/nested/apps"), mounts) == mounts[2]


def test_metadata_inventory_classifies_generated_reports_and_provider_cache(tmp_path):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    for name in ("applications.csv", "report.xlsx", "gemini-evaluation-cache.sqlite3",
                 "gemini-evaluation-cache.sqlite3-journal", "unknown.synthetic"):
        (data / name).write_bytes(b"fixture")
    result = inspect_inventory(data)
    assert result["complete"] and result["inventory_sha256"]
    assert result["categories"]["csv"] == {"files": 1, "bytes": 7}
    assert result["categories"]["excel"]["files"] == 1
    assert result["categories"]["evaluation_cache"]["files"] == 1
    assert result["categories"]["evaluation_cache_auxiliary"]["files"] == 1
    assert result["categories"]["other"]["files"] == 1
    assert result["file_types"]["sqlite3"] == 1


def test_production_marker_cannot_back_up_an_unmounted_fallback(tmp_path, monkeypatch):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "fallback"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    monkeypatch.setenv("JOBINJA_DATA_DIR", str(data))
    with pytest.raises(BackupError, match="reviewed inventory"):
        create_backup(data, tmp_path / "unapproved")
    digest = inspect_inventory(data)["inventory_sha256"]
    with pytest.raises(BackupError, match="configured root on the reviewed persistent mount"):
        create_backup(data, tmp_path / "approved", expected_inventory_sha256=digest, lock_profile="legacy")
    assert not list(data.glob("*.lock"))
    assert not (tmp_path / "approved").exists() and not (tmp_path / "unapproved").exists()


def test_guarded_backup_rechecks_excluded_unsafe_entries(tmp_path):
    import os
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    for name in ("applications.json.lock", "scans.lock"):
        (data / name).touch()
    digest = inspect_inventory(data)["inventory_sha256"]
    external = tmp_path / "synthetic-external"
    external.write_bytes(b"synthetic only")
    os.link(external, data / ".env")  # Excluded, but unsafe and not covered by the review.
    with pytest.raises(BackupError, match="complete reviewed inventory"):
        create_backup(data, tmp_path / "backup", expected_inventory_sha256=digest, lock_profile="legacy")
    assert not list((tmp_path / "backup").iterdir())


def test_guarded_backup_rejects_external_approval_registry(tmp_path, monkeypatch):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    for name in ("applications.json.lock", "scans.lock"):
        (data / name).touch()
    digest = inspect_inventory(data)["inventory_sha256"]
    monkeypatch.setenv("JOBINJA_RUBRIC_APPROVALS", str(tmp_path / "outside.json"))
    with pytest.raises(BackupError, match="external approval registry"):
        create_backup(data, tmp_path / "backup", expected_inventory_sha256=digest, lock_profile="legacy")
    assert not list((tmp_path / "backup").iterdir())


def test_guarded_legacy_rejects_current_locks_even_without_current_payload(tmp_path):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    for name in ("applications.json.lock", "scans.lock", "jobs.json.lock"):
        (data / name).touch()
    digest = inspect_inventory(data)["inventory_sha256"]
    with pytest.raises(BackupError, match="legacy lock profile"):
        create_backup(data, tmp_path / "backup", expected_inventory_sha256=digest, lock_profile="legacy")


def test_metadata_inventory_counts_directories_and_rejects_concurrent_changes(tmp_path, monkeypatch):
    import os
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    (data / "resumes" / "nested").mkdir(parents=True)
    (data / "logs").mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    excluded = data / "logs" / "synthetic.log"
    excluded.write_text("before")
    clean = inspect_inventory(data)
    assert clean["complete"] and clean["directory_count"] == 4
    assert clean["regular_file_count"] == 2 and clean["directories"]["resume_tree"] == 2
    walk = os.walk
    def changed(*args, **kwargs):
        yield from walk(*args, **kwargs)
        excluded.write_text("changed size after enumeration")
    monkeypatch.setattr(os, "walk", changed)
    result = inspect_inventory(data)
    assert not result["complete"] and result["changed_entries"] >= 1
    assert result["inventory_sha256"] is None


def test_stacked_mounts_are_not_treated_as_unambiguous():
    from jobinja.recovery_inventory import _mount_for
    assert _mount_for(Path("/data/apps"), [("1", Path("/")), ("2", Path("/data")),
                                          ("3", Path("/data"))]) is None


def test_insufficient_snapshot_capacity_does_not_copy_data(tmp_path, monkeypatch):
    from collections import namedtuple
    from jobinja import backup
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(backup.shutil, "disk_usage", lambda _: usage(100, 100, 0))
    def forbidden(*args, **kwargs):
        pytest.fail("capacity failure attempted to copy payload")
    monkeypatch.setattr(backup, "_copy_stable", forbidden)
    with pytest.raises(BackupError, match="Insufficient recovery staging capacity"):
        create_backup(data, tmp_path / "backup")
    assert not list((tmp_path / "backup").iterdir())


def test_no_recovery_destination_inside_configured_root(tmp_path, monkeypatch):
    data = tmp_path / "configured"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    other = tmp_path / "other-synthetic"
    other.mkdir()
    (other / "applications.json").write_text('{"version":2,"records":[]}')
    monkeypatch.setenv("JOBINJA_DATA_DIR", str(data))
    with pytest.raises(BackupError, match="outside the live data directory"):
        create_backup(other, data / "accidental")
    assert not (data / "accidental").exists()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux process and mount namespaces are required")
def test_readonly_preflight_real_gunicorn_worker(tmp_path):
    import os
    import socket
    import time
    from urllib.request import urlopen
    from jobinja.private_directory import private_directory
    from jobinja.recovery_inventory import inspect_inventory, inspect_runtime, _mount_for, _mounts
    data = private_directory(tmp_path.resolve() / "data")
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    baseline = inspect_inventory(data)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "HOME", "TMPDIR") if k in os.environ}
    revision = "a" * 40
    env.update(JOBINJA_DATA_DIR=str(data), JOBINJA_API_TOKEN="synthetic-preflight-test",
               RAILWAY_GIT_COMMIT_SHA=revision, JOBINJA_EMPLOYER_ID="synthetic-preflight")
    child = subprocess.Popen([sys.executable, "-m", "gunicorn", "--workers", "1", "--threads", "4",
                              "--bind", f"127.0.0.1:{port}", "jobinja.api:create_app()"],
                             env=env, cwd=Path(__file__).resolve().parents[1],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(150):
            assert child.poll() is None
            try:
                with urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1) as response:
                    assert response.status == 200
                    break
            except OSError:
                time.sleep(.1)
        else:
            pytest.fail("Synthetic Gunicorn health timed out")
        worker = int(subprocess.check_output(["ps", "-o", "pid=", "--ppid", str(child.pid)], text=True).split()[0])
        mount = _mount_for(data, _mounts(Path("/proc") / str(worker)))[1]
        result = inspect_runtime(worker, expected_mount=mount)
        assert result["status"] == "PREFLIGHT_METADATA_COMPLETE"
        assert result["runtime_revision_metadata"] == revision and result["runtime_entrypoint_confirmed"]
        assert result["inventory"]["inventory_sha256"] == baseline["inventory_sha256"]
        assert result["inventory"]["complete"]
        wrong = inspect_runtime(worker, expected_mount=data / "missing-mount")
        assert wrong["status"] == "UNVERIFIED" and wrong["inventory"] is None
        assert inspect_inventory(data)["inventory_sha256"] == baseline["inventory_sha256"]
    finally:
        child.terminate()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    with socket.socket() as sock:
        assert sock.connect_ex(("127.0.0.1", port)) != 0


def test_review_digest_binds_actual_store_configuration(tmp_path):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    (data / "alternate-scans.json").write_text('{}')
    default = inspect_inventory(data)["inventory_sha256"]
    alternate = inspect_inventory(data, scan_name="alternate-scans.json")["inventory_sha256"]
    assert default and alternate and default != alternate


def test_restore_refuses_railway_environment_before_reading_archive(tmp_path, monkeypatch):
    from jobinja.backup import restore_encrypted_backup
    monkeypatch.setenv("RAILWAY_SERVICE_ID", "synthetic-only")
    with pytest.raises(BackupError, match="isolated runtime"):
        restore_backup(tmp_path / "missing.zip", tmp_path / "target")
    with pytest.raises(BackupError, match="isolated runtime"):
        restore_encrypted_backup(tmp_path / "missing.cms", tmp_path / "target",
                                 tmp_path / "public.crt", tmp_path / "key", tmp_path / "scratch",
                                 expected_sha256="0" * 64)
    assert not (tmp_path / "target").exists()


def test_reviewed_live_source_requires_encryption_and_off_mount_staging(tmp_path, monkeypatch):
    from jobinja import backup
    from jobinja.recovery_inventory import inspect_inventory
    mount = tmp_path / "synthetic-mount"
    source = mount / "app"
    source.mkdir(parents=True)
    (source / "applications.json").write_text('{"version":2,"records":[]}')
    monkeypatch.setattr(backup, "_live_mount", lambda: mount)
    monkeypatch.setattr(backup, "_mounts", lambda _: [("synthetic", mount)])
    monkeypatch.setattr(backup.sys, "platform", "linux")
    monkeypatch.setenv("JOBINJA_DATA_DIR", str(source))
    digest = inspect_inventory(source)["inventory_sha256"]
    with pytest.raises(BackupError, match="encrypted recovery command"):
        create_backup(source, tmp_path / "plaintext", expected_inventory_sha256=digest)
    with pytest.raises(BackupError, match="outside the live data directory"):
        backup.create_encrypted_backup(source, mount / "ciphertext", tmp_path / "public.crt",
                                       tmp_path / "scratch", expected_inventory_sha256=digest)
    assert not (tmp_path / "plaintext").exists() and not (mount / "ciphertext").exists()


@pytest.mark.parametrize("change", ["excluded_file", "excluded_directory"])
def test_review_digest_binds_exclusions(tmp_path, change):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    for name in ("applications.json.lock", "scans.lock"):
        (data / name).touch()
    excluded = data / "logs"
    excluded.mkdir()
    entry = excluded / "synthetic.log"
    entry.write_text("before")
    old = inspect_inventory(data)
    if change == "excluded_file":
        entry.write_text("changed")
    else:
        (excluded / "nested").mkdir()
    new = inspect_inventory(data)
    assert new["complete"] and old["complete"]
    assert old["selected_inventory_sha256"] == new["selected_inventory_sha256"]
    assert old["inventory_sha256"] != new["inventory_sha256"]
    with pytest.raises(BackupError, match="complete reviewed inventory"):
        create_backup(data, tmp_path / "backup", expected_inventory_sha256=old["inventory_sha256"], lock_profile="legacy")
    assert not list((tmp_path / "backup").iterdir())


def test_inventory_digest_failure_is_incomplete(tmp_path, monkeypatch):
    from jobinja import recovery_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    def fail(*args, **kwargs):
        raise OSError("synthetic metadata failure")
    monkeypatch.setattr(recovery_inventory, "inventory_digest", fail)
    result = recovery_inventory.inspect_inventory(data)
    assert not result["complete"]
    assert result["metadata_errors"] == 1
    assert result["inventory_sha256"] is None and result["selected_inventory_sha256"] is None


@pytest.mark.parametrize("scan_name,workflow_name", [
    ("scan-token.json", "workflow.json"),
    ("scans.json", "Review-Session.json"),
])
@pytest.mark.parametrize("present", [True, False])
def test_configured_store_conflict_fails_closed(tmp_path, monkeypatch, scan_name, workflow_name, present):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    (data / "applications.json").write_text('{"version":2,"records":[]}')
    if present:
        for name in (scan_name, workflow_name):
            (data / name).write_text('{}')
    monkeypatch.setenv("JOBINJA_SCAN_STORE_NAME", scan_name)
    monkeypatch.setenv("JOBINJA_WORKFLOW_STORE_NAME", workflow_name)
    inv = inspect_inventory(data, scan_name=scan_name, workflow_name=workflow_name)
    assert inv["configured_store_conflict"] and not inv["complete"]
    assert inv["inventory_sha256"] is None and inv["selected_inventory_sha256"] is None
    for digest in (None, "0" * 64):
        with pytest.raises(BackupError, match="privacy exclusions"):
            create_backup(data, tmp_path / "backup", expected_inventory_sha256=digest)
    assert not list((tmp_path / "backup").iterdir())
    assert not list(data.glob("*.lock"))


def test_safe_configured_stores_are_preserved(tmp_path, monkeypatch):
    from jobinja.recovery_inventory import inspect_inventory
    data = tmp_path / "source"
    data.mkdir()
    scan_name, workflow_name = "alternate-scans.json", "alternate-workflow.json"
    monkeypatch.setenv("JOBINJA_SCAN_STORE_NAME", scan_name)
    monkeypatch.setenv("JOBINJA_WORKFLOW_STORE_NAME", workflow_name)
    files = {"applications.json": '{"version":2,"records":[]}', scan_name: '{"scans":[]}',
             workflow_name: '{"reviews":[]}'}
    for name, content in files.items():
        (data / name).write_text(content)
    for name in ("applications.json.lock", "alternate-scans.lock", "alternate-workflow.json.lock", "jobs.json.lock"):
        (data / name).touch()
    inv = inspect_inventory(data, scan_name=scan_name, workflow_name=workflow_name)
    assert inv["complete"] and not inv["configured_store_conflict"]
    assert inv["expected"]["scans"] and inv["expected"]["workflow"]
    result = create_backup(data, tmp_path / "backup", expected_inventory_sha256=inv["inventory_sha256"])
    target = tmp_path / "restore"
    restore_backup(result["archive_path"], target)
    for name, content in files.items():
        assert (target / name).read_text() == content


@pytest.mark.parametrize("metadata", [{"file_count": 1}, {"schema_version": 999, "file_count": 1},
                                      {"schema_version": True, "file_count": 1}])
def test_verify_rejects_missing_or_unsupported_archive_metadata_schema(tmp_path, metadata):
    archive = tmp_path / "backup.zip"
    payload = b"synthetic-only"
    manifest = {"schema_version": 1, "files": [
        {"path": "applications.json", "sha256": hashlib.sha256(payload).hexdigest(), "size_bytes": len(payload)}
    ]}
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("applications.json", payload)
        bundle.writestr("backup-manifest.json", json.dumps(manifest))
        bundle.writestr("backup-metadata.json", json.dumps(metadata))
    _sidecar(archive)
    with pytest.raises(BackupError, match="metadata has an unsupported schema"):
        verify_backup(archive)
    target = tmp_path / "restore"
    with pytest.raises(BackupError, match="metadata has an unsupported schema"):
        restore_backup(archive, target)
    assert not target.exists()
