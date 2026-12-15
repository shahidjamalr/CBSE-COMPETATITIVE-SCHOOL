"""Local Flask prototype for storing and comparing SFace embeddings."""
import csv
import io
import json
import math
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request

if __package__:
    from .demo import sample_rows, sample_trend
else:  # python app.py
    from demo import sample_rows, sample_trend

APP_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("ATTENDANCE_DB", APP_DIR / "attendance.sqlite3"))
MATCH_THRESHOLD = 0.363  # OpenCV Zoo SFace demo starting point; calibrate before use.
MIN_GAP = 0.08
VECTOR_SIZE = 128
TREND_DAYS = 30

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024


def connect():
    con = sqlite3.connect(DB_PATH, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def initialize():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as con:
        con.execute("PRAGMA journal_mode = WAL")
        con.execute("""CREATE TABLE IF NOT EXISTS students (
            roll TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            embedding TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY,
            roll TEXT NOT NULL REFERENCES students(roll),
            attendance_date TEXT NOT NULL DEFAULT (date('now','localtime')),
            marked_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            UNIQUE(roll, attendance_date)
        )""")


def validate_vector(value):
    if not isinstance(value, list) or len(value) != VECTOR_SIZE:
        raise ValueError("embedding must be an array of 128 numbers")
    vector = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item):
            raise ValueError("embedding values must be finite numbers")
        vector.append(float(item))
    norm = math.sqrt(sum(x * x for x in vector))
    if not 0.98 <= norm <= 1.02:
        raise ValueError("embedding must be L2-normalized")
    return vector


@app.get("/health")
def health():
    with connect() as con:
        count = con.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    return jsonify(service="ccs-face-attendance-api", api_version=1,
                   status="ok", enrolled_students=count, attendance_enabled=True)


@app.post("/api/students/enroll")
def enroll():
    body = request.get_json(silent=True) or {}
    roll, name = body.get("roll"), body.get("name")
    if not isinstance(roll, str) or not roll.strip() or len(roll) > 80:
        return jsonify(error="roll must be 1–80 characters"), 400
    if not isinstance(name, str) or not name.strip() or len(name) > 120:
        return jsonify(error="name must be 1–120 characters"), 400
    try:
        vector = validate_vector(body.get("embedding"))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    try:
        with connect() as con:
            con.execute("INSERT INTO students(roll,name,embedding) VALUES(?,?,?)",
                        (roll.strip(), name.strip(), json.dumps(vector, separators=(",", ":"))))
    except sqlite3.IntegrityError:
        return jsonify(error="roll already enrolled"), 409
    return jsonify(status="enrolled", roll=roll.strip(), name=name.strip()), 201


@app.post("/api/matches")
def match():
    body = request.get_json(silent=True) or {}
    try:
        probe = validate_vector(body.get("embedding"))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with connect() as con:
        rows = con.execute("SELECT roll,name,embedding FROM students").fetchall()
    ranked = []
    for row in rows:
        saved = json.loads(row["embedding"])
        score = sum(a * b for a, b in zip(probe, saved))
        ranked.append((score, row["roll"], row["name"]))
    ranked.sort(reverse=True)
    if not ranked:
        return jsonify(match=None, reason="empty_roster", attendance_marked=False)
    best = ranked[0]
    gap = best[0] - ranked[1][0] if len(ranked) > 1 else 1.0
    if best[0] < MATCH_THRESHOLD or gap < MIN_GAP:
        return jsonify(match=None, reason="no_confident_match", score=best[0], attendance_marked=False)
    return jsonify(match={"roll": best[1], "name": best[2]}, score=best[0],
                   attendance_marked=False)


