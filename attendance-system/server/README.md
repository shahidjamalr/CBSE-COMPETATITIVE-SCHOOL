# GateVision attendance dashboard

Flask serves the local dashboard and the API for the [Java camera preview](../java/README.md). Both use `127.0.0.1:5055`. The older Python staff interface has its own database.

## Try the 3D tour

Open [GateVision-3D.html](static/GateVision-3D.html) directly in Chrome or Safari. On GitHub, use **Download raw file** to save the HTML, then double-click the saved file in Finder. Everything needed for the tour is inside the file. It works offline with JavaScript enabled.

Scroll, swipe or use the arrow buttons to move from the gate to face matching and check-in. The robot responds to your pointer. **Sound off** turns on optional ambient audio. The tour respects reduced motion and shows an illustration if WebGL is unavailable.

Choose **Sample register** to search eight fictional students by name or roll number and filter by status. The sample register runs entirely in the browser. It never opens a camera, contacts the attendance API or changes SQLite. The head turn in the description illustrates the prototype's movement check and does not establish reliable liveness.

When running this branch in Flask, [open the tour in demo mode](http://127.0.0.1:5055/experience?demo=1) or follow **3D tour** in the dashboard footer. The dashboard button returns to the corresponding live or demo dashboard. Opening [the dashboard](http://127.0.0.1:5055/dashboard) directly still skips the tour.

## Terminal window 1 · Flask

From the project folder, open the server directory. These commands set up the environment on first use.

```sh
cd server
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Start Flask in the server directory. For later runs, this is the only command needed there.

```sh
.venv/bin/python app.py
```

Wait for `Running on http://127.0.0.1:5055`. Leave this window running. Press **Control+C** here to stop Flask. Restart Flask after changing the Python code or templates.

- Open the [demo dashboard](http://127.0.0.1:5055/dashboard?demo=1) to explore 120 fictional students. Demo pages and exports use generated data. They never load the live roster or write sample rows to SQLite.
- Open the [live dashboard](http://127.0.0.1:5055/dashboard) to read the local register. The dashboard works without a connected camera. The **Live** selector refers to the data source and gives no information about camera status.
- The [health check](http://127.0.0.1:5055/health) should return HTTP 200 and identify `ccs-face-attendance-api`. On macOS, AirTunes can answer on port 5000 with HTTP 403. Restart both updated programs to use 5055. If 5055 is busy, set the same `ATTENDANCE_PORT` in both windows. See [Java troubleshooting](../java/README.md#troubleshooting).

## Terminal window 2 · Optional camera

Press **⌘N** in Terminal. Starting from the project folder in this new window, run the following commands.

```sh
cd java
sh run.sh
```

Java verifies the Flask service before opening the camera. Test only with your own face. Enroll a roll number and name, then complete the movement check. A successful camera check-in should appear within 10 seconds on the live dashboard for today. If the connection drops, the dashboard displays a warning and keeps the last successful results.

## Reading reports

- Select a date to see its enrolled students. The **Present** and **Absent** counters filter the log. Select **Total students** to clear the filters. Use **Students** for a longer, sortable register.
- **Absent** means there was no recorded check-in. A missed scan, holiday or closed school can also produce that result. Verify absences before acting on them. Months and dates follow the server's local calendar. Check the server clock and time zone.
- The chart covers 7, 14 or 30 calendar days ending on the selected date. Its daily average includes each day with enrolled students, including weekends. A dash indicates there is no roster. Select a point for that date's details. **Reports** lists 30 daily summaries.
- **Export CSV** downloads the entire selected day regardless of search or status filters. Import the roll column as text to preserve leading zeros. Each row in **Reports** has a separate download. Demo filenames start with `demo-`.

## Implementation and tests

The dashboard reads `/api/dashboard` and downloads `/api/reports/attendance.csv`. Both accept `?date=YYYY-MM-DD` and optional `&demo=1`. The former report link `/reports/attendance` opens the dashboard. All visual assets load locally. The WebGL robot reacts to the pointer, respects reduced motion and has a static fallback.

Java sends normalized 128-number SFace vectors to `/api/students/enroll` and `/api/matches`. Only a separate request to `/api/attendance` records a check-in. SQLite allows one entry per roll per local date. The reporting queries exclude enrollments after the selected day and never return face vectors.

From this directory, run the tests with `.venv/bin/python -m unittest -v test_dashboard`. Tests use temporary databases.

Keep this prototype on a private computer. Protect the ignored `attendance.sqlite3` file and CSV exports. The Flask development server has no staff login, and the API trusts the client's movement-check flag. Official use and parent alerts require access controls, consent, tested anti-spoofing, review of missed check-ins and secure backups.
