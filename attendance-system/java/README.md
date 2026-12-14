# School gate · Java recognition preview

YuNet detects faces and five landmarks. SFace aligns each face and produces a 128-number vector (embedding). The preview compares normalized vectors using cosine similarity. A possible match shows a large green roll number and light green name; an unmatched face gets a red box and `UNKNOWN FACE` label. It displays the number of faces, preview FPS, and combined detection and matching time. Red means no sufficiently distinct match in the enrolled roster, not that the camera knows who was expected. It does not mark attendance or send messages. A printed photo or screen can still produce a possible match.

## Run on macOS

Install a JDK version 17 or newer. From the repository root run

```sh
cd attendance-system/java
sh run.sh
```

Allow camera access if macOS prompts, then run `sh run.sh` again. OpenCV's first camera attempt can exit after requesting permission, before macOS finishes granting it. Close the preview window to release the camera. If you have a second camera, try `sh run.sh 1`. If the camera still fails to open, check System Settings → Privacy & Security → Camera for Terminal and close other camera apps.

For a local demo, enter your roll number and name in the separate boxes, face the camera alone in good light, and click **Enroll one face**. Wait for `Enrolled` on the video. Step out, come back, and check for `Possible match` with the same roll number and name. Only one vector per roll number is stored, so this is a learning prototype; do not enroll real students until the school has the required consent and data handling process. Use distinct roll numbers. The private biometric vectors and identifiers are stored in `data/embeddings.bin`, excluded from Git, and replaced atomically when enrolling. Existing enrollments made as `0001/name` are read as roll `0001` and name `name`; the file is upgraded on the next enrollment. Back up this file securely if you need to keep enrollments. Deleting the file clears the demo roster.

For the next demonstration, click **Start movement check** while your recognized face is alone and facing forward. Follow the random LEFT or RIGHT instruction by turning your head until your nose moves toward that side of the screen, then return to the center. The code checks three consecutive frames for the turn and the return within eight seconds, while the same enrolled roll stays visible. A still photo is unlikely to satisfy the sequence, but moving a printed photo, replaying video, or manipulating the camera feed may pass. **This is an educational motion challenge, not validated liveness or presentation attack detection. A pass must never mark a student present or notify parents.** A production gate needs tested anti-spoofing, calibrated matching and an exception process before automated attendance.

The launcher downloads [OpenCV Java 4.9.0-0](https://repo.maven.apache.org/maven2/org/openpnp/opencv/4.9.0-0/), [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet), and [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) once, checks SHA-256 and caches them locally. Allow about 150 MB for downloads. Later launches can run offline.

## Read the code

Start in `GatePreview.java` at `capture`. The camera supplies one image per read. Resizing limits the work while preserving the image proportions. The detector returns one row per face: four values for the box, ten for the five landmarks, and one confidence score. `alignCrop` uses those landmarks to make an aligned face image. `feature` produces the 128-number vector. The code divides it by its length (L2 normalization), takes a dot product against each stored normalized vector (cosine similarity), and compares the top two scores. `EmbeddingStore.java` saves vectors locally without SQL.

FPS measures the preview loop over about a second. The millisecond timer covers YuNet, SFace, and comparisons. The 0.363 similarity threshold comes from OpenCV Zoo's SFace demo; the extra 0.08 separation between the top two scores is a conservative prototype choice. Neither value is validated for the school's students. Recognition can be wrong even when a label appears, so this preview never marks attendance.

YuNet reference — Wu, Peng and Yu (2023), [YuNet: A Tiny Millisecond-level Face Detector](https://doi.org/10.1007/s11633-023-1423-y).
