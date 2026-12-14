"""Local Flask prototype for storing and comparing SFace embeddings."""
import json
import csv
import io
import math
import os
import sqlite3
from datetime import date
from pathlib import Path

from flask import Flask, jsonify, request, Response, render_template_string

APP_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("ATTENDANCE_DB", APP_DIR / "attendance.sqlite3"))
MATCH_THRESHOLD = 0.363  # OpenCV Zoo SFace demo starting point; calibrate before use.
MIN_GAP = 0.08
VECTOR_SIZE = 128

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


@app.get("/api/reports/attendance.csv")
def attendance_csv():
    day = request.args.get("date", date.today().isoformat())
    try:
        parsed_day = date.fromisoformat(day)
        if parsed_day.isoformat() != day:
            raise ValueError("date must use YYYY-MM-DD format")
    except (TypeError, ValueError):
        return jsonify(error="date must use YYYY-MM-DD format"), 400

    with connect() as con:
        rows = con.execute("""SELECT s.roll, s.name,
                CASE WHEN a.roll IS NULL THEN 'Absent' ELSE 'Present' END AS status,
                COALESCE(a.marked_at, '') AS marked_at
            FROM students s
            LEFT JOIN attendance a ON a.roll=s.roll AND a.attendance_date=?
            ORDER BY s.roll""", (day,)).fetchall()

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["roll_number", "student_name", "status", "marked_at", "date"])
    for row in rows:
        writer.writerow([row["roll"], row["name"], row["status"], row["marked_at"], day])
    response = Response("\ufeff" + output.getvalue(), mimetype="text/csv; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="attendance-{day}.csv"'
    return response


@app.get("/reports/attendance")
def attendance_report_page():
    day = request.args.get("date", date.today().isoformat())
    try:
        parsed_day = date.fromisoformat(day)
        if parsed_day.isoformat() != day:
            raise ValueError("date must use YYYY-MM-DD format")
    except (TypeError, ValueError):
        return "Invalid date. Use YYYY-MM-DD.", 400

    with connect() as con:
        rows = con.execute("""SELECT s.roll, s.name,
                CASE WHEN a.roll IS NULL THEN 'Absent' ELSE 'Present' END AS status,
                COALESCE(a.marked_at, '') AS marked_at
            FROM students s
            LEFT JOIN attendance a ON a.roll=s.roll AND a.attendance_date=?
            ORDER BY s.roll""", (day,)).fetchall()
    present = sum(row["status"] == "Present" for row in rows)
    return render_template_string("""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Attendance report</title><style>
body{font:16px system-ui,sans-serif;max-width:900px;margin:32px auto;padding:0 16px;background:#fffaf3;color:#27231f}
h1{color:#8b2e24}form,.summary{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:18px 0}
button,a.button{border:0;border-radius:8px;background:#8b2e24;color:white;padding:10px 14px;text-decoration:none;font:inherit;cursor:pointer}
table{width:100%;border-collapse:collapse;background:white}th,td{text-align:left;padding:11px;border-bottom:1px solid #eadfd5}
.present{color:#18743b;font-weight:700}.absent{color:#a32b29;font-weight:700}.summary{font-weight:700}
</style></head><body><h1>Attendance report</h1>
<form method="get"><label for="date">Select date:</label><input id="date" name="date" type="date" value="{{ day }}" required>
<button type="submit">Show report</button><a class="button" href="{{ url_for('attendance_csv', date=day) }}">Download CSV</a></form>
<div class="summary">{{ present }} Present · {{ absent }} Absent · {{ total }} Students · {{ day }}</div>
<table><thead><tr><th>Roll number</th><th>Name</th><th>Status</th><th>Marked at</th></tr></thead><tbody>
{% for row in rows %}<tr><td>{{ row.roll }}</td><td>{{ row.name }}</td><td class="{{ 'present' if row.status == 'Present' else 'absent' }}">{{ row.status }}</td><td>{{ row.marked_at or '—' }}</td></tr>
{% else %}<tr><td colspan="4">No students are enrolled yet.</td></tr>{% endfor %}
</tbody></table></body></html>""", day=day, rows=rows, present=present, absent=len(rows)-present, total=len(rows))


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error="request too large"), 413


initialize()

if __name__ == "__main__":
    # Local development only. Never expose Flask's debug server to a school network.
    app.run(host="127.0.0.1", port=5000, debug=False)
