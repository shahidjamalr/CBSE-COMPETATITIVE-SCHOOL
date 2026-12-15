#!/bin/sh
set -eu
cd "$(dirname "$0")"

# Use the same model versions and checksums as GatePreview. Never start the camera.
sh run.sh --prepare
javac --release 17 -encoding UTF-8 -cp .cache/opencv.jar -d .cache FaceQuality.java VisionCheck.java
exec java --enable-native-access=ALL-UNNAMED -cp .cache/opencv.jar:.cache VisionCheck
