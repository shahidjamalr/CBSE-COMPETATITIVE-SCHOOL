# GateVision Java camera pilot

Use a Java 17+ JDK and a local Python environment with the packages in [the server guide](../server/README.md). The camera and face matching run on the gate computer. The Java client accepts only an HTTP URL on the numeric loopback address `127.0.0.1` and never follows a redirect. Keep the gate process and its SQLite database on this machine.

**Pilot only.** A moving photograph or video may fool the head-turn check. A match does not establish that a child is safe inside the school. Use fictional records or your own face with permission. Do not depend on this pilot for official attendance, unattended school operations or parent alerts. Preserve an independent manual attendance option.

**Want to stand still?** Follow [Passive liveness](PASSIVE.md) for the two-second hold, five-second decision window and separate practice register. Both Flask and Java must be in passive mode. The normal launch commands below use a head turn.

## Lesson 1 · Test with the camera off

From the project root on macOS, after creating the server virtual environment, run the following.

```sh
cd java
../server/.venv/bin/python -B test_gate.py
```

The first run fetches OpenCV, YuNet and SFace and checks the files' SHA-256 hashes. To prepare only those dependencies, use `sh run.sh --prepare`. The test starts a temporary Flask server with fresh keys and a disposable SQLite database. Java submits invented 128-number vectors and simulated head positions or liveness scores to separate motion and passive test servers. The test confirms that an interrupted capture cancels, another person cannot finish the same check, and two successful check-ins for the same roll leave one row. A portrait screenshot appears in `.cache/portrait-check.png`.

**What to observe.** A database constraint protects the first arrival time even when the same roll completes a second check. This property is called idempotence. The synthetic test exercises the software path. Read [the vision checks](VISION.md) for separate model and image quality tests.

## Lesson 2 · Start the local server

Open a fresh Terminal window in the project root. Keep the following command running.

```sh
cd server
.venv/bin/python app.py
```

Check the [health endpoint](http://127.0.0.1:5055/health). Look for `ccs-face-attendance-api`, API version 2, mode `gate` and status `ok`. The gate server creates private credentials under `server/.gatevision/`. Leave these files out of Git, messages and screenshots.

**What to observe.** The health page with no key omits the enrollment count. An authorized Java client receives that count. Enrollment and check-in use different bearer keys. Anyone with the enrollment key can enroll, so restrict access to the computer and keep the enrollment credential out of the unattended operating system account. The two files on one development account are a convenience for this local exercise.

## Lesson 3 · Deliberate enrollment

Press **⌘N** in Terminal and open the project root in window 2. The following command starts a camera. Skip this step if you only want the synthetic pilot.

```sh
cd java
sh run.sh --enroll
```

Enter a roll number and name. Stand alone in good light with your face centered. Choose **Enroll one face** when the button becomes available and hold still. Java uses the face currently displayed followed by five clear, consistent frames. If the face disappears, a second face appears, the pose changes too far or the frames disagree, capture cancels. A new click is required. Close the enrollment window before starting the gate.

**What to observe.** YuNet locates the face and five landmarks. SFace aligns the image and produces a 128-number embedding. Java normalizes the embeddings and their average to length one. The local enrollment API receives the averaged vector, roll, name and selected gate mode. The vector is sensitive biometric data.

## Lesson 4 · Hands-free demonstration

In the same window 2, from the Java directory, choose one command.

| Display | Command |
| --- | --- |
| Laptop | `sh run.sh` |
| Vertical terminal | `sh run.sh --portrait` |
| Vertical terminal on camera 1 | `sh run.sh --portrait 1` |

Stand alone. Look straight, follow the random left or right prompt **as seen on screen**, then face the camera again. Step away after the confirmation. There is no enrollment button in either gate view. Portrait mode scales to the display, preserves the camera aspect ratio, and clears the name and roll when check-in completes. The [staff dashboard](http://127.0.0.1:5055/dashboard) requires a staff login for live records. The [demo dashboard](http://127.0.0.1:5055/dashboard?demo=1) shows fictional examples only.

**What to observe.** The gate samples about once every 150 milliseconds. Each request contains one fresh embedding and the horizontal nose offset relative to eye spacing. Flask requires three same-roll center observations, three directed turn observations and three return observations. The server issues a short-lived one-use ticket after the return. Java supplies this final ticket to the attendance endpoint. Old overlays never advance the check. The gate still supplies the actual measurements, so this exercise does not validate anti-spoofing.

## Troubleshooting

- **Missing key or unexpected API reply.** Check that window 1 runs the updated gate server. Close an outdated local instance and restart it. Java reads `../server/.gatevision/device.key` in gate mode or `../server/.gatevision/enroll.key` in enrollment mode. A separately configured installation can provide `GATEVISION_DEVICE_KEY` and `GATEVISION_ENROLL_KEY` through the corresponding process environment. Custom server state directories require matching Java keys. Keep the keys private.
- **Port in use.** Use the same port in both Terminal windows. For example, run `ATTENDANCE_PORT=5056 .venv/bin/python app.py` in the server directory and `ATTENDANCE_PORT=5056 sh run.sh` in the Java directory. An explicit local URL can follow the camera index, as in `sh run.sh --portrait 0 http://127.0.0.1:5056`.
- **Camera unavailable.** Close other camera apps, check Terminal under macOS System Settings → Privacy & Security → Camera, and try camera index 1. Close the camera window to release the camera. Press **Control+C** in window 1 to stop Flask.
- **Unknown or unstable match.** Check enrollment count and mode, then try even front lighting and a clear single-face view. Avoid lowering the threshold to force a match. Use a manual check when uncertain.

## Code map

| File | Responsibility |
| --- | --- |
| GatePreview.java | OpenCV capture and the Swing window |
| GateDisplay.java | Vertical gate presentation |
| FaceQuality.java and EnrollmentBatch.java | Quality checks, consistency and averaging |
| PassiveLiveness.java and PassiveCheck.java | Two MiniFASNet predictions per sample and the camera-free model check |
| GateFlow.java | Fresh observations, server prompts, completion and reset |
| AttendanceApi.java and ReplyJson.java | Authenticated local HTTP and structured replies |
| ../server/recognition.py | Cosine scores and the server's motion and passive checks |

The earlier MovementChallenge.java and EmbeddingStore.java learning examples are outside the active build.