@app.post("/api/attendance")
def record_attendance():
    body = request.get_json(silent=True) or {}
    roll = body.get("roll")
    if not isinstance(roll, str) or not roll.strip() or len(roll) > 80:
        return jsonify(error="valid roll is required"), 400
    if body.get("movement_check") is not True:
        return jsonify(error="movement check must pass before attendance can be recorded"), 403
    try:
        with connect() as con:
            con.execute("INSERT INTO attendance(roll) VALUES(?)", (roll.strip(),))
            row = con.execute("SELECT roll,attendance_date,marked_at FROM attendance WHERE roll=? AND attendance_date=date('now','localtime')",
                              (roll.strip(),)).fetchone()
    except sqlite3.IntegrityError:
        with connect() as con:
            row = con.execute("SELECT roll,attendance_date,marked_at FROM attendance WHERE roll=? AND attendance_date=date('now','localtime')",
                              (roll.strip(),)).fetchone()
        if row is None:
            return jsonify(error="student is not enrolled"), 404
        return jsonify(status="already_marked", roll=row["roll"], date=row["attendance_date"],
                       time=row["marked_at"])
    return jsonify(status="present", roll=row["roll"], date=row["attendance_date"],
                   time=row["marked_at"]), 201


@app.after_request
def prevent_record_caching(response):
    if request.endpoint != "static":
        response.cache_control.no_store = True
    return response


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
    # created_at uses SQLite UTC timestamps. The gate records local calendar days.
    rows = con.execute("""SELECT s.roll, s.name,
            CASE WHEN a.roll IS NULL THEN 'Absent' ELSE 'Present' END AS status,
            COALESCE(a.marked_at, '') AS marked_at
        FROM students s
        LEFT JOIN attendance a ON a.roll=s.roll AND a.attendance_date=?
        WHERE s.created_at < datetime(?, '+1 day', 'utc')
        ORDER BY s.roll""", (day.isoformat(), day.isoformat()))
    return [dict(row) for row in rows]


def attendance_trend(con, day):
    start = day - timedelta(days=TREND_DAYS - 1)
    bounds = (start.isoformat(), day.isoformat())
    # Count earlier enrollments on the first day, then add new students daily.
    enrolled = dict(con.execute("""SELECT max(date(created_at, 'localtime'), ?) AS joined, count(*)
        FROM students WHERE created_at < datetime(?, '+1 day', 'utc')
        GROUP BY joined""", bounds))
    # Start with students to convert each enrollment date only once. The existing
    # (roll, attendance_date) index then limits the lookup to eligible days.
    present = dict(con.execute("""SELECT a.attendance_date, count(*)
        FROM students s CROSS JOIN attendance a ON a.roll=s.roll
        WHERE a.attendance_date BETWEEN max(date(s.created_at, 'localtime'), ?) AND ?
        GROUP BY a.attendance_date""", bounds))
    trend = []
    total = 0
    for i in range(TREND_DAYS):
        key = (start + timedelta(days=i)).isoformat()
        total += enrolled.get(key, 0)
        trend.append({"date": key, "total": total, "present": present.get(key, 0)})
    return trend


def dashboard_snapshot():
    now = datetime.now().replace(microsecond=0)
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


@app.get("/experience")
def experience():
    """Optional self-contained tour with fictional rows and no database reads."""
    return app.send_static_file("GateVision-3D.html")


@app.get("/api/dashboard")
def dashboard_api():
    return jsonify(dashboard_snapshot())


@app.get("/api/reports/attendance.csv")
def attendance_csv():
    today = date.today()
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
        writer.writerow([row["roll"], row["name"], row["status"], row["marked_at"], day])
    response = Response("\ufeff" + output.getvalue(), mimetype="text/csv; charset=utf-8")
    filename = f"demo-attendance-{day}.csv" if demo else f"attendance-{day}.csv"
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error="request too large"), 413


initialize()

if __name__ == "__main__":
    # Local development only. Never expose Flask's debug server to a school network.
    port = int(os.environ.get("ATTENDANCE_PORT", "5055"))
    app.run(host="127.0.0.1", port=port, debug=False)
