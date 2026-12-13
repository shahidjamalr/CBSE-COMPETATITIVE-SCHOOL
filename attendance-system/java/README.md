# School gate · Java camera preview

This first Java milestone draws a green rectangle and five yellow landmarks on each detected face. It displays the number of faces in the current frame, preview FPS and YuNet inference time. Frames stay in memory. This preview does not identify students, verify liveness, record attendance or send messages.

## Run on macOS

Install a JDK version 17 or newer. From the repository root run

```sh
cd attendance-system/java
sh run.sh
```

Allow camera access if macOS prompts, then run `sh run.sh` again. OpenCV's first camera attempt can exit after requesting permission, before macOS finishes granting it. Close the preview window to release the camera. If you have a second camera, try `sh run.sh 1`. If the camera still fails to open, check System Settings → Privacy & Security → Camera for Terminal and close other camera apps.

The launcher downloads [OpenCV Java 4.9.0-0](https://repo.maven.apache.org/maven2/org/openpnp/opencv/4.9.0-0/) and the [March 2023 YuNet model](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) once, checks SHA-256 and caches them locally. Allow about 110 MB for downloads. Later launches can run offline.

## Read the code

Start in `GatePreview.java` at `capture`. The camera supplies one image per read. Resizing limits the work while preserving the image proportions. The detector processes the whole preview and returns one row per detection. In `drawFaces`, the first four values describe the box, the next ten locate the eyes, nose and mouth corners, and the last value is the confidence score.

FPS measures the preview loop over about a second. The millisecond timer covers only the call to YuNet. A face in a photograph can be detected too, which is why this preview never marks attendance.

YuNet reference — Wu, Peng and Yu (2023), [YuNet: A Tiny Millisecond-level Face Detector](https://doi.org/10.1007/s11633-023-1423-y).
