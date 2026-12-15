"""Exercise recovery in private temporary directories with fictional records."""
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

if __package__:
    from . import backup
else:
    import backup


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.live = self.root / "gate #1.sqlite3"
        self.snapshot = self.root / "morning.sqlite3"
        self.restored = self.root / "recovered.sqlite3"
        self.db = sqlite3.connect(self.live)
        self.addCleanup(self.db.close)
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA wal_autocheckpoint=0;
            CREATE TABLE students(roll TEXT PRIMARY KEY,name TEXT,created_at TEXT,embedding TEXT);
            CREATE TABLE attendance(roll TEXT REFERENCES students(roll),attendance_date TEXT,marked_at TEXT);
            CREATE TABLE staff(username TEXT, password_hash TEXT);
            INSERT INTO staff VALUES ('teacher', 'test-only');
            INSERT INTO students VALUES ('007','Fictional','2026-12-16 00:00:00','mock-vector');
            INSERT INTO attendance VALUES ('007','2026-12-16','2026-12-16 08:15:10');
        """)

    def run_command(self, *args):
        process = subprocess.run([sys.executable, backup.__file__, *args],
                                 capture_output=True, text=True, check=True)
        self.assertNotIn("Fictional", process.stdout + process.stderr)
        self.assertNotIn("mock-vector", process.stdout + process.stderr)

    def test_wal_restore_retains_committed_rows_only_and_leaves_source_intact(self):
        self.db.execute("INSERT INTO students VALUES ('008','Unsaved',NULL,NULL)")
        self.assertTrue(Path(str(self.live) + "-wal").exists())
        self.run_command("create", self.live, self.snapshot)
        self.db.commit()
        self.run_command("verify", self.snapshot)
        self.run_command("restore", self.snapshot, self.restored)
        self.assertEqual(self.db.execute("SELECT count(*) FROM students").fetchone(), (2,))
        self.assertFalse(backup.companion(self.restored).exists())
        for path in (self.snapshot, backup.companion(self.snapshot), self.restored):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        with closing(sqlite3.connect(self.restored)) as db:
            self.assertEqual(db.execute("SELECT roll,embedding FROM students").fetchall(),
                             [("007", "mock-vector")])
            self.assertEqual(db.execute("SELECT marked_at FROM attendance").fetchone(),
                             ("2026-12-16 08:15:10",))
            self.assertEqual(db.execute("SELECT username FROM staff").fetchone(), ("teacher",))
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])

    def test_refuses_existing_outputs_dangling_symlinks_and_sidecars(self):
        backup.copy_database(self.live, self.snapshot)
        with self.assertRaises(FileExistsError):
            backup.copy_database(self.snapshot, self.live, restore=True)
        with self.assertRaises(FileExistsError):
            backup.copy_database(self.live, self.snapshot)
        self.restored.symlink_to(self.root / "missing")
        with self.assertRaises(FileExistsError):
            backup.copy_database(self.snapshot, self.restored, restore=True)
        self.restored.unlink()
        for suffix in ("-wal", "-shm", "-journal", "-sha256"):
            with self.subTest(suffix=suffix):
                old = Path(str(self.restored) + suffix)
                old.write_bytes(b"untouched")
                with self.assertRaises((ValueError, FileExistsError)):
                    backup.copy_database(self.snapshot, self.restored, restore=True)
                self.assertEqual(old.read_bytes(), b"untouched")
                old.unlink()
        self.assertFalse(self.restored.exists())

    def test_digest_rejects_silent_changes_even_with_valid_sqlite_structure(self):
        backup.copy_database(self.live, self.snapshot)
        original = self.snapshot.read_bytes()
        self.assertIn(b"Fictional", original)
        self.snapshot.write_bytes(original.replace(b"Fictional", b"Different"))
        backup.check_database(self.snapshot)
        with self.assertRaisesRegex(ValueError, "checksum"):
            backup.copy_database(self.snapshot, self.restored, restore=True)
        self.assertFalse(self.restored.exists())
        backup.companion(self.snapshot).unlink()
        with self.assertRaisesRegex(ValueError, "sha256"):
            backup.verify(self.snapshot)

    def test_missing_input_unrelated_database_and_broken_reference_rejected(self):
        missing = self.root / "missing.sqlite3"
        with self.assertRaises(ValueError):
            backup.copy_database(missing, self.snapshot)
        self.assertFalse(missing.exists())
        with closing(sqlite3.connect(missing)) as other:
            other.execute("CREATE TABLE items (id INTEGER)")
        with self.assertRaisesRegex(ValueError, "GateVision"):
            backup.copy_database(missing, self.snapshot)
        self.db.execute("INSERT INTO attendance VALUES ('missing','2026-12-16','08:45')")
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "relationship"):
            backup.copy_database(self.live, self.snapshot)
        self.assertFalse(self.snapshot.exists())
        self.assertFalse(backup.companion(self.snapshot).exists())
        self.assertFalse(list(self.root.glob(".gatevision-*")))


if __name__ == "__main__":
    unittest.main()
