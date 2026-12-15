"""Replay fictional cases through the same matcher, challenge and daily unique key."""
import json
import math
import sqlite3
from contextlib import closing

if __package__:
    from . import recognition
else:
    import recognition

CASES = {
    "known": "Known face",
    "unknown": "Unknown face",
    "ambiguous": "Close scores",
    "still": "No movement",
    "multiple": "Two faces",
    "repeat": "Second visit",
}


def simulate(case, insert_once):
    # Unit basis vectors make each student's cosine easy to verify by hand.
    rows = [
        {"roll": "0001", "name": "Test Student", "embedding": json.dumps([1] + [0]*127)},
        {"roll": "0002", "name": "Sample Two", "embedding": json.dumps([0, 1] + [0]*126)},
    ]
    x, y = {"unknown": (.19, .12), "ambiguous": (.69, .67)}.get(case, (.8, .2))
    probe = recognition.validate_vector([x, y, math.sqrt(1-x*x-y*y)] + [0]*125)
    ranked = recognition.rank(probe, rows) if case != "multiple" else {"match": None}
    clock = 0
    attempt = recognition.GateChallenge(clock=lambda: clock, choose=lambda choices: choices[1])
    phases = []
    passed = False
    if ranked["match"]:
        for yaw in ([0]*9 if case == "still" else [0]*3 + [.28]*3 + [0]*3):
            clock += .15
            result = attempt.observe("0001", yaw)
            phases.append(result["phase"])
        passed = attempt.consume("0001", result.get("ticket"))
    # This scratch database exists only for the current preview request.
    with closing(sqlite3.connect(":memory:")) as con:
        con.execute("""CREATE TABLE attendance(roll TEXT, attendance_date TEXT,
            marked_at TEXT, UNIQUE(roll, attendance_date))""")
        if case == "repeat":
            insert_once(con, "0001", "2026-01-12 08:01:09")
        added = passed and insert_once(con, "0001", "2026-01-12 08:12:18")
        count, stamp = con.execute("SELECT count(*), MIN(marked_at) FROM attendance").fetchone()
    return dict(case=case, x=x, y=y, matched=bool(ranked["match"]), phases=phases,
                threshold=recognition.MATCH_THRESHOLD, margin=recognition.MIN_GAP,
                passed=passed, added=added, count=count, time=stamp[-8:] if stamp else "")
