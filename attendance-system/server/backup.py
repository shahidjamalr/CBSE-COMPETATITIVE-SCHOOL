"""Create, verify and restore GateVision SQLite snapshots without starting Flask."""
import argparse
import hashlib
import os
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def companion(path):
    return path.with_name(path.name + "-sha256")


def require_standalone(path):
    # A leftover journal with this name could change a newly restored file.
    for suffix in ("-wal", "-shm", "-journal"):
        if os.path.lexists(str(path) + suffix):
            raise ValueError("SQLite sidecar found. Use a fresh path for recovery.")


def readonly(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Input must be an existing regular file.")
    # A typo in the input path must never initialize an empty database.
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)


def check_database(path):
    with closing(readonly(path)) as con:
        con.execute("PRAGMA trusted_schema = OFF")
        if con.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity check failed.")
        if con.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Broken database relationship detected.")
        required = {
            "students": {"roll", "name", "created_at"},
            "attendance": {"roll", "attendance_date", "marked_at"},
        }
        for table, fields in required.items():
            columns = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
            if not fields.issubset(columns):
                raise ValueError("This is not a GateVision server database.")


def verify(snapshot):
    """Check a frozen snapshot against its companion digest and database rules."""
    snapshot = Path(snapshot)
    require_standalone(snapshot)
    if snapshot.is_symlink() or not snapshot.is_file():
        raise ValueError("Snapshot missing or not a regular file.")
    digest = companion(snapshot)
    if digest.is_symlink() or not digest.is_file() or digest.stat().st_size > 66:
        raise ValueError("Missing or invalid -sha256 file. Keep both files together.")
    expected = digest.read_text(encoding="ascii").strip()
    if checksum(snapshot) != expected:
        raise ValueError("Snapshot checksum mismatch.")
    check_database(snapshot)


def copy_database(source, destination, *, restore=False):
    """Publish a complete, checked file, failing if the destination exists."""
    source, destination = Path(source), Path(destination)
    if os.path.lexists(destination) or os.path.lexists(companion(destination)):
        raise FileExistsError("Choose a new output filename. Existing files are protected.")
    require_standalone(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".gatevision-") as folder:
        staged = Path(folder) / "snapshot.sqlite3"
        staged.touch(mode=0o600)
        if restore:
            verify(source)
            shutil.copyfile(source, staged)
            if checksum(staged) != companion(source).read_text(encoding="ascii").strip():
                raise ValueError("Restored copy failed verification.")
            check_database(staged)
        else:
            # The SQLite API includes committed pages still in the live WAL.
            deadline = time.monotonic() + 120

            def progress(status, remaining, total):
                if time.monotonic() > deadline:
                    raise TimeoutError("Database busy. Try during a quiet period.")

            with closing(readonly(source)) as live, closing(sqlite3.connect(staged)) as out:
                live.backup(out, pages=256, progress=progress, sleep=0.1)
                if out.execute("PRAGMA journal_mode = DELETE").fetchone() != ("delete",):
                    raise ValueError("Could not make a standalone snapshot.")
            # macOS can retain the WAL index after switching to DELETE mode.
            # Only the closed, private staging copy can have this file removed.
            Path(str(staged) + "-shm").unlink(missing_ok=True)
            companion(staged).touch(mode=0o600)
            companion(staged).write_text(checksum(staged) + "\n", encoding="ascii")
            verify(staged)

        # Stage on the destination volume. Hard links publish without replacing
        # another file, even if it appeared while SQLite was making the backup.
        require_standalone(destination)
        if not restore:
            os.link(companion(staged), companion(destination))
        try:
            os.link(staged, destination)
        except OSError:
            if not restore:
                companion(destination).unlink()
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("create", "restore"):
        cmd = commands.add_parser(action)
        cmd.add_argument("source", type=Path)
        cmd.add_argument("destination", type=Path, help="New filename in an existing directory")
    commands.add_parser("verify").add_argument("source", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "verify":
            verify(args.source)
            print("Checksum, SQLite integrity and references verified.")
        else:
            restoring = args.command == "restore"
            copy_database(args.source, args.destination, restore=restoring)
            if restoring:
                print("Verified recovery copy created. The active database is unchanged.")
            else:
                print("Verified snapshot created. Keep the snapshot and -sha256 files together.")
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Backup operation failed. {exc}\n")


if __name__ == "__main__":
    main()
