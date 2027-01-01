"""Create, verify, and safely restore JobInja persistent-data backups."""

import argparse
import getpass
import json
import os
from pathlib import Path
import sys

# Support the documented direct script invocation from any working directory.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobinja.backup import (BackupError, create_backup, create_encrypted_backup, restore_backup,
                            restore_encrypted_backup, verify_backup)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="create a verified backup")
    backup.add_argument("--data-dir", default=os.getenv("JOBINJA_DATA_DIR", "data/jobinja"))
    backup.add_argument("--destination", default=os.getenv("JOBINJA_BACKUP_DIR"))
    verify = commands.add_parser("verify", help="verify an existing backup")
    verify.add_argument("archive")
    restore = commands.add_parser("restore", help="restore into a new isolated directory")
    restore.add_argument("archive")
    restore.add_argument("destination")
    encrypted_backup = commands.add_parser("backup-encrypted", help="create recipient-encrypted backup; no plaintext in destination")
    encrypted_backup.add_argument("--data-dir", required=True)
    encrypted_backup.add_argument("--destination", required=True)
    encrypted_backup.add_argument("--recipient-certificate", required=True)
    encrypted_backup.add_argument("--scratch-dir", required=True)
    encrypted_backup.add_argument("--expected-inventory-sha256",
                                 help="Require the exact reviewed metadata-only production inventory; never create missing writer locks")
    encrypted_backup.add_argument("--recipient-sha256", help="Owner-approved public certificate SHA-256 fingerprint")
    encrypted_backup.add_argument("--lock-profile", choices=("current", "legacy"), default="current",
                                 help="Legacy only for independently verified legacy source with the two legacy writer locks")
    encrypted_restore = commands.add_parser("restore-encrypted", help="authenticate and restore to a new isolated directory")
    encrypted_restore.add_argument("archive")
    encrypted_restore.add_argument("destination")
    encrypted_restore.add_argument("--recipient-certificate", required=True)
    encrypted_restore.add_argument("--private-key", required=True)
    encrypted_restore.add_argument("--scratch-dir", required=True)
    encrypted_restore.add_argument("--expected-sha256", required=True)
    encrypted_restore.add_argument("--prompt-passphrase", action="store_true", help="read key passphrase from an interactive terminal")
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            if not args.destination:
                raise BackupError("Set JOBINJA_BACKUP_DIR or pass --destination.")
            result = create_backup(args.data_dir, args.destination)
        elif args.command == "backup-encrypted":
            result = create_encrypted_backup(args.data_dir, args.destination, args.recipient_certificate, args.scratch_dir,
                                             expected_inventory_sha256=args.expected_inventory_sha256,
                                             lock_profile=args.lock_profile, expected_recipient_sha256=args.recipient_sha256)
        elif args.command == "restore-encrypted":
            if args.prompt_passphrase and not sys.stdin.isatty():
                raise BackupError("A private interactive terminal is required for a key passphrase.")
            passphrase = getpass.getpass("Recovery key passphrase: ") if args.prompt_passphrase else None
            result = restore_encrypted_backup(args.archive, args.destination, args.recipient_certificate, args.private_key,
                                              args.scratch_dir, expected_sha256=args.expected_sha256, passphrase=passphrase)
        elif args.command == "verify":
            result = verify_backup(args.archive)
        else:
            result = restore_backup(args.archive, args.destination)
    except BackupError as error:
        print(json.dumps({"status": "failed", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps({"status": "success", **result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
