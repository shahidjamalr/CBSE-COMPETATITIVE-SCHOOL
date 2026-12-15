#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p .cache
fetch() {
    file=$1
    url=$2
    expected=$3
    if [ -f "$file" ] && [ "$(shasum -a 256 "$file" | cut -d' ' -f1)" = "$expected" ]; then
        return
    fi
    echo "Downloading $file"
    curl -fL --retry 2 -o "$file.part" "$url"
    if [ "$(shasum -a 256 "$file.part" | cut -d' ' -f1)" != "$expected" ]; then
        rm -f "$file.part"
        echo "Unexpected download for $file. Check the source before using it." >&2
        exit 1
    fi
    mv "$file.part" "$file"
}
fetch .cache/opencv.jar https://repo.maven.apache.org/maven2/org/openpnp/opencv/4.9.0-0/opencv-4.9.0-0.jar 17823d249cb8ba18bc3cdb878db84936694d1cfaeac0f95517e320c8a8c458d9
fetch .cache/yunet.onnx https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx 8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4
fetch .cache/sface.onnx https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx 0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79
if [ "${1-}" = "--prepare" ]; then
    printf '%s\n' 'Verified OpenCV, YuNet and SFace. Camera is off.'
    exit 0
fi
javac --release 17 -encoding UTF-8 -cp .cache/opencv.jar -d .cache GatePreview.java GateDisplay.java AttendanceApi.java ReplyJson.java GateFlow.java FaceQuality.java EnrollmentBatch.java
exec java -Djava.net.preferIPv4Stack=true --enable-native-access=ALL-UNNAMED -cp .cache/opencv.jar:.cache GatePreview "$@"
