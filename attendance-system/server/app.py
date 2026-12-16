"""GateVision pilot. The gate owns face vectors and checks liveness locally."""
import csv
import io
import json
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request

if __package__:
    from . import access, lesson, office, recognition, sync
    from .demo import sample_rows, sample_trend
else:
    import access, lesson, office, recognition, sync
    from demo import sample_rows, sample_trend

APP_DIR = Path(__file__).resolve().parent
MODE = os.getenv("GATEVISION_MODE", "gate")
LIVENESS = os.getenv("GATEVISION_LIVENESS", "motion")
if LIVENESS not in ("motion", "passive"):
    raise RuntimeError("GATEVISION_LIVENESS must be motion or passive")
PASSIVE = LIVENESS == "passive"
if PASSIVE and MODE != "gate":
    raise RuntimeError("Passive liveness is only available on a local gate")
STATE_DIR = Path(os.getenv("GATEVISION_STATE_DIR", APP_DIR / (
    ".gatevision" if MODE == "gate" else ".gatevision-office")))
GATE_DATABASE = "passive-pilot.sqlite3" if PASSIVE else "attendance.sqlite3"
DB_PATH = Path(os.getenv("ATTENDANCE_DB", APP_DIR / (
    GATE_DATABASE if MODE == "gate" else "office.sqlite3")))
if PASSIVE and DB_PATH.resolve() == (APP_DIR / "attendance.sqlite3").resolve():
    raise RuntimeError("Use a separate test database for passive liveness")
# SQLite keeps this marker in the file header, even when the database is renamed.
PASSIVE_DB_ID = 0x47565031  # GVP1
TREND_DAYS = 30
IST = timezone(timedelta(hours=5, minutes=30))
app = Flask(__name__, root_path=str(APP_DIR))
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024
challenge = recognition.PassiveChallenge() if PASSIVE else recognition.GateChallenge()


def school_time():
    return datetime.now(IST).replace(microsecond=0, tzinfo=None)


