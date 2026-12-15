"""Fictional attendance for the dashboard preview. Never reads or writes SQLite."""
from datetime import datetime, time, timedelta
from random import Random

FIRST_NAMES = (
    "Aarav", "Ananya", "Ishaan", "Diya", "Kabir", "Aisha", "Rohan", "Meera",
    "Arjun", "Zoya", "Vihaan", "Kavya", "Aditya", "Sana", "Neel", "Nisha",
    "Ayaan", "Tara", "Dev", "Ira", "Samar", "Myra", "Vivaan", "Priya",
)
LAST_NAMES = (
    "Sharma", "Singh", "Khan", "Patel", "Kumar", "Gupta", "Ali", "Verma",
    "Das", "Roy", "Mishra", "Yadav", "Sinha", "Jain", "Joshi", "Rao", "Sen",
)
TOTAL = 120


def _present(day, today):
    return 111 if day == today else Random(day.toordinal()).randint(84, 117)


def sample_trend(day, today, days):
    dates = (day - timedelta(days=i) for i in reversed(range(days)))
    return [{"date": d.isoformat(), "total": TOTAL, "present": _present(d, today)} for d in dates]


def sample_rows(day, today):
    rng = Random(day.isoformat())
    arrivals = set(rng.sample(range(TOTAL), _present(day, today)))
    start = datetime.combine(day, time(7, 40))
    rows = []
    for i in range(TOTAL):
        first, last = FIRST_NAMES[i % len(FIRST_NAMES)], LAST_NAMES[i % len(LAST_NAMES)]
        present = i in arrivals
        arrival = start + timedelta(seconds=rng.randrange(45 * 60))
        rows.append({"roll": f"{i+1:04d}", "name": f"{first} {last}",
                     "status": "Present" if present else "Absent",
                     "marked_at": arrival.isoformat(" ") if present else ""})
    return rows
