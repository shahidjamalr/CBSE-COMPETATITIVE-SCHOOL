# Face Attendance — local prototype

## GateVision dashboard and Java camera

For a check-in without a head turn, start with [the passive liveness pilot](java/PASSIVE.md). It has a camera-free model test and a separate practice register. Keep official attendance independent during evaluation.

Start with [the step-by-step pilot guide](server/README.md). Open the [interactive camera lab](http://127.0.0.1:5055/learn) once the server starts. The [Java camera](java/README.md) has separate enrollment, laptop and portrait display modes. The local [staff office](server/OFFICE.md) supports reviewed corrections and unsent parent previews. A [fictional demo](http://127.0.0.1:5055/dashboard?demo=1) needs no staff account. The head-turn exercise has not been validated against spoofing. Keep the pilot separate from official attendance.

## Earlier Python prototype

The instructions below cover the separate Python-only staff interface. It uses a different database from the Java camera and GateVision dashboard.

Maintain a school roster and attendance register, with optional webcam face enrollment and recognition. Staff can mark attendance manually before camera recognition is enabled. Attendance is saved in a local SQLite database. The program does not upload images or keep the original camera frames. When faces are enrolled, it stores embeddings, which are sensitive biometric data.

## Set up

Python 3.10+ is needed. A webcam and the model files are needed when you turn on face enrollment and scanning. From this folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

For camera features, run `python download_models.py` once. Recognition runs offline afterward. The models come from the [OpenCV Zoo YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) and [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) projects. If the script cannot reach GitHub, download `face_detection_yunet_2023mar.onnx` and `face_recognition_sface_2021dec.onnx` from those pages and place them in `models/`.

## School staff interface

Set a long local staff password and start the browser interface:

```bash
export ATTENDANCE_ADMIN_PASSWORD='replace-this-with-a-long-private-password'
python webapp.py
```

Open `http://127.0.0.1:5000` on the **same computer**. Sign in and add students one at a time, or import a CSV roster using the downloadable template (`student_id,name,class_name`). Students can be marked present manually without any face enrollment. The register shows all students as Present or Absent and has a quick **Mark present** action. Staff can correct an entry with a reason, filter by class, and export CSV. Face enrollment is optional; it captures three samples and rejects a close match to an existing student ID. The staff password is set in your terminal and is not committed to GitHub. Use a restricted school computer account and keep the database securely backed up. The interface binds only to `127.0.0.1`; it is not an internet service or a phone-accessible server.

## Parent arrival alerts

The entrance camera is designed to scan without a staff member standing beside it. Add each parent or guardian number with recorded permission in **Students**. A first successful match on a school day creates one local arrival alert per guardian; manual check-in can do the same. Later repeated scans do not create another alert. If staff correct an erroneous attendance entry before delivery, the queued alerts are canceled. Corrections after an alert is sent need a follow-up message or phone call.

**Delivery is not connected yet:** the **Parent alerts** screen shows queued records, and no SMS or WhatsApp message is sent. Connecting a provider requires the school to choose a channel, set up its sender account and approved message, and supply credentials outside GitHub. A suitable message is: “CBSE Competitive School: Attendance for [student] was marked at [time] today.” The phone decides whether a message makes a sound; the software cannot force it to ring.

**Camera attendance is currently locked.** The scan page disables Start camera, the scan API returns HTTP 503, and the CLI scan command raises an error unless a liveness verifier is supplied. The verifier interface is `is_live(frame, face)`, but no production verifier is included. Three matching frames do not prove liveness. Before unattended use, integrate and validate presentation attack detection on the entrance camera against prints and phone-screen replays, then test false matches, lighting, outages, and notification retries. Continue a manual attendance fallback. A recognition match alone is not proof that a child is safe inside the premises.

If you used an earlier version, the first start makes a database backup and migrates the roster so students can exist without face embeddings. The original attendance entries are preserved.

Make a consistent backup before software updates and at least weekly:

```bash
python attendance.py backup
# Or write a new backup to a secure external drive:
python attendance.py backup --output /path/to/secure-drive/attendance-2026-11-29.db
```

Backups contain biometric embeddings and student records. The default backup stays on the same computer, so it does not protect against disk failure. Keep a second encrypted copy under school control, test restoration on a separate machine, and set a retention schedule. Do not put the database or any backup on GitHub.

## Command-line use

```bash
python attendance.py enroll STU001 "Asha Kumar" "Class 10"
python attendance.py enroll STU002 "Rahul Singh" "Class 10" --camera 1
python attendance.py students
# Camera scan is locked until a validated liveness verifier is installed.
python attendance.py report
python attendance.py report --day 2026-11-28 --csv data/attendance-2026-11-28.csv
python attendance.py delete STU001
```

During enrollment, keep exactly one face visible and press **Space** three times with small angle changes. `--camera 1` selects another camera. Once a validated liveness verifier is integrated, unknown or uncertain faces are not marked; a confident match must persist for three frames, and a student receives only one entry per calendar day according to the computer's local time. The daily report shows all enrolled students as Present or Absent. `delete` removes the student's embedding and attendance history.

For a separate database, pass `--db /path/to/attendance.db` before the command. The default is `data/attendance.db`. Keep that file restricted to authorized staff and back it up securely. Obtain informed consent (and guardian consent where appropriate) before enrollment. Provide a non-biometric attendance option and a process to correct mistakes.

## Limits and next steps

This is a prototype, not a production attendance system. A printed photo or phone screen may fool face matching; the three-frame check is **not** liveness detection. The scan remains locked until a verifier is integrated and tested. The daily register still needs review and correction. Lighting, camera angle, masks, and similar-looking people affect accuracy. The `0.50` similarity threshold and `0.05` margin are starting values, not validated accuracy guarantees. Test with consenting volunteers and tune them before broader use. For deployment, add access control, encryption, audit logs, retention rules, and an administrator interface.

Run local logic tests with `python -m unittest discover -s tests -v`. Camera and model inference need to be tested on a machine with the installed dependencies, downloaded models, and an attached camera. The confidence threshold must be calibrated against consenting students in school lighting before official attendance use.
