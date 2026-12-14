# Java camera + Flask / SQLite attendance prototype

YuNet detects faces and five landmarks. SFace aligns each face and creates a normalized 128-number embedding. Java sends embeddings to the Flask API. Flask compares them with embeddings stored in SQLite and returns a possible student match. Once that same match passes the camera-side head-turn and return challenge, Java asks Flask to record attendance. SQLite allows one attendance record per student per local date.

This is a learning prototype. The movement challenge is not validated anti-spoofing. The attendance endpoint trusts the local Java program's `movement_check` flag, which can be forged by another API client. Do not use this for official attendance or parent notifications.

## Run the local Flask server

Install Python 3.9 or newer. In one Terminal window, from the repository root:

```sh
cd attendance-system/server
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

The server binds to `127.0.0.1:5000`, so only this Mac can connect. Keep this Terminal window open.

## Run the Java camera

In a second Terminal window:

```sh
cd attendance-system/java
sh run.sh
```

Allow camera access if macOS asks. If the first launch exits after permission was granted, run `sh run.sh` again. If you have a second camera, use `sh run.sh 1`.

## Try enrollment, match, and attendance

Enter a roll number and name, face the camera alone in good light, and click **Enroll one face**. The embedding is sent to Flask and stored in the server's `attendance.sqlite3`. The preview asks Flask for matches about twice per second. Click **Start movement check** when the enrolled face is recognized, then follow the random turn direction and return to center. When the same roll completes the challenge, Flask records the daily attendance and the result appears in the preview. Repeating it that day returns `already_marked` instead of making a duplicate.

Use only your own face for this demo. Student names, roll numbers, embeddings, and attendance are sensitive. The database is ignored by Git; do not commit or share it. Before deployment, the system needs authentication, HTTPS, server-verified challenge sessions, a tested anti-spoofing method, threshold evaluation, access controls, consent, retention and deletion rules, and secure backups.

## Implementation notes

`GatePreview.java` captures frames, runs YuNet/SFace, and sends enrollment/match requests. `AttendanceApi.java` implements the JSON HTTP client. `MovementChallenge.java` checks the demonstration head motion. `server/app.py` validates embeddings, does cosine matching, and writes attendance using SQLite transactions and a unique `(roll, date)` constraint. The match threshold and margin are starting values and need real evaluation before any operational use.
