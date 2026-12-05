# M3 JSON storage

M3 persists application metadata, downloaded resume references, extracted text, evaluation results, and processing issues in a versioned UTF-8 JSON snapshot.

## Implementation and decisions

- `jobinja/storage.py` registers by source, posting ID, and application ID. Repeat registration returns the existing record. Separate postings keep separate records.
- A successful step saves its payload and advances one checkpoint. A failure or manual review outcome records a reason alongside the last successful checkpoint. A successful retry clears the issue. Evaluation data must belong to the same posting.
- One active run holds a POSIX advisory file lock. Readers see a complete old or new snapshot while the writer writes and syncs a temporary file before atomic replacement. Invalid snapshots stop writes rather than being replaced with an empty store.
- `tests/test_storage.py` exercises the pipeline state and real lock contention from a second process. The README documents registration, advancement, and retries. The roadmap tracks M3, and `.gitignore` excludes the recommended data directory. No dependencies were added.

## Acceptance and tests

Ran `python -m pip check` and `python -m pytest -q`. Dependency checks passed and all 34 tests passed, including seven M3 tests.

| Acceptance criterion | Result |
| --- | --- |
| Persist across runs and reject duplicate records | Reopened the store and reused the saved record. The same application ID on a different posting remained separate. |
| Retry failed work and retain review history until progress resumes | Preserved the successful extraction after a provider failure, then advanced to evaluation and export. A review issue preserved the download checkpoint. |
| Protect the snapshot | Simulated a failed atomic replacement and verified that the previous snapshot survived and a later write succeeded. Invalid schema blocked writes. |
| Prevent overlapping runs | A second process got a busy result while the first held the lock and could acquire it when the first exited its run. |

## Limitations and handoff

The store is intended for one machine and a private local directory. POSIX locking and atomic replacement were tested on Linux. Network filesystems and power-loss durability were outside these checks. Checkpoints record successful file or provider work after it completes. An interruption between the work and its checkpoint can require repeating that stage.

Branch `feat/m3-json-storage` starts from `c31669d`, the merge of M2 into main. The closure report records the final SHA and remote verification. M4 can generate the Persian workbook from saved records with synthetic CVs.
