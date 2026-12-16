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

if __package__:
    from .test_access import sign_in
else:
    from test_access import sign_in

SERVER = Path(__file__).resolve().with_name("app.py")
CSV_URL = "/api/reports/attendance.csv"


class DashboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # app.py initializes SQLite on import. Isolate both its globals and its DB.
        with patch.dict(os.environ, ATTENDANCE_DB=str(Path(temp.name) / "test.sqlite3"),
                        GATEVISION_STATE_DIR=temp.name, GATEVISION_MODE="gate",
                        GATEVISION_LIVENESS="motion", GATEVISION_HTTPS="0"), \
                patch.object(sys, "path", [str(SERVER.parent), *sys.path]):
            server = runpy.run_path(str(SERVER), run_name="dashboard_test_app")
        server["app"].testing = True
        self.connect = server["connect"]
        self.server = server
        self.client = server["app"].test_client()
        self.csrf = sign_in(self.client)
        self.enroll = {"Authorization": "Bearer " + server["app"].extensions["gatevision_keys"]["enroll"]}
        self.gate = {"Authorization": "Bearer " + server["app"].extensions["gatevision_keys"]["device"]}
        self.now = 1.0
        self.server["challenge"].clock = lambda: self.now
        self.probe = [1] + [0] * 127

    def seed_history(self):
        with closing(self.connect()) as con, con:
            for roll, name, local in [
                ("01", "Alpha, Test", "2023-12-01 08:10:00"),
                ("02", "Beta", "2024-02-29 00:01:00"),
                ("03", "Gamma", "2024-03-01 23:59:00"),
            ]:
                utc = datetime.fromisoformat(local).replace(tzinfo=self.server["IST"]).astimezone(timezone.utc)
                con.execute("INSERT INTO students VALUES(?,?,?,?)", (
                    roll, name, "private-test-vector", utc.strftime("%Y-%m-%d %H:%M:%S")))
            con.execute("""INSERT INTO attendance (roll,attendance_date,marked_at)
                VALUES ('01','2024-02-29','2024-02-29 08:15:07')""")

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
        tomorrow = (self.server["school_time"]().date() + timedelta(days=1)).isoformat()
        for route in ("/dashboard", "/reports/attendance", "/api/dashboard", CSV_URL):
            for day in ("", "2024-02-30", "20240301", "0001-01-01", tomorrow):
                with self.subTest(route=route, day=day):
                    response = self.client.get(route, query_string={"date": day})
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("error", response.get_json())

    def register(self):
        response = self.client.post("/api/students/enroll", headers=self.enroll,
            json={"roll": "007", "name": "Test", "embedding": self.probe})
        self.assertEqual(response.status_code, 201)

    def observation(self, yaw, **kwargs):
        self.now += .15
        payload = dict(embedding=self.probe, single_face=True, yaw=yaw)
        payload.update(kwargs)
        result = self.client.post("/api/matches", headers=self.gate, json=payload)
        self.assertEqual(result.status_code, 200)
        return result.get_json()

    def pass_challenge(self):
        phase = "CENTER"
        for i in range(9):
            result = self.observation({"LEFT": -.28, "RIGHT": .28}.get(phase, 0))
            phase = result["phase"]
            self.assertEqual("ticket" in result, i == 8)
            self.assertFalse(result["attendance_marked"])
        self.assertEqual(phase, "PASSED")
        return result["ticket"]

    def submit(self, token, roll="007"):
        return self.client.post("/api/attendance", headers=self.gate,
            json={"roll": roll, "movement_check": True, "ticket": token})

    def test_check_in_only_appears_once_after_movement(self):
        self.register()
        self.assertEqual(self.submit(None).status_code, 403)
        self.assertEqual(self.client.get("/api/dashboard").get_json()["rows"][0]["status"], "Absent")
        ticket = self.pass_challenge()
        first = self.submit(ticket)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(self.submit(ticket).status_code, 403)
        second = self.submit(self.pass_challenge())
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.get_json()["time"], first.get_json()["time"])
        data = self.client.get("/api/dashboard").get_json()
        self.assertEqual(data["rows"], [{"roll": "007", "name": "Test", "status": "Present",
                                         "marked_at": first.get_json()["time"]}])
        self.assertEqual(data["trend"][-1], {"date": data["today"], "present": 1, "total": 1})
        with closing(self.connect()) as con:
            self.assertEqual(con.execute("SELECT count(*) FROM notification_previews").fetchone()[0], 1)
            events = con.execute("SELECT payload FROM sync_outbox").fetchall()
            self.assertEqual(len(events), 2)
            for event in events:
                self.assertNotIn("embedding", event[0])

    def test_ticket_roll_expiry_and_interrupted_challenges(self):
        self.register()
        self.assertEqual(self.submit(self.pass_challenge(), "other").status_code, 403)
        ticket = self.pass_challenge()
        self.now += 4
        self.assertEqual(self.submit(ticket).status_code, 403)
        for _ in range(60):
            self.assertNotIn("ticket", self.observation(0))
        self.assertIsNone(self.observation(0, single_face=False)["match"])
        self.assertEqual(self.observation(0)["phase"], "CENTER")
        self.assertEqual(self.observation(0, embedding=[0, 1] + [0]*126)["reason"], "no_confident_match")
        self.assertEqual(self.observation(0)["phase"], "CENTER")
        self.now += 2
        self.assertEqual(self.observation(0)["phase"], "CENTER")
        self.assertEqual(self.client.get("/api/dashboard").get_json()["trend"][-1]["present"], 0)

    def test_enroll_key_and_input_validation(self):
        key = "/api/students/enroll"
        for headers in ({}, self.gate):
            self.assertEqual(self.client.post(key, headers=headers, json={}).status_code, 401)
        for vector in ([1e240]+[0]*127, [1]*128, [True]+[0]*127, [], [None]):
            self.assertEqual(self.client.post(key, headers=self.enroll,
                json=dict(roll="A", name="Lab", embedding=vector)).status_code, 400)
        self.register()
        self.assertEqual(self.client.post(key, headers=self.enroll,
            json=dict(roll="B", name="Another", embedding=self.probe)).status_code, 409)
        self.assertNotIn("enrolled_students", self.client.get("/health").get_json())
        self.assertEqual(self.client.get("/health", headers=self.gate).get_json()["enrolled_students"], 1)

    def test_correction_applies_to_all_staff_views(self):
        self.register()
        first = self.submit(self.pass_challenge()).get_json()
        day = first["date"]
        body = {"roll":"007", "date":day, "revision":"0/"+first["time"],
                "decision":"Absent", "reason":"Training example", "csrf_token":self.csrf}
        res = self.client.post("/office/corrections", data=body)
        self.assertEqual(res.status_code, 303)
        data = self.client.get("/api/dashboard").get_json()
        self.assertEqual(data["trend"][-1]["present"], 0)
        self.assertEqual(data["rows"][0]["status"], "Absent")
        self.assertIn(b"Absent", self.client.get(CSV_URL).data)
        with closing(self.connect()) as con:
            self.assertEqual(con.execute("SELECT marked_at FROM attendance").fetchone()[0], first["time"])

    def test_tour_and_lessons_do_not_require_staff_or_student_records(self):
        self.seed_history()
        guest = self.server["app"].test_client()
        self.assertEqual(guest.get("/api/dashboard").status_code, 401)
        self.assertEqual(guest.get("/dashboard").status_code, 302)
        with guest.get("/experience?demo=1") as page:
            self.assertIn(b"GateVision", page.data)
            self.assertNotIn(b"private-test-vector", page.data)
        for case in ("known", "unknown", "ambiguous", "still", "repeat", "multiple"):
            page = guest.get("/learn?case=" + case)
            self.assertEqual(page.status_code, 200)
            self.assertNotIn(b"Alpha, Test", page.data)
            self.assertNotIn(b"private-test-vector", page.data)
        self.assertEqual(guest.get("/learn?case=bad").status_code, 400)


if __name__ == "__main__":
    unittest.main()
