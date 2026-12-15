"""One-way attendance sync. The gate and office each own a separate SQLite file."""
import argparse
import hashlib
import http.client
import json
import os
import re
import sqlite3
import ssl
import sys
import time
import uuid
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

IST = timedelta(hours=5, minutes=30)
FIELDS = {
    "student": {"event_id", "kind", "roll", "name", "created_at"},
    "checkin": {"event_id", "kind", "roll", "attendance_date", "marked_at"},
}


def init_gate(con):
    con.execute("""CREATE TABLE IF NOT EXISTS sync_outbox (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL,
        roll TEXT NOT NULL,
        day TEXT NOT NULL,
        payload TEXT NOT NULL,
        UNIQUE(kind, roll, day)
    )""")


def init_office(con):
    if any(row[1].lower() == "embedding" for row in con.execute("PRAGMA table_info(students)")):
        raise ValueError("Office sync needs a separate, non-biometric database")
    con.execute("""CREATE TABLE IF NOT EXISTS sync_receipts (
        event_id TEXT PRIMARY KEY,
        digest TEXT NOT NULL
    )""")


def _timestamp(value):
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None and stamp.isoformat(" ", timespec="seconds") == value:
            return stamp
    except (TypeError, ValueError):
        pass
    raise ValueError("Expected YYYY-MM-DD HH:MM:SS")


def _validate(event):
    if not isinstance(event, dict) or not isinstance(event.get("kind"), str):
        raise ValueError("Missing sync event type")
    if event.keys() != FIELDS.get(event["kind"]):
        raise ValueError("Unexpected sync fields")
    if not all(isinstance(v, str) for v in event.values()):
        raise ValueError("All sync fields must be strings")
    if not re.fullmatch("[0-9a-f]{32}", event["event_id"]):
        raise ValueError("Invalid event identifier")
    for field, limit in (("roll", 80), ("name", 120)):
        if field in event:
            text = event[field]
            if not 1 <= len(text) <= limit or text.strip() != text or not text.isprintable():
                raise ValueError("Invalid student details")
    if event["kind"] == "student":
        return _timestamp(event["created_at"])
    stamp = _timestamp(event["marked_at"])
    if event["attendance_date"] != stamp.date().isoformat():
        raise ValueError("Check-in date differs from local timestamp")
    return stamp


def _encode(event):
    return json.dumps(event, sort_keys=True, separators=(",", ":"))


def _enqueue(con, event):
    """Use the same transaction as the local enrollment or check-in."""
    event["event_id"] = uuid.uuid4().hex
    _validate(event)
    key = (event["kind"], event["roll"], event.get("attendance_date", ""))
    inserted = con.execute("""INSERT INTO sync_outbox (kind,roll,day,payload)
        VALUES(?,?,?,?) ON CONFLICT(kind,roll,day) DO NOTHING""", (*key, _encode(event)))
    if not inserted.rowcount:
        existing = json.loads(con.execute(
            "SELECT payload FROM sync_outbox WHERE kind=? AND roll=? AND day=?", key).fetchone()[0])
        event["event_id"] = existing["event_id"]
        if existing != event:
            raise ValueError("Conflicting queued event")
    return event["event_id"]


def enqueue_student(con, roll, name, created_at):
    return _enqueue(con, dict(kind="student", roll=roll, name=name, created_at=created_at))


def enqueue_checkin(con, roll, attendance_date, marked_at):
    return _enqueue(con, dict(kind="checkin", roll=roll, attendance_date=attendance_date,
                              marked_at=marked_at))


def pending_count(con):
    return con.execute("SELECT count(*) FROM sync_outbox").fetchone()[0]


def bootstrap(con):
    """Explicitly queue pre-existing roster entries. No history or embeddings."""
    if not con.in_transaction:
        con.execute("BEGIN IMMEDIATE")
    before = pending_count(con)
    for row in con.execute("SELECT roll,name,created_at FROM students ORDER BY roll"):
        enqueue_student(con, *row)
    return pending_count(con) - before


def apply_event(con, payload, on_checkin=None):
    """Apply a validated event inside the caller's transaction. Commit before replying."""
    stamp = _validate(payload)
    student = payload["kind"] == "student"
    identity, roll = payload["event_id"], payload["roll"]
    digest = hashlib.sha256(_encode(payload).encode()).hexdigest()
    # Lock before checking receipts, including when two workers retry in parallel.
    if not con.in_transaction:
        con.execute("BEGIN IMMEDIATE")
    receipt = con.execute("SELECT digest FROM sync_receipts WHERE event_id=?", (identity,)).fetchone()
    if receipt:
        if receipt[0] != digest:
            raise ValueError("Event ID already used with different content")
        return "duplicate"

    now = datetime.utcnow()
    if stamp > now + (timedelta() if student else IST) + timedelta(minutes=5):
        raise ValueError("Gate timestamp is in the future")
    row = con.execute("SELECT name,created_at FROM students WHERE roll=?", (roll,)).fetchone()
    status = "accepted"
    if student:
        details = (payload["name"], payload["created_at"])
        if not row:
            con.execute("INSERT INTO students(roll,name,created_at) VALUES(?,?,?)", (roll, *details))
        elif tuple(row) != details:
            raise ValueError("Enrollment conflicts with existing roll")
        else:
            status = "duplicate"
    else:
        day, marked = payload["attendance_date"], payload["marked_at"]
        if not row:
            raise ValueError("Enrollment must arrive before check-in")
        if (_timestamp(row[1]) + IST).date() > stamp.date():
            raise ValueError("Check-in predates enrollment")
        previous = con.execute("SELECT marked_at FROM attendance WHERE roll=? AND attendance_date=?",
                               (roll, day)).fetchone()
        if previous:
            if previous[0] != marked:
                raise ValueError("Check-in conflicts with existing time")
            status = "duplicate"
        else:
            con.execute("INSERT INTO attendance(roll,attendance_date,marked_at) VALUES(?,?,?)",
                        (roll, day, marked))
            if on_checkin is not None:
                on_checkin(con, roll, day, marked)
    con.execute("INSERT INTO sync_receipts(event_id,digest) VALUES(?,?)", (identity, digest))
    return status


