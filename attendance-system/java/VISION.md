# Learn the camera pipeline without a camera

Run the following in the `java` directory with JDK 17 or later.

```sh
sh check-vision.sh
```

The script verifies the cached OpenCV library and both models using `run.sh --prepare`. The first run can download missing dependencies. It compiles [VisionCheck.java](VisionCheck.java) and [FaceQuality.java](FaceQuality.java), then runs Java locally. The test does not open a camera, call Flask, save a face vector or mark attendance.

## Read the result

| Stage | What Java does | What to check |
| --- | --- | --- |
| 1. Detection | YuNet searches a blank frame and a public test image. | Zero faces in the blank frame, one in the test image. |
| 2. Landmarks | Read a 15-number detection row. | Four numbers for the box, ten for five points and one detection score. |
| 3. Alignment | SFace uses both eyes, the nose and the corners of the mouth to align the crop. | The positions help put faces in a consistent orientation. |
| 4. Embedding | SFace converts the aligned face to a vector of 128 numbers. | Each number is one learned feature. These numbers represent the face jointly. |
| 5. Normalization | Divide every number by the square root of the sum of the squares. | A valid vector now has length 1. |
| 6. Similarity | Take the dot product of two normalized vectors. | The same fixture under slight brightness changes should have a cosine close to 1. |

**Try the math.** Consider two shortened vectors, `[1, 0]` and `[0.8, 0.6]`. Both have length 1. Their dot product is `1 × 0.8 + 0 × 0.6 = 0.8`. The same calculation runs over all 128 components for SFace. A score of 0.8 does not mean an 80% probability of the correct identity.

On the development Mac, the sample detection was about 31 × 40 pixels, with a YuNet score near 0.915. SFace produced 128 values and the lowest cosine across slight brightness changes was about 0.998. Different OpenCV versions and processors may give slightly different numbers.

**Why did enrollment decline an image that produced an embedding?** The face was too small and the detection score was below the pilot's enrollment threshold. The test deliberately calls SFace separately so you can see that detection and feature extraction can work on a photograph.

## Get the public fixture on a new computer

If the output says **PARTIAL CHECK**, Java has tested enrollment logic and a blank frame, but has skipped face detection on the sample and SFace feature extraction. The project excludes the local cache from Git. For the full test, save the public [OpenCV sample](https://github.com/opencv/opencv/blob/4.x/samples/data/messi5.jpg) to `.cache/sample.jpg` in the Java directory, then rerun the check. On macOS you can also run these commands.

```sh
mkdir -p .cache
test -e .cache/sample.jpg || curl -fL https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/messi5.jpg -o .cache/sample.jpg
sh check-vision.sh
```

Java verifies the sample's SHA-256 before decoding it. Use the published file unchanged. Never use a student photo as the test fixture.

## Follow an enrollment through the code

1. [GatePreview.java](GatePreview.java) runs YuNet and checks that one face fills enough of the view.
2. [FaceQuality.java](FaceQuality.java) checks a detection score of at least 0.95, at least 100 pixels in each box dimension, visible landmarks and a roughly level, forward-facing pose. It resizes the face region to 112 × 112. A very dark or overexposed crop fails. So does a crop with too little edge detail, measured using the variance of the Laplacian.
3. [EnrollmentBatch.java](EnrollmentBatch.java) collects six frames. A missing face, an extra face or a failed quality check cancels the attempt. Each new normalized vector must score at least 0.60 against every earlier sample in this short burst. An inconsistent sample clears the batch.
4. Java averages the six vectors, normalizes the result and sends the one resulting vector to the local enrollment API. The similarity threshold for this short burst is distinct from the threshold for searching the roster.
5. During ordinary gate use, Java allows a head turn. The enrollment pose restriction would prevent that movement, so it applies only to enrollment.

## What remains to validate

The quality limits are pilot settings. Check them again with the actual camera, lighting and typical distances. A highly consistent six-frame sequence can still come from a picture or video. The movement check is an additional demonstration and does not establish reliable liveness.

Before operational use, run a supervised trial with consenting adults and test accounts. Compare accepted, rejected and missed attempts for enrolled and unfamiliar volunteers. Include repeated attempts, a second person entering the frame, low lighting, printed pictures and phone replays. Keep a manual review path and investigate every wrong match. One test image cannot establish accuracy or a safe threshold for school use.
