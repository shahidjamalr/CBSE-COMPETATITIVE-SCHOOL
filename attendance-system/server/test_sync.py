"""No camera, live database, AWS credentials or external network required."""
import io
import json
import os
import sys
import uuid
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import sync
else:
    import sync


KEY = "test-key-" * 4
STUDENT = dict(event_id="1"*32, kind="student", roll="004", name="Demo Student",
               created_at="2024-09-14 22:30:00")
CHECKIN = dict(event_id="2"*32, kind="checkin", roll="004", attendance_date="2024-09-15",
               marked_at="2024-09-15 08:07:06")


def notify(con, roll, day, marked):
    con.execute("INSERT INTO alerts VALUES(?,?,?)", (roll, day, marked))


class SyncTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "gate.sqlite3"
        self.gate = sqlite3.connect(self.path)
        self.addCleanup(self.gate.close)
        self.gate.execute("""CREATE TABLE students(roll TEXT PRIMARY KEY, name TEXT,
                                                   embedding TEXT, created_at TEXT)""")
        sync.init_gate(self.gate)
        self.office = sqlite3.connect(":memory:", check_same_thread=False)
        self.addCleanup(self.office.close)
        self.office.row_factory = sqlite3.Row
        self.office.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE students(roll TEXT PRIMARY KEY, name TEXT, created_at TEXT);
            CREATE TABLE attendance(roll TEXT REFERENCES students(roll), attendance_date TEXT,
                                    marked_at TEXT, UNIQUE(roll, attendance_date));
            CREATE TABLE alerts(roll TEXT, day TEXT, marked TEXT,
                                FOREIGN KEY(roll, day) REFERENCES attendance(roll, attendance_date));
        """)
        sync.init_office(self.office)

    def accept(self, event):
        with self.office:
            return sync.apply_event(self.office, event, notify)

    def queue(self):
        with self.gate:
            sync.enqueue_student(self.gate, "004", "Demo Student", STUDENT["created_at"])
            sync.enqueue_checkin(self.gate, "004", CHECKIN["attendance_date"], CHECKIN["marked_at"])

    def test_transactions_and_role_separation(self):
        with self.assertRaises(ValueError):
            sync.init_office(self.gate)
        with self.assertRaises(RuntimeError), self.gate:
            self.gate.execute("INSERT INTO students VALUES('004','Demo','private','2024-01-01 00:00:00')")
            sync.enqueue_student(self.gate, "004", "Demo", "2024-01-01 00:00:00")
            raise RuntimeError("rollback enrollment and event")
        self.assertEqual(0, sync.pending_count(self.gate))
        self.assertFalse(self.gate.execute("SELECT * FROM students").fetchall())
        self.accept(STUDENT)

        def fail(*args):
            notify(*args)
            raise RuntimeError("rollback attendance, message and receipt")

        with self.assertRaises(RuntimeError), self.office:
            sync.apply_event(self.office, CHECKIN, fail)
        self.assertFalse(self.office.execute("SELECT * FROM attendance").fetchall())
        self.assertFalse(self.office.execute("SELECT * FROM alerts").fetchall())
        self.assertEqual("accepted", self.accept(CHECKIN))

    def test_idempotency_and_conflict_detection(self):
        for event in (STUDENT, CHECKIN):
            self.assertEqual("accepted", self.accept(event))
            self.assertEqual("duplicate", self.accept(event))
            self.assertEqual("duplicate", self.accept(dict(event, event_id=uuid.uuid4().hex)))
        for event in (dict(STUDENT, roll="other"), dict(STUDENT, event_id="b"*32, name="Other"),
                      dict(CHECKIN, event_id="a"*32, marked_at="2024-09-15 08:33:44")):
            with self.assertRaises(ValueError):
                self.accept(event)
        self.assertEqual(1, self.office.execute("SELECT COUNT(*) FROM attendance").fetchone()[0])
        alerts = [tuple(r) for r in self.office.execute("SELECT * FROM alerts")]
        self.assertEqual([("004", "2024-09-15", "2024-09-15 08:07:06")], alerts)

    def test_invalid_records_never_create_receipts(self):
        for event in (None, [], {}, dict(STUDENT, kind=[]), dict(STUDENT, roll=1),
                      dict(STUDENT, event_id=None), dict(STUDENT, name="A\nB"),
                      dict(STUDENT, embedding=[0]*128), dict(STUDENT, photo="private"),
                      dict(STUDENT, created_at="2024-01-01T01:02:03Z"),
                      dict(STUDENT, created_at="9999-01-01 00:00:00"),
                      dict(CHECKIN, marked_at="2024-09-31 10:00:00"),
                      dict(CHECKIN, attendance_date="2024-09-16"), CHECKIN):
            with self.assertRaises(ValueError):
                self.accept(event)
        self.assertFalse(self.office.execute("SELECT * FROM sync_receipts").fetchall())
        self.accept(STUDENT)
        # Although enrolled on 14 September UTC, it was already 15 September at school.
        with self.assertRaises(ValueError):
            self.accept(dict(CHECKIN, attendance_date="2024-09-14", marked_at="2024-09-14 23:59:00"))

    def receiver(self, modes):
        """A real loopback server. Simulate a lost reply after the office commits."""
        test = self
        self.requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.requests.append((self.path, self.headers["Authorization"], payload))
                mode = modes.pop(0) if modes else "ok"
                if isinstance(mode, int):
                    self.send_response(mode)
                    self.send_header("Location", "/unexpected-redirect")
                    self.end_headers()
                    return
                result = test.accept(payload)
                if mode == "disconnect":
                    self.close_connection = True
                    return
                body = json.dumps({"event_id": payload["event_id"] if mode == "ok" else "bad",
                                   "status": result}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    def test_bootstrap_and_offline_replay(self):
        with self.gate:
            self.gate.execute("INSERT INTO students VALUES(?,?,?,?)",
                              ("004", "Demo Student", "private-vector", STUDENT["created_at"]))
            self.assertEqual(0, sync.pending_count(self.gate))
            sync.enqueue_checkin(self.gate, "004", CHECKIN["attendance_date"], CHECKIN["marked_at"])
            self.assertEqual(1, sync.bootstrap(self.gate))
            self.assertEqual(0, sync.bootstrap(self.gate))

        url = self.receiver(["ok", "disconnect", "wrong-ack"])
        with self.assertRaises(sync.SyncError):
            sync.drain(self.gate, url, KEY)
        self.assertEqual(1, sync.pending_count(self.gate))
        self.gate.close()
        gate = sqlite3.connect(self.path)
        self.addCleanup(gate.close)
        with self.assertRaises(sync.SyncError):
            sync.drain(gate, url, KEY)
        self.assertEqual(1, sync.pending_count(gate))
        self.assertEqual(1, sync.drain(gate, url, KEY))
        self.assertEqual(0, sync.pending_count(gate))
        self.assertEqual(["student", "checkin", "checkin", "checkin"],
                         [p["kind"] for _, _, p in self.requests])
        self.assertEqual(self.requests[1], self.requests[3])
        for path, auth, payload in self.requests:
            self.assertEqual("/api/sync", path)
            self.assertEqual("Bearer " + KEY, auth)
            self.assertEqual(set(STUDENT if payload["kind"] == "student" else CHECKIN), set(payload))
            self.assertNotIn("private-vector", str(payload))
        self.assertEqual(1, self.office.execute("SELECT count(*) FROM alerts").fetchone()[0])

    def test_http_errors_and_redirects_keep_data(self):
        self.queue()
        url = self.receiver([307, 403, 500])
        for status in (307, 403, 500):
            with self.assertRaisesRegex(sync.SyncError, str(status)):
                sync.drain(self.gate, url, KEY)
            self.assertEqual(2, sync.pending_count(self.gate))
        self.assertEqual(3, len(self.requests))
        self.assertEqual(2, sync.drain(self.gate, url, KEY))

    def test_one_conflict_does_not_block_other_students(self):
        with self.gate:
            sync.enqueue_student(self.gate, "003", "Student Three", STUDENT["created_at"])
        self.queue()
        url = self.receiver([409])
        with self.assertRaisesRegex(sync.SyncError, "review"):
            sync.drain(self.gate, url, KEY)
        self.assertEqual(1, sync.pending_count(self.gate))
        self.assertEqual("004", self.office.execute("SELECT roll FROM attendance").fetchone()[0])

    def test_explicit_origin_and_key_required_before_network(self):
        self.queue()
        for url in (None, "", "http://school.example", "http://localhost", "http://127.0.0.1.example",
                    "https://user:pass@office.example", "https://office.example?token=1",
                    "https://office.example/path", "https://office.example:0"):
            with self.assertRaises(ValueError):
                sync.drain(self.gate, url, KEY)
        for key in ("", None, "short", KEY + "\r\n"):
            with self.assertRaises(ValueError):
                sync.drain(self.gate, "https://office.example", key)
        self.assertEqual(2, sync.pending_count(self.gate))

    def test_tampered_queue_cannot_add_biometric_fields(self):
        with self.gate:
            sync.enqueue_student(self.gate, "004", "Demo Student", STUDENT["created_at"])
            self.gate.execute("UPDATE sync_outbox SET payload=?",
                              (json.dumps(dict(STUDENT, embedding=[0] * 128)),))
        with patch.object(sync, "_deliver") as deliver, self.assertRaises(sync.SyncError):
            sync.drain(self.gate, "https://office.example", KEY)
        deliver.assert_not_called()
        self.assertEqual(1, sync.pending_count(self.gate))

    def test_manual_cli_bootstrap_and_delivery(self):
        with self.gate:
            self.gate.execute("INSERT INTO students VALUES(?,?,?,?)",
                              ("004", "Demo Student", "local-vector", STUDENT["created_at"]))
        settings = dict(ATTENDANCE_DB=str(self.path), GATEVISION_OFFICE_URL=self.receiver([]),
                        GATEVISION_SYNC_KEY=KEY)
        with patch.dict(os.environ, settings), patch.object(sys, "stdout", new_callable=io.StringIO) as output:
            for command in ("status", "bootstrap", "once", "status"):
                with patch.object(sys, "argv", ["sync.py", command]):
                    if command == "once":
                        self.assertEqual([], self.requests)
                    sync.main()
        log = output.getvalue()
        self.assertIn("Queued 1 enrollments", log)
        self.assertIn("Delivered 1 events", log)
        self.assertTrue(log.rstrip().endswith("Pending events: 0"))
        for value in (KEY, "004", "Demo Student", "local-vector"):
            self.assertNotIn(value, log)
        self.assertEqual(1, len(self.requests))

    def test_worker_backoff_and_recovery(self):
        failure = sync.SyncError("office offline")
        with patch.object(sync, "drain", side_effect=[failure]*8 + [0, failure]), \
                patch.object(sync.time, "sleep", side_effect=[None]*9 + [KeyboardInterrupt]) as wait, \
                patch.object(sync.sys, "stderr"):
            with self.assertRaises(KeyboardInterrupt):
                sync.run(self.gate, "https://office.example", KEY)
        self.assertEqual([1, 2, 4, 8, 16, 32, 60, 60, 2, 1],
                         [entry.args[0] for entry in wait.call_args_list])


if __name__ == "__main__":
    unittest.main()
