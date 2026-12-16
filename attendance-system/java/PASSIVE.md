# Stand-still check-in pilot

The person looks straight at the camera. Java checks each usable sample for signs of a print or screen. Flask needs a clear match to the same enrolled person and at least ten qualifying readings spanning two continuous seconds. At five seconds an undecided attempt stops. Step away before trying again.

**For supervised testing only.** Use your own face or a consenting adult volunteer. Keep school attendance independent. An ordinary camera and a software model can still accept an attack or reject a live person. A check-in cannot prove a child entered safely.

## 1. Test without a camera

Start in the attendance project folder, with Java 17+ and the [Flask environment](../server/README.md) ready.

```sh
cd java
sh run.sh --check-passive
../server/.venv/bin/python -B test_gate.py
```

The first command after changing folders downloads and verifies the model files and three public MiniVision examples in the ignored `.cache` folder. It runs YuNet and both MiniFASNet networks on those examples. T1 should qualify as a single reading. Neither F1 nor F2 should qualify. No image is enrolled. Use `sh run.sh --prepare --passive` if you just want the model files.

The Python command starts disposable servers on random local ports. Java uses invented embeddings and scores to exercise both modes, including interruptions and repeat visits. The test checks that the second successful visit leaves one row. To run the Flask tests from the project root, use `cd server` followed by `.venv/bin/python -B -m unittest discover -q`.

## 2. Start Flask in Terminal window 1

If the old GateVision server is running, use **Control+C** in its Terminal first. From the project root, run the following.

```sh
cd server
GATEVISION_LIVENESS=passive .venv/bin/python app.py
```

Leave this window running. Check [the local health page](http://127.0.0.1:5055/health) for `"mode":"gate"` and `"liveness":"passive"`. If your server uses a different `ATTENDANCE_PORT`, use the same port in both windows. Use a single gate client and a single Flask process.

The default file is `server/passive-pilot.sqlite3`. It starts empty. It keeps test enrollments and attendance between restarts, including sensitive face vectors. Existing school records are never imported. Leave `ATTENDANCE_DB` unset to use this default. A SQLite file marker prevents opening an existing ordinary register as the pilot or opening a pilot register in ordinary mode. Pilot enrollments and check-ins do not create sync or parent notification jobs.

## 3. Enroll once in Terminal window 2

Press **Command+N** in Terminal. In this new window, start from the project root.

```sh
cd java
sh run.sh --passive --enroll
```

This starts the camera. Enter a test roll and name, look straight ahead in even light and click **Enroll one face**. Wait for the six-frame enrollment to succeed. Close this Java window. Enrollment is a separate trusted operator action and does not run the passive check or mark attendance.

## 4. Scan in the same second Terminal

```sh
sh run.sh --passive
```

For a tall gate screen use `sh run.sh --passive --portrait`. Only one camera window should run at a time. The passive client refuses a head-turn server. Check the health page if the mode is wrong. Never lower a threshold to fix a failed scan.

The name and roll appear briefly after Flask confirms the check-in. A repeat visit keeps the first arrival time for that school day. After success or rejection, step entirely out of view for at least 350 milliseconds. A timeout or a failed check needs another attempt or a manual check. If the connection breaks during a save, verify the register before assuming the outcome.

To see the practice register, create a staff account in the pilot database once. From the `server` folder in a free Terminal run `GATEVISION_LIVENESS=passive .venv/bin/python -m flask --app app staff-add pilot1 --role admin`. Follow the [staff guide](../server/ACCESS.md), then open [the local dashboard](http://127.0.0.1:5055/dashboard). The demo dashboard always shows fictional rows.

To return to the head-turn exercise, close Java, stop Flask with **Control+C** and use the [normal launch commands](README.md) in both windows.

## How the decision works

| Component | Job |
| --- | --- |
| [GatePreview](GatePreview.java) | YuNet finds the face and five landmarks. Only one clear, complete, front-facing face can advance. |
| [PassiveLiveness](PassiveLiveness.java) | Checks for a frozen frame. Two networks see different amounts of the original background around the same face. Their live-class scores are averaged. |
| [FaceQuality](FaceQuality.java) | SFace turns an aligned view into 128 numbers. Java sends the vector and score to the authenticated local API. The camera images stay in memory. |
| [Flask decision](../server/recognition.py) | Compares the vector to the roster by cosine similarity and checks the difference between the two best matches. It times consecutive qualifying readings and issues a short-lived single-use ticket for one roll. |
| [Check-in](../server/app.py) | Checks the ticket again after locking the register. SQLite allows one check-in per roll and school date. |

The score is a model output, not a measured probability that a visitor is genuine. The following pilot settings need evaluation at the actual gate.

| Live score | Result |
| --- | --- |
| At least 0.90 | Counts only if identity and quality also pass. |
| Above 0.20 and below 0.90 | Discard progress and retry within the remaining time. |
| At most 0.20 | Stop this attempt. No attendance ticket. |

An unknown or ambiguous identity, repeated frame, blur or long gap breaks the streak. Multiple people during an attempt or a change of identity stops it. Samples less than 55 milliseconds apart cannot accelerate the timer. A gap over 800 milliseconds starts a new streak. The ticket expires after at most 800 milliseconds and never outlives the server's five-second window. This window limits the decision, not camera startup, rendering or network latency.

## Before any school use

Test the actual hardware under supervision with consenting adults and an independent register. Try real arrivals, printed photos, phone photos, replayed videos, two people, backlight and low light. Check first and repeat visits and interruptions. Count accepted attacks, wrong identities, missed genuine arrivals and timeouts separately. Measure elapsed time from first face to confirmed save. A handful of examples cannot establish reliability.

The local server trusts the camera client and its private key to report measurements. Software-only checks cannot establish that a compromised device supplied genuine frames. Keep the gate local and protect its keys and database. Establish permissions, data retention, access controls and a non-biometric alternative before considering student use.

## Model sources

- [MiniVision Silent Face Anti-Spoofing](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/b6d5f04ad78778917853b25c778acef6d5626d15/README_EN.md) provides the MiniFASNet architecture, [license](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/b6d5f04ad78778917853b25c778acef6d5626d15/LICENSE) and [public examples](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/tree/b6d5f04ad78778917853b25c778acef6d5626d15/images/sample).
- [DeepFace ONNX exports](https://github.com/serengil/deepface_models/releases/tag/v1.0) and [the reference inference code](https://github.com/serengil/deepface/blob/dca53cb0352353ffe846063c5a1bc44630f49476/deepface/models/spoofing/onnx/FasNet.py) define the two inputs. MiniFASNetV2 uses a 2.7× crop and MiniFASNetV1SE uses a 4× crop. Both take 80×80 BGR float pixels in the original intensity range. The exported networks already apply softmax. Class 1 is the live score.
- [run.sh](run.sh) verifies SHA-256 digests before use. Models, example images and private data stay outside Git.
