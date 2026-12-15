# Back up and recover GateVision

Run these commands from the Java preview’s Flask `server` directory. First try a recovery drill with temporary fictional students.

```sh
.venv/bin/python -m unittest -v test_backup
```

One test saves roll 007 while a second enrollment is still in progress. The restored copy contains only 007. A **commit** makes a change permanent. SQLite may keep committed changes in a separate write-ahead log (WAL). The [SQLite backup API](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup) reads a consistent snapshot including those changes, even while Flask is running.

## Create and check a snapshot

For an authorized backup, use a private directory on an encrypted volume that supports hard links, such as an encrypted APFS volume. The example uses your home directory. Replace `attendance.sqlite3` with the active database path if you set `ATTENDANCE_DB`.

```sh
folder="$HOME/GateVisionBackups"
mkdir -p -m 700 "$folder"
stamp=$(date +%Y%m%d-%H%M%S)
snapshot="$folder/checkins-$stamp.sqlite3"
.venv/bin/python backup.py create attendance.sqlite3 "$snapshot"
.venv/bin/python backup.py verify "$snapshot"
```

Keep the snapshot and its `-sha256` file together. Verification compares the file’s SHA-256 digest, checks SQLite’s structure and checks that records reference existing students. The digest detects accidental file changes. Anyone who can replace both files can also replace the digest.

## Rehearse recovery

In the same terminal, restore into a fresh file. Choose another filename if it already exists.

```sh
.venv/bin/python backup.py restore "$snapshot" "$folder/recovery-$stamp.sqlite3"
```

The command verifies the copy and leaves the active database unchanged. For an actual recovery, stop Flask and any writers, preserve the current database and its sidecars, and review the recovered data and staff accounts privately. Set `ATTENDANCE_DB` to the recovered file before restarting the matching server version. Reconcile changes made since the snapshot, including any staff password or access changes. Stay offline during a drill to avoid sending queued events twice.

**Privacy.** These are unencrypted database files. They can include face embeddings, attendance records and staff password hashes. Device and session key files are stored separately. Keep all copies and keys out of Git and shared folders. Store a second encrypted copy under school control on another device, rehearse recovery, and expire old copies under the school’s retention schedule.
