"""Staff corrections preserve the gate's original facts and every later decision."""
import calendar
import csv
import io
import re
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

from flask import Response, abort, flash, jsonify, redirect, render_template, request, url_for

IST = timezone(timedelta(hours=5, minutes=30))
MIN_DAY = date(1, 1, 30)  # Earliest day supported by the dashboard's 30-day chart.


def initialize(con):
    """Run inside the app's migration transaction. Never copy student vectors."""
    # Queries spanning all students start with a date or date range.
    con.execute("CREATE INDEX IF NOT EXISTS attendance_by_day ON attendance(attendance_date)")
    con.execute("""CREATE TABLE IF NOT EXISTS corrections (
        id INTEGER PRIMARY KEY,
        roll TEXT NOT NULL REFERENCES students(roll),
        attendance_date TEXT NOT NULL,
        decision TEXT NOT NULL CHECK (decision IN ('Present', 'Absent', 'Restore')),
        previous_at TEXT,
        result_at TEXT,
        reason TEXT NOT NULL,
        staff_name TEXT NOT NULL,
        changed_at TEXT NOT NULL
    )""")
    con.execute("""CREATE INDEX IF NOT EXISTS correction_history
        ON corrections(roll, attendance_date, id DESC)""")
    con.execute("""CREATE TABLE IF NOT EXISTS notification_previews (
        roll TEXT NOT NULL,
        attendance_date TEXT NOT NULL,
        PRIMARY KEY (roll, attendance_date),
        FOREIGN KEY (roll, attendance_date) REFERENCES attendance(roll, attendance_date)
    )""")
    # Only the most recent decision affects reports. Restoring follows the gate
    # again, including check-ins that arrive late after a connection loss.
    con.execute("""CREATE VIEW IF NOT EXISTS latest_corrections AS
        SELECT id, roll, attendance_date, decision, result_at
        FROM corrections WHERE id IN (
            SELECT MAX(id) FROM corrections GROUP BY roll, attendance_date
        )""")
    con.execute("""CREATE VIEW IF NOT EXISTS effective_attendance AS
        SELECT a.roll, a.attendance_date, a.marked_at
        FROM attendance a LEFT JOIN latest_corrections c
          ON c.roll=a.roll AND c.attendance_date=a.attendance_date
        WHERE c.id IS NULL OR c.decision='Restore'
        UNION ALL
        SELECT roll, attendance_date, result_at FROM latest_corrections
        WHERE decision='Present'""")


def on_checkin(con, roll, attendance_date, marked_at):
    """Save a single preview reference in the same transaction as a gate check-in."""
    con.execute("""INSERT OR IGNORE INTO notification_previews (roll, attendance_date)
        SELECT roll, attendance_date FROM attendance
        WHERE roll=? AND attendance_date=? AND marked_at=?""",
                (roll, attendance_date, marked_at))


def csv_text(value):
    """Prevent student-supplied text from becoming an executable spreadsheet cell."""
    start = value.lstrip().lstrip("\ufeff").lstrip()
    if start.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) or value.startswith(("\t", "\n", "\r")):
        return "'" + value
    return value


def _day(raw):
    try:
        day = date.fromisoformat(raw)
        if day.isoformat() == raw and MIN_DAY <= day <= datetime.now(IST).date():
            return day.isoformat()
    except (ValueError, TypeError):
        pass
    abort(400, description="Choose an attendance date no later than today.")


def _roster(con, day, roll=None):
    # The browser receives only the columns needed for staff work. A search
    # never puts a student's name or roll into the URL or the access log.
    query = """SELECT s.rowid AS student_id, s.roll, s.name, a.marked_at AS original,
            e.marked_at AS effective, c.decision, n.roll IS NOT NULL AS preview,
            COALESCE(c.id,0) || '/' || COALESCE(a.marked_at,'') AS revision
        FROM students s
        LEFT JOIN attendance a ON a.roll=s.roll AND a.attendance_date=:day
        LEFT JOIN effective_attendance e ON e.roll=s.roll AND e.attendance_date=:day
        LEFT JOIN latest_corrections c ON c.roll=s.roll AND c.attendance_date=:day
        LEFT JOIN notification_previews n ON n.roll=s.roll AND n.attendance_date=:day
        WHERE date(s.created_at, '+330 minutes') <= :day"""
    if roll is not None:
        query += " AND s.roll=:roll"
    return con.execute(query + " ORDER BY s.roll", {"day": day, "roll": roll})


