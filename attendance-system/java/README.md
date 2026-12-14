# Java camera + Flask / SQLite attendance prototype

YuNet detects faces and five landmarks. SFace aligns each face and creates a normalized 128-number embedding. Java sends embeddings to the Flask API. Flask compares them with embeddings stored in SQLite and returns a possible student match. Once that same match passes the camera-side head-turn and return challenge, Java asks Flask to record attendance. SQLite allows one attendance record per student per local date.

This is a learning prototype. The movement challenge is not validated anti-spoofing. The attendance endpoint trusts the local Java program's `movement_check` flag, which can be forged by another API client. Do not use this for official attendance or parent notifications.

## Start Flask in Terminal window 1

Open Terminal and run these commands one at a time. The final command starts Flask in the foreground and keeps this window busy; **do not paste the Java commands into this window**. Leave it open while the camera app is running.

```sh
cd attendance-system/server
python3 -m venv .venv   # first setup only
source .venv/bin/activate
python -m pip install -r requirements.txt   # first setup only
python app.py
```

If `.venv` and Flask are already set up, the next time you only need:

```sh
cd "/Users/shahidjamal/Documents/Codex/2026-11-28/new-chat/face-attendance/server"
source .venv/bin/activate
python app.py
```

Wait until Terminal displays `Running on http://127.0.0.1:5000`. Flask is now running and does not return to the shell prompt. That is expected. It binds to this Mac only.

## Start Java in Terminal window 2

Open a **new Terminal window** with **Shell → New Window** or press **⌘N**. A new tab also works with **⌘T**. Keep Flask running in window 1. In the new window, run:

```sh
cd "/Users/shahidjamal/Documents/Codex/2026-11-28/new-chat/face-attendance/java"
sh run.sh
```

Allow camera access if macOS asks. If the first launch exits after permission was granted, run `sh run.sh` again in window 2. If you have a second camera, use `sh run.sh 1` there. To stop the server, click window 1 and press **Control+C**. To stop the camera, close its preview window.

## Troubleshooting

- **Flask does not start or `/health` is unreachable:** check Terminal window 1 for an error. Make sure the virtual environment is active (`source .venv/bin/activate`) and dependencies are installed (`python -m pip install -r requirements.txt`). Start Flask with `python app.py` and wait for `Running on http://127.0.0.1:5000`. Open `http://127.0.0.1:5000/health` in a browser on the same Mac; it should show JSON with `"status":"ok"`.
- **Java reports that the API is offline or cannot connect:** check that Flask is still running in window 1 and that it says `127.0.0.1:5000`. Leave it open. Close and restart Java with `sh run.sh` after Flask is reachable.
- **Flask is running but Java still cannot connect:** in Terminal window 2, run `curl http://127.0.0.1:5000/health`. If curl fails, restart Flask in window 1. If curl succeeds, check Java is using the default URL. A custom URL can be passed as the second argument: `sh run.sh 0 http://127.0.0.1:5000`.
- **Enrollment says the roll is already enrolled:** choose a different test roll. Enrollments and attendance are in `server/attendance.sqlite3`; deleting this file resets the demo and removes all those records.
- **Camera fails to open:** check macOS **System Settings → Privacy & Security → Camera** for Terminal permission, close other camera apps, and restart Java. If permission was just granted, run `sh run.sh` again.
- **Attendance says already marked:** the database allows one attendance record per roll number per local date. Use a different test roll or test another day.

Keep this prototype on the same Mac. Its API has no authentication, and the Java client reports its own movement-check result.

## Try enrollment, match, and attendance

Enter a roll number and name, face the camera alone in good light, and click **Enroll one face**. The embedding is sent to Flask and stored in the server's `attendance.sqlite3`. The preview asks Flask for matches about twice per second. Click **Start movement check** when the enrolled face is recognized, then follow the random turn direction and return to center. When the same roll completes the challenge, Flask records the daily attendance and the result appears in the preview. Repeating it that day returns `already_marked` instead of making a duplicate.

Use only your own face for this demo. Student names, roll numbers, embeddings, and attendance are sensitive. The database is ignored by Git; do not commit or share it. Before deployment, the system needs authentication, HTTPS, server-verified challenge sessions, a tested anti-spoofing method, threshold evaluation, access controls, consent, retention and deletion rules, and secure backups.

## Implementation notes

`GatePreview.java` captures frames, runs YuNet/SFace, and sends enrollment/match requests. `AttendanceApi.java` implements the JSON HTTP client. `MovementChallenge.java` checks the demonstration head motion. `server/app.py` validates embeddings, does cosine matching, and writes attendance using SQLite transactions and a unique `(roll, date)` constraint. The match threshold and margin are starting values and need real evaluation before any operational use.
