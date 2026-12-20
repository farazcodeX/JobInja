"""Create, verify, and safely restore JobInja persistent-data backups."""

import argparse
import json
import os
from pathlib import Path
import sys

from jobinja.backup import BackupError, create_backup, restore_backup, verify_backup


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
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            if not args.destination:
                raise BackupError("Set JOBINJA_BACKUP_DIR or pass --destination.")
            result = create_backup(args.data_dir, args.destination)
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