def _result(decision, day, clock, row):
    if decision == "Restore":
        if row["decision"] not in ("Present", "Absent"):
            raise ValueError("There is no correction to restore.")
        return row["original"]
    if decision == "Absent":
        return None
    if decision != "Present":
        raise ValueError("Choose a correction.")
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}(:[0-9]{2})?", clock):
        raise ValueError("Enter an arrival time in IST to mark this student present.")
    try:
        arrival = datetime.fromisoformat(day + " " + clock).replace(tzinfo=IST)
    except ValueError:
        raise ValueError("Enter a valid arrival time in IST.") from None
    if arrival > datetime.now(IST):
        raise ValueError("The arrival time cannot be in the future.")
    return arrival.replace(tzinfo=None).isoformat(sep=" ")


def install(app, connect, mode):
    if __package__:
        from . import access
    else:
        import access

    def review(day, selected_id, error="", status=200):
        with closing(connect()) as con:
            con.execute("BEGIN")
            rows = _roster(con, day).fetchall()
            student = next((r for r in rows if r["student_id"] == selected_id), None)
            if selected_id is not None and not student:
                abort(404, description="This student is not on the roster for this date.")
            history = []
            if student:
                history = con.execute("""SELECT staff_name, changed_at, decision, previous_at,
                        result_at, reason FROM corrections
                    WHERE roll=? AND attendance_date=? ORDER BY id DESC""",
                                      (student["roll"], day)).fetchall()
        return render_template("office.html", day=day, today=datetime.now(IST).date().isoformat(),
                               rows=rows, student=student, history=history, mode=mode, error=error), status

    @app.get("/office")
    def staff_office():
        day = _day(request.args.get("date", datetime.now(IST).date().isoformat()))
        return review(day, request.args.get("student", type=int))

    @app.post("/office/corrections")
    def correct_attendance():
        # access.install enforces session and CSRF. Explicit role check keeps
        # this write restricted even if the routing rules are changed later.
        staff = access.current_user()
        if not staff or not access.is_admin():
            abort(403)
        form = request.form
        day = _day(form.get("date"))
        roll = form.get("roll", "")
        decision = form.get("decision")
        reason = form.get("reason", "").strip()
        error = ""
        status = 400
        with closing(connect()) as con, con:
            # Lock before checking the revision so competing saves cannot
            # silently overwrite one another or a newly arrived gate record.
            con.execute("BEGIN IMMEDIATE")
            row = _roster(con, day, roll).fetchone()
            if not row:
                abort(404, description="No eligible student for that day.")
            if row["revision"] != form.get("revision"):
                error = "The record changed while you were reviewing it. Check the latest entry before saving."
                status = 409
            elif not 1 <= len(reason) <= 300 or "\x00" in reason:
                error = "Give a reason of 1 to 300 characters."
            else:
                try:
                    result = _result(decision, day, form.get("time", ""), row)
                    if result == row["effective"] and decision != "Restore":
                        error = "The register already shows that status and time."
                except ValueError as exc:
                    error = str(exc)
            if not error:
                con.execute("""INSERT INTO corrections
                    (roll,attendance_date,decision,previous_at,result_at,reason,staff_name,changed_at)
                    VALUES(?,?,?,?,?,?,?,?)""", (roll, day, decision, row["effective"], result,
                    reason, staff, datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")))
        if error:
            return review(day, row["student_id"], error, status)
        flash("Saved to the attendance register. The original gate record is unchanged.")
        return redirect(url_for("staff_office", date=day, student=row["student_id"],
                                _anchor="review"), code=303)

    @app.get("/api/reports/monthly.csv")
    def monthly_attendance():
        today = datetime.now(IST).date()
        month = request.args.get("month", today.isoformat()[:7])
        try:
            start = date.fromisoformat(month + "-01")
            if start.isoformat()[:7] != month or start > today:
                raise ValueError
        except ValueError:
            return jsonify(error="Choose YYYY-MM up to the current month."), 400
        end = min(today, start.replace(day=calendar.monthrange(start.year, start.month)[1]))
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["roll_number", "student_name", "month", "through_date", "present_days"])
        with closing(connect()) as con:
            rows = con.execute("""SELECT s.roll, s.name, COUNT(e.attendance_date) AS days
                FROM students s LEFT JOIN effective_attendance e
                  ON e.roll=s.roll AND e.attendance_date BETWEEN :start AND :end
                  AND e.attendance_date >= date(s.created_at, '+330 minutes')
                WHERE date(s.created_at, '+330 minutes') <= :end
                GROUP BY s.roll,s.name ORDER BY s.roll""",
                               {"start": start.isoformat(), "end": end.isoformat()})
            for row in rows:
                writer.writerow([csv_text(row["roll"]), csv_text(row["name"]),
                                 month, end.isoformat(), row["days"]])
        response = Response("\ufeff" + output.getvalue(), mimetype="text/csv")
        response.headers["Content-Disposition"] = f'attachment; filename="attendance-{month}.csv"'
        response.cache_control.no_store = True
        return response
