# GateVision local pilot

Start with your computer. This exercise needs no purchased terminal, cloud service or message provider. Use synthetic examples first. A staffed, supervised evaluation with consenting adults and an independent attendance fallback is still needed before considering any school use. Keep the Flask development server on the loopback address.

## Choose the gate mode

The commands and camera lab below teach the default head-turn exercise. For a person who stands still, use the [passive pilot guide](../java/PASSIVE.md) instead. It explains the two-model check, timed decision and isolated practice register. The local lab still illustrates head turns in either server mode.

## Learn in five steps

| Step | Exercise | What to notice |
| --- | --- | --- |
| 1 | Start Flask below and open [Camera lab](http://127.0.0.1:5055/learn). Choose **Known face**, then **Compare faces**. | YuNet locates a face. SFace turns the aligned crop into 128 values. This illustration uses fictional vectors. |
| 2 | Try **Close scores**. Predict the outcome before opening **Save**. | Scores of 0.69 and 0.67 both clear 0.363. Their difference is 0.02, below the 0.08 margin. The server declines the match. These numbers are pilot settings. |
| 3 | Compare **No movement** with **Second visit**. | A stationary reading never completes the challenge. A second valid visit keeps the first time. The lesson uses a separate in-memory SQLite database for each request. |
| 4 | Follow [the Java vision exercise](../java/VISION.md) and [the gate integration test](../java/README.md). | The vision test uses OpenCV and its sample. The integration test sends invented vectors over a real local HTTP connection. Neither starts the camera. |
| 5 | Follow [staff account setup](ACCESS.md), then [the office exercises](OFFICE.md). | A viewer can read. An administrator can correct a check-in and explain why. The original remains available. |

## Terminal window 1 · Flask

From the project folder, open the server directory. These commands set up the environment on first use.

```sh
cd server
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

For an existing installation, [make and verify a backup](BACKUP.md) before updating. The server adds staff, review and outbox tables on startup. It checks the database type and keeps the existing attendance and roster tables.

Start Flask in the server directory. For later runs, this is the only command needed there.

```sh
.venv/bin/python app.py
```

Wait for `Running on http://127.0.0.1:5055`. Leave this window running. Press **Control+C** here to stop Flask. Restart Flask after changing the Python code or templates.

- Open the [demo dashboard](http://127.0.0.1:5055/dashboard?demo=1) to explore 120 fictional students. Demo pages and exports use generated data. They never load the live roster or write sample rows to SQLite.
- Open the [live dashboard](http://127.0.0.1:5055/dashboard) to read the local register. The live dashboard requires a staff account. It works without a connected camera. The **Live** selector refers to the data source and gives no information about camera status.
- The [health check](http://127.0.0.1:5055/health) should return HTTP 200 and identify `ccs-face-attendance-api`. On macOS, AirTunes can answer on port 5000 with HTTP 403. Restart both updated programs to use 5055. If 5055 is busy, set the same `ATTENDANCE_PORT` in both windows. See [Java troubleshooting](../java/README.md#troubleshooting).

## Terminal window 2 · Test, then enroll

Press **⌘N** in Terminal and return to the project root. Keep Terminal 1 running. Start with the camera-free checks.

```sh
cd java
sh check-vision.sh
../server/.venv/bin/python -B test_gate.py
```

For an optional supervised test, in the same Java folder run `sh run.sh --enroll`. Enter your own test roll and name and hold still. Six consistent frames are averaged. Close the window. Run `sh run.sh` for the laptop or `sh run.sh --portrait` for a tall screen. Do not enroll students in this pilot. The local database stores sensitive face embeddings.

The single-gate server compares each fresh embedding with the roster. After three centred readings it randomly asks for a left or right turn, then a return. Each stage needs three readings. Stale observations, missing matches and identity changes interrupt the sequence. A completed challenge creates a single-use ticket lasting three seconds. One gate and one Flask process share this in-memory state. A restart discards incomplete attempts. The gate supplies the landmark measurements, and the challenge can be fooled. It is not certified presentation attack detection.

## Reading reports

- Select a date to see its enrolled students. The **Present** and **Absent** counters filter the log. Select **Total students** to clear the filters. Use **Students** for a longer, sortable register.
- **Absent** means there was no recorded check-in. A missed scan, holiday or closed school can also produce that result. Verify absences before acting on them. The dashboard uses Indian Standard Time. Keep the computer clock accurate.
- The chart covers 7, 14 or 30 calendar days ending on the selected date. Its daily average includes each day with enrolled students, including weekends. A dash indicates there is no roster. Select a point for that date's details. **Reports** lists 30 daily summaries.
- **Export CSV** downloads the entire selected day regardless of search or status filters. Import the roll column as text to preserve leading zeros. Each row in **Reports** has a separate download. Demo filenames start with `demo-`.


## Operations

- **Staff** can open [Office](http://127.0.0.1:5055/office) from the live dashboard for corrections, history, unsent notification previews and monthly exports. The buttons on the [3D tour](http://127.0.0.1:5055/experience?demo=1) lead to fictional data. The standalone [GateVision-3D.html](static/GateVision-3D.html) works offline.
- **Backups** can be [verified and restored](BACKUP.md) into a fresh path. Keep the database, credentials, backups and exports on protected storage outside Git. No backup scheduler is enabled.
- **Optional office sync** has a [local outage exercise](SYNC.md). A gate check-in and its pending work commit together. The worker is off by default. Only allowlisted roster and attendance fields can sync. The separate office database has no face vector column. Choose one authoritative place for corrections. They are local to the database where they are made.
- **Parent messages** remain previews. GateVision neither stores contact numbers in this pilot nor sends alerts. A missed scan or match is insufficient evidence of a child's location or safety.

Run the local Python checks from this directory.

```sh
.venv/bin/python -B -m unittest discover -v
```

## Interview exercise

Trace one record from `GatePreview.java` to `/api/matches`, then `recognition.py` and `/api/attendance` in `app.py`. Explain why face similarity, a movement sequence and a unique database key solve three different problems. Show what happens when the face stays still, two candidates are close or a check-in is retried. Describe the limits of the experiment as well as the test results.
