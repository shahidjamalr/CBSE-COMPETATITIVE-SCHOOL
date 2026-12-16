"""Exercise the camera/API contract with artificial vectors and a fake clock."""
import os
import runpy
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch


SERVER = Path(__file__).with_name("app.py").resolve()
FIRST = [1, 0] + [0] * 126
SECOND = [0, 1] + [0] * 126
UNKNOWN = [0, 0, 1] + [0] * 125
AMBIGUOUS = [2 ** -.5, 2 ** -.5] + [0] * 126


class PassiveTests(unittest.TestCase):
    def load(self, mode="passive", **env):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # Run app.py from the sandbox so even the default database is temporary.
        script = Path(folder.name, "app.py")
        script.write_bytes(SERVER.read_bytes())
        with patch.dict(os.environ, clear=True, GATEVISION_LIVENESS=mode, **env), \
                patch.object(sys, "path", [str(SERVER.parent), *sys.path]):
            server = runpy.run_path(str(script), run_name="test_gate_app")
        server["app"].testing = True
        return server

    def setUp(self):
        self.server = self.load()
        self.client = self.server["app"].test_client()
        self.now = 0
        self.server["challenge"].clock = lambda: self.now
        keys = self.server["app"].extensions["gatevision_keys"]
        self.gate = {"Authorization": "Bearer " + keys["device"]}
        self.enroll = {"Authorization": "Bearer " + keys["enroll"]}
        for roll, probe in (("A", FIRST), ("B", SECOND)):
            response = self.client.post("/api/students/enroll", headers=self.enroll,
                json=dict(roll=roll, name="Test " + roll, embedding=probe, liveness="passive"))
            self.assertEqual(response.status_code, 201)

    def sample(self, at, score=.90, reset=False, **fields):
        self.now = at
        body = dict(embedding=FIRST, yaw=0, single_face=True, reset=reset, pad_score=score)
        body.update(fields)
        response = self.client.post("/api/matches", headers=self.gate, json=body)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertFalse(data["attendance_marked"])
        self.assertEqual("ticket" in data, data["phase"] == "PASSED")
        return data

    def pass_check(self, start=0, reset=True):
        for i in range(10):
            sample = self.sample(start + i / 5, reset=(reset and i == 0))
            self.assertEqual(sample["phase"], "SCANNING")
            self.assertEqual(sample["match"]["roll"], "A")
        return self.sample(start + 2)["ticket"]

    def submit(self, ticket, roll="A", **flags):
        return self.client.post("/api/attendance", headers=self.gate,
            json=dict(roll=roll, ticket=ticket, **(flags or {"passive_check": True})))

    def count(self, table="attendance"):
        with closing(self.server["connect"]()) as con:
            return con.execute("SELECT count(*) FROM " + table).fetchone()[0]

    def test_separate_database_and_no_fallback(self):
        self.assertEqual(self.server["DB_PATH"].name, "passive-pilot.sqlite3")
        self.assertFalse(self.server["DB_PATH"].with_name("attendance.sqlite3").exists())
        self.assertEqual(self.client.get("/health").json["liveness"], "passive")
        with self.assertRaisesRegex(RuntimeError, "GATEVISION_LIVENESS"):
            self.load(mode="none")
        with self.assertRaisesRegex(RuntimeError, "local gate"):
            self.load(GATEVISION_MODE="office")
        other = self.load(mode="motion")["app"]
        self.assertEqual(other.test_client().get("/health").json["liveness"], "motion")
        key = other.extensions["gatevision_keys"]["device"]
        response = other.test_client().post("/api/matches", headers={"Authorization": "Bearer " + key},
            json=dict(single_face=True, yaw=0, embedding=FIRST, pad_score=1, reset=True))
        self.assertEqual(response.status_code, 400)

    def test_pilot_cannot_reuse_an_existing_register_or_redirect_enrollment(self):
        pilot = self.server["DB_PATH"]
        self.assertEqual(self.load(ATTENDANCE_DB=str(pilot))["DB_PATH"], pilot)
        with self.assertRaisesRegex(RuntimeError, "belongs to the passive pilot"):
            self.load(mode="motion", ATTENDANCE_DB=str(pilot))
        other = self.load(mode="motion")
        with self.assertRaisesRegex(RuntimeError, "separate, empty"):
            self.load(ATTENDANCE_DB=str(other["DB_PATH"]))
        for mode in (None, "motion"):
            payload = dict(roll="C", name="Example", embedding=UNKNOWN)
            if mode:
                payload["liveness"] = mode
            response = self.client.post("/api/students/enroll", headers=self.enroll, json=payload)
            self.assertEqual(response.status_code, 409)
        self.assertEqual(self.count("students"), 2)

    def test_two_seconds_single_use_daily_deduplication_and_local_only(self):
        ticket = self.pass_check()
        self.assertEqual(self.count(), 0)
        first = self.submit(ticket)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(self.submit(ticket).status_code, 403)
        again = self.submit(self.pass_check(start=3))
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json["status"], "already_marked")
        self.assertEqual(again.json["time"], first.json["time"])
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.count("sync_outbox"), 0)
        self.assertEqual(self.count("notification_previews"), 0)

    def test_ticket_bound_to_identity_mode_and_freshness(self):
        self.assertEqual(self.submit(None).status_code, 403)
        for fields in (dict(roll="B"), dict(movement_check=True),
                       dict(passive_check=True, movement_check=True), dict(passive_check=1)):
            ticket = self.pass_check(self.now)
            self.assertEqual(self.submit(ticket, **fields).status_code, 403)
            self.assertEqual(self.submit(ticket).status_code, 403)
        ticket = self.pass_check(self.now)
        self.now += .81
        self.assertEqual(self.submit(ticket).status_code, 403)
        self.assertEqual(self.count(), 0)

    def test_busy_database_cancels_the_ticket(self):
        ticket = self.pass_check()
        with closing(self.server["connect"]()) as other:
            other.execute("BEGIN IMMEDIATE")
            self.assertEqual(self.submit(ticket).status_code, 503)
        self.assertEqual(self.submit(ticket).status_code, 403)
        self.assertEqual(self.count(), 0)

    def test_deadline_applies_to_scan_and_commit(self):
        for i in range(25):
            self.assertEqual(self.sample(i / 5, .89)["phase"], "RETRY")
        self.assertEqual(self.sample(5)["phase"], "TIMEOUT")
        self.assertEqual(self.sample(6)["phase"], "TIMEOUT")
        self.sample(7, .5, reset=True)
        ticket = self.pass_check(start=9.75, reset=False)
        self.now = 12
        self.assertEqual(self.submit(ticket).status_code, 403)
        self.assertEqual(self.count(), 0)

    def test_spoof_or_switch_requires_a_new_scan(self):
        self.sample(0)
        self.assertEqual(self.sample(.02, .20)["phase"], "REJECTED")
        self.assertEqual(self.sample(.3)["phase"], "REJECTED")
        self.assertEqual(self.sample(.5, reset=True)["phase"], "SCANNING")
        self.assertEqual(self.sample(.7, embedding=SECOND)["phase"], "REJECTED")
        unknown = self.sample(1, .01, embedding=UNKNOWN, reset=True)
        self.assertIsNone(unknown["match"])
        self.assertEqual(unknown["phase"], "REJECTED")
        self.assertEqual(self.count(), 0)

    def test_uncertainty_unknown_face_or_interruption_loses_progress(self):
        for fields in (dict(score=.89), dict(embedding=UNKNOWN), dict(embedding=AMBIGUOUS),
                       dict(single_face=False), dict(reset=True)):
            start = self.now
            for i in range(10):
                self.sample(start + i / 5, reset=i == 0)
            result = self.sample(start + 1.99, **fields)
            self.assertEqual(result["phase"], "SCANNING" if fields.get("reset") else "RETRY")
            self.assertEqual(self.sample(start + 2.2)["phase"], "SCANNING")
        ticket = self.pass_check(start=self.now)
        self.sample(self.now + .1, single_face=False)
        self.assertEqual(self.submit(ticket).status_code, 403)

    def test_ignore_bursts_require_ten_observations_and_restart_after_gap(self):
        for i in range(9):
            self.assertEqual(self.sample(i / 4)["phase"], "SCANNING")
            self.assertEqual(self.sample(i / 4 + .02)["phase"], "SCANNING")
        self.assertEqual(self.sample(2.25)["phase"], "PASSED")
        for i in range(10):
            self.sample(3 + i / 5, reset=i == 0)
        self.assertEqual(self.sample(5.7)["phase"], "SCANNING")

    def test_missing_invalid_or_untrusted_signals_never_authorize(self):
        payload = dict(embedding=FIRST, single_face=True, yaw=0, reset=False, pad_score=.99)
        for headers in ({}, self.enroll):
            self.assertEqual(self.client.post("/api/matches", headers=headers,
                json=payload).status_code, 401)
        invalid = [dict(pad_score=s) for s in
                   (None, True, "1", -1, 1.01, float("nan"), float("inf"))]
        for fields in invalid + [dict(reset=1), dict(yaw=float("nan")), dict(yaw=False), {}]:
            body = dict(payload, **fields)
            if not fields:
                del body["pad_score"]
            ticket = self.pass_check(self.now)
            response = self.client.post("/api/matches", headers=self.gate, json=body)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(self.submit(ticket).status_code, 403)
        self.assertEqual(self.count(), 0)


if __name__ == "__main__":
    unittest.main()
