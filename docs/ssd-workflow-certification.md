# SSD and recording workflow certification

## Implemented behaviour

- Host bridge lists mounted volumes (`/Volumes`) and probes media with ffprobe.
- Import copies into a shared inbox, then the API copies into local storage and
  queues `detect_moments`; originals are never modified or deleted.
- Path escape outside the mount is refused; unreadable files are skipped, not
  fatal; a missing bridge returns a clear `how_to` error.
- Cycle 4 additions: files modified within 5 s are reported `incomplete`
  (recording still being written); each file gets a cheap `fingerprint`
  (size + mtime) and identical files are reported under `duplicates`.
- `require_disk` guards uploads/imports against exhaustion.

## Verification

- `tests/unit/test_ssd.py`: 5 passed — list/probe, import copy, escape refusal,
  bridge-down error, in-progress + duplicate detection.
- Filesystem-level only. No physical SSD was attached this cycle.

## Open items (honest)

- Incremental scan state and resumable processing across restarts are not
  persisted; each scan re-lists the volume.
- Content hashing (sha256) is not used; fingerprint is size+mtime and can miss
  renamed-but-identical files.
- Disconnected-drive reconnection, renamed/moved files and corrupted-media
  recovery are reported as errors/skips but have no hardware test.
- Physical-device certification remains open.

Reproduce:

```sh
.venv/bin/python -m pytest tests/unit/test_ssd.py -q
```
