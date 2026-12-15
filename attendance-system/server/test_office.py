"""Office tests always use synthetic students, temporary credentials and SQLite."""
import csv
import io
import os
import re
import secrets
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from flask import Flask

if __package__:
    from . import access, office
    from .test_access import sign_in
else:
    import access
    import office
    from test_access import sign_in

DAY = "2024-02-29"
SCAN = DAY + " 08:02:45"
MONTH = "/api/reports/monthly.csv?month=2024-02"
DETAIL = "/office?date=" + DAY + "&student=1"


class OfficeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.app = Flask(__name__)
        self.app.testing = True
        with closing(self.connect()) as con, con:
            con.execute("""CREATE TABLE students(
                roll TEXT PRIMARY KEY, name TEXT, created_at TEXT, embedding TEXT)""")
            con.execute("""CREATE TABLE attendance(
                roll TEXT, attendance_date TEXT, marked_at TEXT,
                UNIQUE(roll,attendance_date))""")
            con.executemany("INSERT INTO students VALUES(?,?,?,?)", [
                ("0001", "Student <A>", "2024-01-05 00:40:00", "SYNTHETIC-VECTOR"),
                ("@2", "=Demo", "2024-02-29 18:29:59", "SYNTHETIC-VECTOR"),
                ("0003", "Tomorrow", "2024-02-29 18:30:00", "SYNTHETIC-VECTOR")
            ])
            access.initialize(con)
            office.initialize(con)
            office.initialize(con)
        with patch.dict(os.environ, GATEVISION_SYNC_KEY=secrets.token_urlsafe(32),
                        GATEVISION_HTTPS="0"):
            access.install(self.app, self.connect, "office", self.path)
        office.install(self.app, self.connect, "office")
        self.client = self.app.test_client()

    def connect(self):
        con = sqlite3.connect(self.path / "office-test.sqlite3")
        con.execute("PRAGMA foreign_keys=ON")
        con.row_factory = sqlite3.Row
        return con

    def query(self, sql):
        with closing(self.connect()) as con:
            return [tuple(row) for row in con.execute(sql)]

    def scan(self):
        with closing(self.connect()) as con, con:
            con.execute("INSERT INTO attendance VALUES (?,?,?)", ("0001", DAY, SCAN))
            for _ in range(2):
                office.on_checkin(con, "0001", DAY, SCAN)

    def revision(self):
        html = self.client.get(DETAIL).get_data(as_text=True)
        return re.search('name="revision" value="([^"]*)"', html).group(1)

    def save(self, **data):
        if "revision" not in data:
            data["revision"] = self.revision()
        fields = dict(csrf_token=self.csrf, decision="Present", roll="0001", date=DAY,
                      time="08:10", reason="Verified paper register")
        fields.update(data)
        return self.client.post("/office/corrections", data=fields)

    def monthly(self):
        reply = self.client.get(MONTH)
        self.assertEqual(reply.status_code, 200)
        self.assertTrue(reply.cache_control.no_store)
        return list(csv.DictReader(io.StringIO(reply.data.decode("utf-8-sig"))))

    def test_protected_report_and_read_only_staff(self):
        self.assertEqual(self.client.get(DETAIL + "&demo=1").location, "/login")
        self.assertEqual(self.client.get(MONTH + "&demo=1").status_code, 401)
        self.scan()
        self.csrf = sign_in(self.client, role="viewer")
        html = self.client.get(DETAIL).get_data(as_text=True)
        self.assertIn("Viewer access", html)
        self.assertIn("Parent preview · Unsent", html)
        self.assertNotIn('action="/office/corrections', html)
        self.assertNotIn("SYNTHETIC-VECTOR", html)
        self.assertNotIn("Tomorrow", html)
        self.assertIn("Student &lt;A&gt;", html)
        self.assertEqual(self.save(revision="0/").status_code, 403)
        self.assertEqual(self.query("SELECT * FROM corrections"), [])
        rows = self.monthly()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["roll_number"], "0001")
        self.assertEqual(rows[0]["present_days"], "1")
        self.assertEqual(rows[1]["roll_number"], "'@2")
        self.assertEqual(rows[1]["student_name"], "'=Demo")
        self.assertEqual(rows[1]["present_days"], "0")
        self.assertEqual(rows[1]["through_date"], DAY)

    def test_original_correction_and_restore(self):
        self.scan()
        self.csrf = sign_in(self.client, username="pilot")
        self.assertEqual(self.query("SELECT COUNT(*) FROM notification_previews"), [(1,)])
        self.assertEqual(self.save(decision="Absent", reason="<test>").status_code, 303)
        self.assertEqual(self.query("SELECT * FROM effective_attendance"), [])
        self.assertEqual(self.monthly()[0]["present_days"], "0")
        html = self.client.get(DETAIL).get_data(as_text=True)
        self.assertIn("Preview on hold", html)
        self.assertIn("&lt;test&gt;", html)
        self.assertNotIn("Parent preview · Unsent", html)
        self.assertEqual(self.save().status_code, 303)
        adjusted = DAY + " 08:10:00"
        self.assertEqual(self.query("SELECT marked_at FROM effective_attendance"), [(adjusted,)])
        self.assertEqual(self.save(decision="Restore").status_code, 303)
        self.assertEqual(self.query("SELECT marked_at FROM effective_attendance"), [(SCAN,)])
        self.assertEqual(self.query("SELECT marked_at FROM attendance"), [(SCAN,)])
        self.assertEqual(self.query("SELECT previous_at,result_at,staff_name FROM corrections ORDER BY id"),
                         [(SCAN, None, "pilot"), (None, adjusted, "pilot"), (adjusted, SCAN, "pilot")])
        self.assertEqual(self.monthly()[0]["present_days"], "1")

    def test_late_arrival_never_erases_staff_decision(self):
        self.csrf = sign_in(self.client)
        initial = self.revision()
        self.assertEqual(self.save(revision=initial).status_code, 303)
        self.assertEqual(self.query("SELECT COUNT(*) FROM notification_previews"), [(0,)])
        self.assertEqual(self.save(revision=initial, decision="Absent").status_code, 409)
        prior = self.revision()
        self.scan()
        self.assertEqual(self.save(revision=prior, decision="Restore").status_code, 409)
        self.assertEqual(self.query("SELECT marked_at FROM effective_attendance"),
                         [(DAY + " 08:10:00",)])
        self.assertEqual(self.save(decision="Restore").status_code, 303)
        self.assertEqual(self.query("SELECT marked_at FROM effective_attendance"), [(SCAN,)])
        self.assertEqual(self.query("SELECT COUNT(*) FROM notification_previews"), [(1,)])

    def test_invalid_corrections_and_bad_report_dates(self):
        self.csrf = sign_in(self.client)
        for args in (dict(reason=" "), dict(reason="x"*301), dict(time="25:55"),
                     dict(time=""), dict(decision="bad"), dict(decision="Restore"),
                     dict(decision="Absent"), dict(date="2099-12-01"), dict(date="2024-02-30")):
            with self.subTest(args=args):
                self.assertEqual(self.save(**args).status_code, 400)
        self.assertEqual(self.save(csrf_token="wrong").status_code, 403)
        self.assertEqual(self.save(roll="0003").status_code, 404)
        self.assertEqual(self.query("SELECT * FROM corrections"), [])
        for month in ("2099-01", "2020-00", "no", "202401", ""):
            self.assertEqual(self.client.get("/api/reports/monthly.csv?month=" + month).status_code, 400)


if __name__ == "__main__":
    unittest.main()
