# Java camera + Flask / SQLite attendance prototype

YuNet detects faces and five landmarks. SFace aligns each face and creates a normalized 128-number embedding. Java sends embeddings to the Flask API. Flask compares them with embeddings stored in SQLite and returns a possible student match. Once that same match passes the camera-side head-turn and return challenge, Java asks Flask to record attendance. SQLite allows one attendance record per student per local date.

This is a learning prototype. The movement challenge has not been validated against spoofing. The attendance endpoint trusts the local Java program's `movement_check` flag, which can be forged by another API client. Do not use this for official attendance or parent notifications.

## Start Flask in Terminal window 1

From your project folder (`attendance-system` on GitHub or `face-attendance` on this Mac), open the server folder. On the first run, create a virtual environment and install Flask.

```sh
cd server
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

On this Mac, you can use these two commands on later runs.

```sh
cd "/Users/shahidjamal/Documents/Codex/2026-11-28/new-chat/face-attendance/server"
.venv/bin/python app.py
```

Wait for `Running on http://127.0.0.1:5055`. Open the [attendance dashboard](http://127.0.0.1:5055/) on this Mac. Leave this window running Flask. **Enter the Java commands in a different window.**

## Start Java in Terminal window 2

Press **⌘N** in Terminal to open a second window. The following commands open the project's `java` folder on this Mac and start the preview.

```sh
cd "/Users/shahidjamal/Documents/Codex/2026-11-28/new-chat/face-attendance/java"
sh run.sh
```

Java checks the [server identity](http://127.0.0.1:5055/health) before opening the camera. Allow camera access when prompted. For a second camera, use `sh run.sh 1`. Close the preview window to stop the camera and press **Control+C** in window 1 to stop Flask.

## Troubleshooting

- **HTTP 403 on port 5000.** macOS AirTunes can occupy that port. Stop any old attendance server with **Control+C** in its Terminal window. Restart both updated programs with the commands above. They now use port 5055 by default.
- **Java cannot verify the server.** In window 2, run `curl -i http://127.0.0.1:5055/health`. Look for HTTP 200, `"service":"ccs-face-attendance-api"` and `"status":"ok"`. If the check fails, look in window 1 for errors and verify that you ran the project's `server/app.py`. Once Flask is reachable, run `sh run.sh` again in window 2.
- **Port 5055 is busy.** Choose a free port. For example, run `ATTENDANCE_PORT=5056 .venv/bin/python app.py` from the server folder in window 1 and `ATTENDANCE_PORT=5056 sh run.sh` from the Java folder in window 2. Open the dashboard and health check on that same port. An explicit URL as the second Java argument overrides the environment setting, as in `sh run.sh 0 http://127.0.0.1:5056`.
- **Roll already enrolled.** Use the existing enrollment to test matching, or choose a different unused roll for a new test. Keep the enrollment and attendance database intact.
- **Camera fails to open.** Check macOS **System Settings → Privacy & Security → Camera** for Terminal permission. Close other camera apps and restart Java.
- **Attendance already marked.** SQLite allows one check-in per roll per local date. Check the dashboard for the first recorded time.

Keep this prototype on the same Mac. Its service check helps catch a wrong port. The API still lacks authentication, and the Java client reports its own movement-check result.

## Try enrollment, match, and attendance

Enter a roll number and name, face the camera alone in good light, and click **Enroll one face**. The embedding is sent to Flask and stored in the server's `attendance.sqlite3`. The preview asks Flask for matches about twice per second. Click **Start movement check** when the enrolled face is recognized, then follow the random turn direction and return to center. When the same roll completes the challenge, Flask records the daily attendance and the result appears in the preview. Repeating it that day returns `already_marked` instead of making a duplicate.

Use only your own face for this demo. Student names, roll numbers, embeddings, and attendance are sensitive. Git ignores the database. Do not commit or share it. Before deployment, the system needs authentication, HTTPS, server-verified challenge sessions, a tested anti-spoofing method, threshold evaluation, access controls, consent, retention and deletion rules, and secure backups.

## Implementation notes

`GatePreview.java` captures frames, runs YuNet/SFace, and sends enrollment/match requests. `AttendanceApi.java` implements the JSON HTTP client. `MovementChallenge.java` checks the demonstration head motion. `server/app.py` validates embeddings, does cosine matching, and writes attendance using SQLite transactions and a unique `(roll, date)` constraint. The match threshold and margin are starting values and need real evaluation before any operational use.
