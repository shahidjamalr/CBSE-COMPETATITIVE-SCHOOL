# Local embedding API prototype

Python Flask API with a SQLite roster and daily attendance table. It accepts normalized 128-number SFace vectors, returns a possible match, and records attendance when the local client reports a passed movement check. Run on your own computer for learning; the Flask development server is bound to `127.0.0.1` and is not suitable for a school production network.

```sh
cd attendance-system/server
python3 -m venv .venv   # first setup only
source .venv/bin/activate
python -m pip install -r requirements.txt   # first setup only
python app.py
```

Wait for `Running on http://127.0.0.1:5000`. Flask stays in the foreground and keeps this Terminal window busy. Leave it running. Do **not** paste the Java commands here. Open another Terminal window (`⌘N`) or tab (`⌘T`) and start the camera from there:

```sh
cd "/Users/shahidjamal/Documents/Codex/2026-11-28/new-chat/face-attendance/java"
sh run.sh
```

Stop Flask by returning to its Terminal window and pressing **Control+C**. Health check: `http://127.0.0.1:5000/health`.

Open `http://127.0.0.1:5000/reports/attendance` for a date-picker report page with Present/Absent counts, the student list, and a CSV download button. The CSV can also be downloaded directly at `http://127.0.0.1:5000/api/reports/attendance.csv`; add `?date=YYYY-MM-DD` to choose a date. The report includes every enrolled student and the check-in time when present.

The Java preview sends vectors to `/api/students/enroll` and `/api/matches`. After the same recognized roll completes the camera-side head-turn challenge, it posts to `/api/attendance`; SQLite permits one entry per student per local date. Student names, roll numbers, embeddings, and attendance remain in the local ignored `attendance.sqlite3` file. Do not commit or share that file. The attendance endpoint trusts the local Java client, so its movement-check flag can be forged. A deployed system needs HTTPS, authentication, server-verified challenge sessions, access control, encrypted backups, retention rules, consent, monitoring, and tested matching and presentation-attack detection. This prototype must not be used for official attendance or parent alerts.
