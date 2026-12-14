# Local embedding API prototype

Python Flask API with a SQLite roster and daily attendance table. It accepts normalized 128-number SFace vectors, returns a possible match, and records attendance when the local client reports a passed movement check. Run on your own computer for learning; the Flask development server is bound to `127.0.0.1` and is not suitable for a school production network.

```sh
cd attendance-system/server
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Health check: `http://127.0.0.1:5000/health`.

The Java preview sends vectors to `/api/students/enroll` and `/api/matches`. After the same recognized roll completes the camera-side head-turn challenge, it posts to `/api/attendance`; SQLite permits one entry per student per local date. Student names, roll numbers, embeddings, and attendance remain in the local ignored `attendance.sqlite3` file. Do not commit or share that file. The attendance endpoint trusts the local Java client, so its movement-check flag can be forged. A deployed system needs HTTPS, authentication, server-verified challenge sessions, access control, encrypted backups, retention rules, consent, monitoring, and tested matching and presentation-attack detection. This prototype must not be used for official attendance or parent alerts.