class SyncError(Exception):
    """A failed delivery. Messages must never contain the student record or key."""


class RejectedEvent(SyncError):
    """One row conflicts. Allow other records to continue."""


def _target(base_url, key):
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]{32,256}", key):
        raise ValueError("Set GATEVISION_SYNC_KEY to a random 32–256 character printable ASCII key without spaces")
    if not isinstance(base_url, str) or not re.fullmatch(r"https?://[a-zA-Z0-9.-]+(?::[0-9]+)?/?", base_url):
        raise ValueError("Set GATEVISION_OFFICE_URL to an HTTPS origin without credentials or path")
    target = urlsplit(base_url)
    if target.scheme == "http" and target.hostname != "127.0.0.1":
        raise ValueError("Plain HTTP is only allowed for 127.0.0.1 tests")
    if target.port == 0:
        raise ValueError("Invalid port")
    return target


def _deliver(target, key, event):
    # http.client does not follow redirects. Verify certificates and hostnames for HTTPS.
    if target.scheme == "https":
        conn = http.client.HTTPSConnection(target.hostname, target.port, timeout=8,
                                           context=ssl.create_default_context())
    else:
        conn = http.client.HTTPConnection(target.hostname, target.port, timeout=8)
    try:
        conn.request("POST", "/api/sync", body=_encode(event).encode(), headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + key})
        response = conn.getresponse()
        if response.status in (400, 409, 422):
            raise RejectedEvent(f"Office rejected a record (HTTP {response.status})")
        if response.status not in (200, 201):
            raise SyncError(f"Office returned HTTP {response.status}")
        body = response.read(4097)
        if len(body) > 4096:
            raise SyncError("Unexpected response size")
        receipt = json.loads(body)
        if (not isinstance(receipt, dict) or receipt.get("event_id") != event["event_id"]
                or receipt.get("status") not in ("accepted", "duplicate")):
            raise SyncError("Missing matching office receipt")
    except (http.client.HTTPException, OSError, ValueError, RecursionError):
        raise SyncError("Office connection or response failed") from None
    finally:
        conn.close()


def drain(con, base_url, key):
    """Send a snapshot of the backlog, with enrollments first. Never hold a lock over HTTP."""
    if con.in_transaction:
        raise ValueError("Commit local records before delivering")
    target = _target(base_url, key)
    rows = con.execute("SELECT seq FROM sync_outbox ORDER BY kind='student' DESC,seq").fetchall()
    sent = rejected = 0
    for (seq,) in rows:
        row = con.execute("SELECT payload FROM sync_outbox WHERE seq=?", (seq,)).fetchone()
        if row is None:
            continue
        try:
            event = json.loads(row[0])
            _validate(event)
            _deliver(target, key, event)
        except (RejectedEvent, ValueError, RecursionError):
            rejected += 1
            continue
        with con:
            sent += con.execute("DELETE FROM sync_outbox WHERE seq=? AND payload=?", (seq, row[0])).rowcount
    if rejected:
        raise SyncError(f"{rejected} records need review. Check enrollment, clocks and office conflicts")
    return sent


def run(con, url, key):
    delay = 1
    while True:
        try:
            count = drain(con, url, key)
            if count:
                print(f"Delivered {count} events", flush=True)
            delay = 1
            time.sleep(2)
        except SyncError as error:
            print(f"{error}. Retrying in {delay}s", file=sys.stderr, flush=True)
            time.sleep(delay)
            delay = min(60, delay * 2)


def main():
    parser = argparse.ArgumentParser(description="GateVision gate-to-office delivery")
    parser.add_argument("command", choices=("status", "bootstrap", "once", "run"))
    args = parser.parse_args()
    db = Path(os.getenv("ATTENDANCE_DB", Path(__file__).with_name("attendance.sqlite3")))
    url = os.getenv("GATEVISION_OFFICE_URL")
    key = os.getenv("GATEVISION_SYNC_KEY")
    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=rw", uri=True)) as con:
            if not any(r[1] == "embedding" for r in con.execute("PRAGMA table_info(students)")):
                raise ValueError("Select the gate database")
            if args.command == "bootstrap":
                with con:
                    count = bootstrap(con)
                print(f"Queued {count} enrollments locally")
            elif args.command == "once":
                print(f"Delivered {drain(con, url, key)} events")
            elif args.command == "run":
                run(con, url, key)
            print(f"Pending events: {pending_count(con)}")
    except sqlite3.Error:
        sys.exit("Cannot use gate database. Start the gate first and check ATTENDANCE_DB.")
    except (ValueError, SyncError) as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
