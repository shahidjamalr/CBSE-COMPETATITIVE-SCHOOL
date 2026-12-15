"""Run with .venv/bin/python -m unittest -v test_dashboard in the server folder."""
import csv
import io
import os
import runpy
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

SERVER = Path(__file__).resolve().with_name("app.py")
CSV_URL = "/api/reports/attendance.csv"


class DashboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # app.py initializes SQLite on import. Isolate both its globals and its DB.
        with patch.dict(os.environ, ATTENDANCE_DB=str(Path(temp.name) / "test.sqlite3")), \
                patch.object(sys, "path", [str(SERVER.parent), *sys.path]):
            server = runpy.run_path(str(SERVER), run_name="dashboard_test_app")
        server["app"].testing = True
        self.client = server["app"].test_client()
        self.connect = server["connect"]

    def seed_history(self):
        with closing(self.connect()) as con, con:
            for roll, name, local in [
                ("01", "Alpha, Test", "2023-12-01 08:10:00"),
                ("02", "Beta", "2024-02-29 00:01:00"),
                ("03", "Gamma", "2024-03-01 23:59:00"),
            ]:
                utc = datetime.fromisoformat(local).astimezone(timezone.utc)
                con.execute("INSERT INTO students VALUES(?,?,?,?)", (
                    roll, name, "private-test-vector", utc.strftime("%Y-%m-%d %H:%M:%S")))
            con.execute("""INSERT INTO attendance (roll,attendance_date,marked_at)
                VALUES ('01','2024-02-29','2024-02-29 08:15:07')""")

    def test_tour_uses_only_its_own_sample_rows(self):
        self.seed_history()
        with self.client.get("/experience") as tour:
            self.assertEqual(tour.status_code, 200)
            self.assertEqual(tour.mimetype, "text/html")
            self.assertIn(b"GateVision", tour.data)
            self.assertIn(b"Fictional students", tour.data)
            self.assertNotIn(b"Alpha, Test", tour.data)
            self.assertNotIn(b"private-test-vector", tour.data)
            self.assertNotIn(b"/api/", tour.data)
            self.assertNotIn(b"getUserMedia", tour.data)
            with self.client.get("/experience?demo=1") as demo:
                self.assertEqual(demo.data, tour.data)

    def test_dashboard_links_to_optional_tour_in_current_mode(self):
        for suffix in ("", "?demo=1"):
            response = self.client.get("/dashboard" + suffix)
            self.assertEqual(response.status_code, 200)
            self.assertIn(f'href="/experience{suffix}"', response.get_data(as_text=True))

    def test_empty_roster(self):
        response = self.client.get("/api/dashboard")
        self.assertTrue(response.cache_control.no_store)
        data = response.get_json()
        self.assertFalse(data["demo"])
        self.assertEqual(data["date"], data["today"])
        self.assertRegex(data["time"], r"^\d\d:\d\d:\d\d$")
        self.assertEqual(data["rows"], [])
        self.assertEqual(len(data["trend"]), 30)
        self.assertTrue(all(d["total"] == d["present"] == 0 for d in data["trend"]))

    def test_roster_and_trend_start_on_local_enrollment_day(self):
        self.seed_history()
        response = self.client.get("/api/dashboard?date=2024-02-29")
        self.assertNotIn(b"private-test-vector", response.data)
        data = response.get_json()
        self.assertEqual(data["rows"], [
            {"roll": "01", "name": "Alpha, Test", "status": "Present",
             "marked_at": "2024-02-29 08:15:07"},
            {"roll": "02", "name": "Beta", "status": "Absent", "marked_at": ""},
        ])
        self.assertEqual(data["trend"][:-1], [
            {"date": (date(2024, 1, 31) + timedelta(days=i)).isoformat(), "total": 1, "present": 0}
            for i in range(29)])
        self.assertEqual(data["trend"][-1], {"date": "2024-02-29", "total": 2, "present": 1})
        next_day = self.client.get("/api/dashboard?date=2024-03-01").get_json()
        self.assertEqual(next_day["trend"][-1], {"date": "2024-03-01", "total": 3, "present": 0})

    def test_csv_agrees_with_dashboard(self):
        self.seed_history()
        response = self.client.get(CSV_URL + "?date=2024-02-29")
        self.assertTrue(response.cache_control.no_store)
        self.assertIn("attendance-2024-02-29.csv", response.headers["Content-Disposition"])
        rows = list(csv.reader(io.StringIO(response.data.decode("utf-8-sig"))))
        self.assertEqual(rows, [
            ["roll_number", "student_name", "status", "marked_at", "date"],
            ["01", "Alpha, Test", "Present", "2024-02-29 08:15:07", "2024-02-29"],
            ["02", "Beta", "Absent", "", "2024-02-29"],
        ])

    def test_dashboard_pages_render_selected_date_without_embeddings(self):
        self.seed_history()
        for route in ("/", "/dashboard", "/reports/attendance"):
            with self.subTest(route=route):
                response = self.client.get(route + "?date=2024-02-29")
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.cache_control.no_store)
                self.assertIn(b"Alpha, Test", response.data)
                self.assertIn(b"2024-02-29 08:15:07", response.data)
                self.assertNotIn(b"private-test-vector", response.data)

    def test_demo_pages_api_and_csv_use_only_sample_data(self):
        self.seed_history()
        with patch("sqlite3.connect", side_effect=AssertionError("demo touched SQLite")):
            for route in ("/", "/dashboard", "/reports/attendance"):
                response = self.client.get(route + "?demo=1")
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"Demo data", response.data)
                self.assertNotIn(b"Alpha, Test", response.data)
            data = self.client.get("/api/dashboard?demo=1").get_json()
            self.assertTrue(data["demo"])
            self.assertEqual(len(data["rows"]), 120)
            self.assertEqual(data["rows"][0]["roll"], "0001")
            self.assertEqual(sum(r["status"] == "Present" for r in data["rows"]), 111)
            self.assertEqual(data["trend"][-1]["present"], 111)
            prior = data["trend"][-2]
            query = {"date": prior["date"], "demo": 1}
            previous = self.client.get("/api/dashboard", query_string=query).get_json()
            self.assertEqual(previous["trend"][1:], data["trend"][:-1])
            csv_file = self.client.get(CSV_URL, query_string=query)
            self.assertIn("demo-attendance-", csv_file.headers["Content-Disposition"])
            rows = list(csv.DictReader(io.StringIO(csv_file.data.decode("utf-8-sig"))))
            self.assertEqual(len(rows), 120)
            self.assertEqual(sum(r["status"] == "Present" for r in rows), prior["present"])
            self.assertEqual([r["marked_at"] for r in rows],
                             [r["marked_at"] for r in previous["rows"]])

    def test_bad_dates_never_create_future_absences(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for route in ("/dashboard", "/reports/attendance", "/api/dashboard", CSV_URL):
            for day in ("", "2024-02-30", "20240301", "0001-01-01", tomorrow):
                with self.subTest(route=route, day=day):
                    response = self.client.get(route, query_string={"date": day})
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("error", response.get_json())

    def test_check_in_only_appears_once_after_movement(self):
        enrolled = self.client.post("/api/students/enroll", json={
            "roll": "007", "name": "Test", "embedding": [1] + [0] * 127})
        self.assertEqual(enrolled.status_code, 201)
        denied = self.client.post("/api/attendance", json={"roll": "007"})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.client.get("/api/dashboard").get_json()["rows"][0]["status"], "Absent")
        body = {"roll": "007", "movement_check": True}
        first = self.client.post("/api/attendance", json=body)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(self.client.post("/api/attendance", json=body).status_code, 200)
        data = self.client.get("/api/dashboard").get_json()
        self.assertEqual(data["rows"], [{"roll": "007", "name": "Test", "status": "Present",
                                         "marked_at": first.get_json()["time"]}])
        self.assertEqual(data["trend"][-1], {"date": data["today"], "present": 1, "total": 1})


if __name__ == "__main__":
    unittest.main()