def connect():
    con = sqlite3.connect(DB_PATH, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def initialize():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Never let an office server accidentally use the biometric database.
    with closing(connect()) as con, con:
        fields = {r[1] for r in con.execute("PRAGMA table_info(students)")}
        db_id = con.execute("PRAGMA application_id").fetchone()[0]
        if PASSIVE and db_id != PASSIVE_DB_ID:
            if db_id or con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                raise RuntimeError("Passive liveness requires a separate, empty pilot database")
        if not PASSIVE and db_id == PASSIVE_DB_ID:
            raise RuntimeError("This test database belongs to the passive pilot")
        if fields and ("embedding" in fields) != (MODE == "gate"):
            raise RuntimeError("Use a separate database for gate and office modes")
        con.execute("PRAGMA journal_mode = WAL")
        con.execute("BEGIN IMMEDIATE")
        if PASSIVE:
            con.execute(f"PRAGMA application_id = {PASSIVE_DB_ID}")
        if MODE == "gate":
            con.execute("""CREATE TABLE IF NOT EXISTS students (
                roll TEXT PRIMARY KEY, name TEXT NOT NULL, embedding TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            sync.init_gate(con)
        else:
            con.execute("""CREATE TABLE IF NOT EXISTS students (
                roll TEXT PRIMARY KEY, name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            sync.init_office(con)
        con.execute("""CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY,
            roll TEXT NOT NULL REFERENCES students(roll),
            attendance_date TEXT NOT NULL DEFAULT (date('now','+330 minutes')),
            marked_at TEXT NOT NULL DEFAULT (datetime('now','+330 minutes')),
            UNIQUE(roll, attendance_date))""")
        access.initialize(con)
        office.initialize(con)


@app.get("/health")
def health():
    result = dict(service="ccs-face-attendance-api", api_version=2,
                  status="ok", mode=MODE, attendance_enabled=MODE == "gate")
    if MODE == "gate":
        result["liveness"] = LIVENESS
    with closing(connect()) as con:
        con.execute("SELECT 1 FROM students LIMIT 1").fetchone()
        if access.device_authorized():
            result["enrolled_students"] = con.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    return jsonify(result)


def json_object():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def student_text(value, limit):
    if not isinstance(value, str) or not value.isprintable():
        return None
    value = value.strip()
    return value if 1 <= len(value) <= limit else None


def compare(con, probe):
    rows = con.execute("SELECT roll,name,embedding FROM students")
    return recognition.rank(probe, rows)


@app.post("/api/students/enroll")
def enroll():
    body = json_object()
    # A restarted gate must not silently redirect an enrollment to a different register.
    if body.get("liveness", "motion") != LIVENESS:
        return jsonify(error="Reopen enrollment for the active gate mode."), 409
    roll = student_text(body.get("roll"), 80)
    name = student_text(body.get("name"), 120)
    if not roll or not name:
        return jsonify(error="Provide a printable roll (1–80) and name (1–120)."), 400
    try:
        vector = recognition.validate_vector(body.get("embedding"))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    with challenge.lock, closing(connect()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM students WHERE roll=?", (roll,)).fetchone():
            return jsonify(error="roll already enrolled"), 409
        try:
            nearest = compare(con, vector)
        except ValueError as exc:
            return jsonify(error=str(exc)), 503
        if nearest.get("score", -1) >= recognition.DUPLICATE_THRESHOLD:
            return jsonify(error="Possible duplicate face. Ask the office to review enrollment."), 409
        created = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        con.execute("INSERT INTO students(roll,name,embedding,created_at) VALUES(?,?,?,?)",
                    (roll, name, json.dumps(vector), created))
        if not PASSIVE:
            sync.enqueue_student(con, roll, name, created)
        challenge.clear()
    return jsonify(status="enrolled", roll=roll, name=name), 201


@app.post("/api/matches")
def match():
    body = json_object()
    with challenge.lock:
        if body.get("single_face") is not True:
            challenge.clear()
            return jsonify(match=None, phase=challenge.phase, reason="one_face_required",
                           attendance_marked=False)
        yaw = body.get("yaw")
        if PASSIVE:
            if (type(yaw) not in (int, float) or not -1.5 <= yaw <= 1.5
                    or type(body.get("reset")) is not bool):
                challenge.clear()
                return jsonify(error="A valid yaw and boolean reset are required."), 400
        elif "pad_score" in body:
            challenge.clear()
            return jsonify(error="This gate requires a movement challenge."), 400
        try:
            probe = recognition.validate_vector(body.get("embedding"))
        except ValueError as exc:
            challenge.clear()
            return jsonify(error=str(exc)), 400
        try:
            with closing(connect()) as con:
                result = compare(con, probe)
        except ValueError as exc:
            challenge.clear()
            return jsonify(error=str(exc)), 503
        student = result["match"]
        reading = body.get("pad_score") if PASSIVE else yaw
        try:
            check = challenge.observe(student["roll"] if student else None, reading,
                                      reset=body.get("reset") is True)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        return jsonify(**result, **check, attendance_marked=False)


def insert_once(con, roll, stamp):
    """A second scan on the same school day must leave the arrival time intact."""
    day = stamp[:10]
    added = con.execute("""INSERT INTO attendance(roll,attendance_date,marked_at)
        VALUES(?,?,?) ON CONFLICT(roll,attendance_date) DO NOTHING""", (roll, day, stamp))
    return bool(added.rowcount)


@app.post("/api/attendance")
def record_attendance():
    body = json_object()
    roll = student_text(body.get("roll"), 80)
    if not roll:
        return jsonify(error="valid roll is required"), 400
    check, other = ("passive_check", "movement_check") if PASSIVE else ("movement_check", "passive_check")
    # Take locks in the same order as enrollment. Check ticket freshness after
    # obtaining the SQLite write lock so a busy register cannot delay a stale write.
    with challenge.lock, closing(connect()) as con, con:
        if PASSIVE:
            con.execute("PRAGMA busy_timeout = 100")
        try:
            con.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            challenge.clear()
            return jsonify(error="Register unavailable. Start a new scan."), 503
        if (not challenge.consume(roll, body.get("ticket"))
                or body.get(check) is not True or other in body):
            return jsonify(error=f"A fresh, completed {LIVENESS} check is required."), 403
        stamp = school_time().isoformat(" ")
        day = stamp[:10]
        if not con.execute("SELECT 1 FROM students WHERE roll=?", (roll,)).fetchone():
            return jsonify(error="student is not enrolled"), 404
        if insert_once(con, roll, stamp):
            # Passive pilot data stays local, including enrollment events.
            if not PASSIVE:
                sync.enqueue_checkin(con, roll, day, stamp)
                office.on_checkin(con, roll, day, stamp)
            return jsonify(status="present", roll=roll, date=day, time=stamp), 201
        original = con.execute("""SELECT marked_at FROM attendance
            WHERE roll=? AND attendance_date=?""", (roll, day)).fetchone()[0]
        return jsonify(status="already_marked", roll=roll, date=day, time=original)


@app.post("/api/sync")
def ingest():
    payload = json_object()
    try:
        with closing(connect()) as con, con:
            status = sync.apply_event(con, payload, on_checkin=office.on_checkin)
    except ValueError as exc:
        return jsonify(error=str(exc)), 409
    return jsonify(status=status, event_id=payload["event_id"])


class InvalidReportDate(ValueError):
    pass


@app.errorhandler(InvalidReportDate)
def invalid_report_date(error):
    return jsonify(error=str(error)), 400


def report_day(today):
    value = request.args.get("date", today.isoformat())
    try:
        day = date.fromisoformat(value)
        if day.isoformat() != value:
            raise ValueError
    except ValueError:
        raise InvalidReportDate("date must use YYYY-MM-DD format") from None
    if day > today:
        raise InvalidReportDate("date cannot be in the future")
    if day < date.min + timedelta(days=TREND_DAYS - 1):
        raise InvalidReportDate("date is too early for a 30-day report")
    return day


def daily_rows(con, day):
    # created_at uses UTC timestamps. School days use IST even on a UTC host.
    rows = con.execute("""SELECT s.roll, s.name,
            CASE WHEN a.roll IS NULL THEN 'Absent' ELSE 'Present' END AS status,
            COALESCE(a.marked_at, '') AS marked_at
        FROM students s
        LEFT JOIN effective_attendance a ON a.roll=s.roll AND a.attendance_date=?
        WHERE s.created_at < datetime(?, '+1 day', '-330 minutes')
        ORDER BY s.roll""", (day.isoformat(), day.isoformat()))
    return [dict(row) for row in rows]


def attendance_trend(con, day):
    start = day - timedelta(days=TREND_DAYS - 1)
    bounds = (start.isoformat(), day.isoformat())
    # Count earlier enrollments on the first day, then add new students daily.
    enrolled = dict(con.execute("""SELECT max(date(created_at, '+330 minutes'), ?) AS joined, count(*)
        FROM students WHERE created_at < datetime(?, '+1 day', '-330 minutes')
        GROUP BY joined""", bounds))
    present = dict(con.execute("""SELECT a.attendance_date, count(*)
        FROM effective_attendance a JOIN students s ON a.roll=s.roll
        WHERE a.attendance_date BETWEEN ? AND ?
            AND s.created_at < datetime(a.attendance_date, '+1 day', '-330 minutes')
        GROUP BY a.attendance_date""", bounds))
    trend = []
    total = 0
    for i in range(TREND_DAYS):
        key = (start + timedelta(days=i)).isoformat()
        total += enrolled.get(key, 0)
        trend.append({"date": key, "total": total, "present": present.get(key, 0)})
    return trend


def dashboard_snapshot():
    now = school_time()
    today = now.date()
    day = report_day(today)
    demo = request.args.get("demo") == "1"
    if demo:
        rows = sample_rows(day, today)
        trend = sample_trend(day, today, TREND_DAYS)
    else:
        with closing(connect()) as con:
            # Keep one SQLite snapshot even if the gate checks someone in mid-request.
            con.execute("BEGIN")
            rows = daily_rows(con, day)
            trend = attendance_trend(con, day)
    return {"date": day.isoformat(), "today": today.isoformat(), "demo": demo,
            "time": now.time().isoformat(), "rows": rows, "trend": trend}


@app.get("/")
@app.get("/dashboard")
@app.get("/reports/attendance")
def attendance_report_page():
    return render_template("dashboard.html", snapshot=dashboard_snapshot())


@app.get("/learn")
def learning_lab():
    case = request.args.get("case", "known")
    if case not in lesson.CASES:
        return jsonify(error="Unknown lesson"), 400
    return render_template("learn.html", cases=lesson.CASES, run=lesson.simulate(case, insert_once))


@app.get("/experience")
def experience():
    """Optional self-contained tour with fictional rows and no database reads."""
    return app.send_static_file("GateVision-3D.html")


@app.get("/api/dashboard")
def dashboard_api():
    return jsonify(dashboard_snapshot())


@app.get("/api/reports/attendance.csv")
def attendance_csv():
    today = school_time().date()
    day = report_day(today)
    demo = request.args.get("demo") == "1"
    if demo:
        rows = sample_rows(day, today)
    else:
        with closing(connect()) as con:
            rows = daily_rows(con, day)

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["roll_number", "student_name", "status", "marked_at", "date"])
    for row in rows:
        writer.writerow([office.csv_text(row["roll"]), office.csv_text(row["name"]),
                         row["status"], row["marked_at"], day])
    response = Response("\ufeff" + output.getvalue(), mimetype="text/csv; charset=utf-8")
    filename = f"demo-attendance-{day}.csv" if demo else f"attendance-{day}.csv"
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error="request too large"), 413


access.install(app, connect, MODE, STATE_DIR)
initialize()
office.install(app, connect, MODE)

if __name__ == "__main__":
    # Local development only. Never expose Flask's debug server to a school network.
    port = int(os.environ.get("ATTENDANCE_PORT", "5055"))
    app.run(host="127.0.0.1", port=port, debug=False)
