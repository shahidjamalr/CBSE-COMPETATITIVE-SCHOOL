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
# Only the passive pilot needs the two extra networks. Never launch a camera
# when asked to prepare downloads or check the public examples.
prepare=no
passive=no
examples=no
for arg in "$@"; do
    case "$arg" in
        --passive) passive=yes ;;
        --prepare) prepare=yes ;;
        --check-passive) passive=yes; examples=yes ;;
    esac
done

if [ "$passive" = yes ]; then
    weights=https://github.com/serengil/deepface_models/releases/download/v1.0
    fetch .cache/2.7_80x80_MiniFASNetV2.onnx "$weights/2.7_80x80_MiniFASNetV2.onnx" 2e0b0bdcdaf2ed0e8ceae7a8588a8b029c0f1bf2b15876eee942b68ce51bbb29
    fetch .cache/4_0_0_80x80_MiniFASNetV1SE.onnx "$weights/4_0_0_80x80_MiniFASNetV1SE.onnx" 1e2645be6e42759714f19ee23641366cf3d86cba5f169964880894a1fc188275
    echo "Verified both MiniFASNet models."
fi

if [ "$examples" = yes ]; then
    samples=https://raw.githubusercontent.com/minivision-ai/Silent-Face-Anti-Spoofing/b6d5f04ad78778917853b25c778acef6d5626d15/images/sample
    fetch .cache/image_T1.jpg "$samples/image_T1.jpg" f4455149f488f76205fdee5499ec5261d08ef6279a1cff7b778ea85405331e94
    fetch .cache/image_F1.jpg "$samples/image_F1.jpg" 4b11b5d7a8a8e4a88f5f16a5426a0a7692e39e5bb45bb03b4ebe5e1606336860
    fetch .cache/image_F2.jpg "$samples/image_F2.jpg" fbbea73450ae9d9bb555c8ccac77bf39d234261fe3be4190e3ed2999690c485f
    javac --release 17 -encoding UTF-8 -cp .cache/opencv.jar -d .cache PassiveLiveness.java PassiveCheck.java
    exec java -Djava.awt.headless=true --enable-native-access=ALL-UNNAMED -cp .cache/opencv.jar:.cache PassiveCheck
fi

if [ "$prepare" = yes ]; then
    printf '%s\n' 'Verified OpenCV, YuNet and SFace. Camera is off.'
    exit 0
fi
javac --release 17 -encoding UTF-8 -cp .cache/opencv.jar -d .cache GatePreview.java GateDisplay.java AttendanceApi.java ReplyJson.java GateFlow.java FaceQuality.java EnrollmentBatch.java PassiveLiveness.java
exec java -Djava.net.preferIPv4Stack=true --enable-native-access=ALL-UNNAMED -cp .cache/opencv.jar:.cache GatePreview "$@"
