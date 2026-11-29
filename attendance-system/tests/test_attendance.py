import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from attendance import (add_parent_contact, add_student, backup_database, combine_samples, connect,
                        correct_attendance, enroll, identify, import_roster,
                        manual_check_in, mark, roster_rows, scan_camera, students)


class AttendanceTests(unittest.TestCase):
    def test_camera_scan_requires_liveness_verifier(self):
        with self.assertRaisesRegex(RuntimeError, "liveness verifier"):
            scan_camera(None, None, 0, 0.5)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = connect(Path(self.temp.name) / "test.db")

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_match_rejects_unknown_and_ambiguous(self):
        enroll(self.db, "S01", "A", "10", [1, 0, 0])
        enroll(self.db, "S02", "B", "10", [0, 1, 0])
        roster = students(self.db)
        self.assertEqual(identify([0.99, 0.01, 0], roster)[0], "S01")
        self.assertIsNone(identify([0, 0, 1], roster))
        self.assertIsNone(identify([1, 1, 0], roster))

    def test_once_per_day_and_delete_removes_records(self):
        enroll(self.db, "S01", "A", "10", [1, 0])
        time = datetime(2026, 11, 28, 9, 0, tzinfo=timezone.utc)
        self.assertTrue(mark(self.db, "S01", 0.88, time))
        self.assertFalse(mark(self.db, "S01", 0.91, time))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM attendance").fetchone()[0], 1)
        with self.db:
            self.db.execute("DELETE FROM students WHERE student_id = ?", ("S01",))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM attendance").fetchone()[0], 0)

    def test_duplicate_id_is_rejected(self):
        enroll(self.db, "S01", "A", "10", [1, 0])
        with self.assertRaisesRegex(ValueError, "already has a face enrollment"):
            enroll(self.db, "S01", "Other", "10", [0, 1])

    def test_correction_requires_reason_and_is_audited(self):
        enroll(self.db, "S01", "A", "10", [1, 0])
        with self.assertRaises(ValueError):
            correct_attendance(self.db, "S01", "2026-11-28", True, " ")
        correct_attendance(self.db, "S01", "2026-11-28", True, "Paper register")
        self.assertEqual(self.db.execute("SELECT score FROM attendance").fetchone()[0], -1)
        correct_attendance(self.db, "S01", "2026-11-28", False, "Entered in error")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM attendance").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit").fetchone()[0], 2)

    def test_three_samples_and_duplicate_identity(self):
        feature = combine_samples([[1, 0, 0], [0.95, 0.1, 0], [0.9, -0.1, 0]])
        enroll(self.db, "S01", "A", "10-A", feature)
        with self.assertRaisesRegex(ValueError, "already enrolled"):
            enroll(self.db, "S02", "A again", "10-A", [1, 0, 0])
        with self.assertRaisesRegex(ValueError, "differ too much"):
            combine_samples([[1, 0], [0, 1], [1, 0]])

    def test_backup_is_consistent_and_does_not_overwrite(self):
        enroll(self.db, "S01", "A", "10-A", [1, 0])
        backup = Path(self.temp.name) / "backups" / "copy.db"
        backup_database(self.db, backup)
        with sqlite3.connect(backup) as copy:
            self.assertEqual(copy.execute("SELECT name FROM students").fetchone()[0], "A")
            self.assertEqual(copy.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        with self.assertRaises(FileExistsError):
            backup_database(self.db, backup)

    def test_roster_import_is_atomic_and_manual_check_in_is_unique(self):
        rows = [{"student_id": "A1", "name": "Asha", "class_name": "10-A"},
                {"student_id": "B2", "name": "Bina", "class_name": "10-A"}]
        self.assertEqual(import_roster(self.db, rows), (2, 0))
        self.assertEqual(import_roster(self.db, rows), (0, 2))
        self.assertEqual(len(roster_rows(self.db)), 2)
        self.assertEqual(len(students(self.db)), 0)
        with self.assertRaises(ValueError):
            import_roster(self.db, [rows[0], {**rows[1], "name": "Wrong"}])
        self.assertTrue(manual_check_in(self.db, "A1", "2026-11-29"))
        self.assertFalse(manual_check_in(self.db, "A1", "2026-11-29"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit").fetchone()[0], 1)
        enroll(self.db, "A1", "Asha", "10-A", [1, 0])
        self.assertEqual(len(students(self.db)), 1)
        with self.assertRaisesRegex(ValueError, "match the roster"):
            enroll(self.db, "B2", "Different name", "10-A", [0, 1])

    def test_migration_preserves_old_attendance_and_creates_backup(self):
        path = Path(self.temp.name) / "old.db"
        with sqlite3.connect(path) as old:
            old.executescript("""CREATE TABLE students (
                student_id TEXT PRIMARY KEY, name TEXT NOT NULL,
                class_name TEXT NOT NULL, embedding BLOB NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE attendance (student_id TEXT NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
                day TEXT NOT NULL, marked_at TEXT NOT NULL, score REAL NOT NULL, PRIMARY KEY(student_id,day));
                CREATE TABLE audit (id INTEGER PRIMARY KEY, student_id TEXT NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
                day TEXT NOT NULL, action TEXT NOT NULL, at TEXT NOT NULL, note TEXT NOT NULL);""")
            old.execute("INSERT INTO students VALUES (?,?,?,?,?)", ("A1", "Asha", "10-A", b"1234", "2026-11-01"))
            old.execute("INSERT INTO attendance VALUES (?,?,?,?)", ("A1", "2026-11-28", "2026-11-28T09:00:00", 0.8))
        with connect(path) as migrated:
            add_student(migrated, "B2", "Bina", "10-A")
            self.assertEqual(migrated.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(migrated.execute("SELECT COUNT(*) FROM attendance").fetchone()[0], 1)
            self.assertEqual(migrated.execute("SELECT COUNT(*) FROM students").fetchone()[0], 2)
        self.assertEqual(len(list((path.parent / "backups").glob("before-roster-migration-*.db"))), 1)

    def test_parent_alerts_are_queued_once_and_canceled_on_correction(self):
        add_student(self.db, "A1", "Asha", "10-A")
        with self.assertRaisesRegex(ValueError, "consent"):
            add_parent_contact(self.db, "A1", "Mother", "9876543210", False)
        add_parent_contact(self.db, "A1", "Mother", "9876543210", True)
        add_parent_contact(self.db, "A1", "Father", "+919876543211", True)
        when = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)
        self.assertTrue(mark(self.db, "A1", 0.8, when))
        self.assertFalse(mark(self.db, "A1", 0.8, when))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM notification_outbox").fetchone()[0], 2)
        correct_attendance(self.db, "A1", "2026-11-29", False, "Incorrect match")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM notification_outbox WHERE status='canceled'").fetchone()[0], 2)
        self.assertTrue(manual_check_in(self.db, "A1", "2026-11-29"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM notification_outbox WHERE status='queued'").fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM notification_outbox").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
