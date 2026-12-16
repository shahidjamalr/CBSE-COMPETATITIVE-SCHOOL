import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.Locale;
import nu.pattern.OpenCV;
import org.opencv.core.Core;
import org.opencv.core.CvType;
import org.opencv.core.Mat;
import org.opencv.core.Scalar;
import org.opencv.core.Size;
import org.opencv.imgcodecs.Imgcodecs;
import org.opencv.objdetect.FaceDetectorYN;
import org.opencv.objdetect.FaceRecognizerSF;

/** Camera-free model and quality checks. No HTTP client or database is used. */
public final class VisionCheck {
    private static void check(boolean condition, String label) {
        if (!condition) throw new AssertionError(label);
    }

    private static void checkFramingHints() {
        Mat frame = Mat.zeros(450, 800, CvType.CV_8UC3);
        try {
            float[] row = {220, -12, 330, 444, 326, 150, 446, 150, 386, 230,
                           340, 310, 432, 310, .92f};
            check(FaceQuality.enrollmentIssue(frame, row, 1).startsWith("Step back"),
                    "A large cropped face with a weak score should move back");
            row[1] = 0;
            check(FaceQuality.enrollmentIssue(frame, row, 1).startsWith("Step back"),
                    "A weak edge-to-edge detection should not move closer");
            row[1] = 60;
            row[3] = 320;
            check(FaceQuality.enrollmentIssue(frame, row, 1).contains("even light"),
                    "Low confidence alone does not imply distance");
            row[2] = 92;
            check(FaceQuality.enrollmentIssue(frame, row, 1).startsWith("Move closer"),
                    "Small in-frame face");
            row[0] = -5;
            check(FaceQuality.enrollmentIssue(frame, row, 1).startsWith("Center"),
                    "Fix cropping before distance");
        } finally { frame.release(); }
    }

    private static void checkEnrollment() {
        float[] row = {8, 8, 112, 112, 42, 46, 86, 46, 64, 64, 48, 85, 80, 85, .99f};
        Mat frame = Mat.zeros(128, 128, CvType.CV_8UC3);
        try {
            check(FaceQuality.enrollmentIssue(frame, null, 0) != null, "Empty frame");
            check(FaceQuality.enrollmentIssue(frame, row, 2) != null, "Two faces");
            check(FaceQuality.enrollmentIssue(frame, row, 1).contains("dark"), "Low light");
            frame.setTo(Scalar.all(255));
            check(FaceQuality.enrollmentIssue(frame, row, 1).contains("glare"), "Glare");
            frame.setTo(Scalar.all(120));
            check(FaceQuality.enrollmentIssue(frame, row, 1).contains("blur"), "No detail");
            Core.randu(frame, 80, 180);
            check(FaceQuality.enrollmentIssue(frame, row, 1) == null, "Textured crop");
            for (int index : new int[]{0, 2, 4, 7, 8, 14}) {
                float[] bad = row.clone();
                bad[index] = switch (index) {
                    case 0 -> -10;
                    case 2 -> 72;
                    case 4 -> Float.NaN;
                    case 7 -> 62;
                    case 8 -> 89;
                    default -> .80f;
                };
                check(FaceQuality.enrollmentIssue(frame, bad, 1) != null, "Quality field " + index);
            }
        } finally { frame.release(); }

        FaceQuality.SampleSet batch = new FaceQuality.SampleSet();
        float[] a = new float[128], b = new float[128];
        a[0] = 1;
        b[1] = 1;
        check(batch.add(a) && !batch.add(b) && batch.size() == 0, "Inconsistent batch cleared");
        check(!batch.add(new float[128]), "Zero vector");
        b[0] = Float.NaN;
        check(!batch.add(b), "Non-finite vector");
        check(!batch.add(new float[64]), "Unexpected vector size");
        try {
            batch.average();
            throw new AssertionError("Incomplete enrollment accepted");
        } catch (IllegalStateException expected) { /* Expected until the sixth sample. */ }
        for (int i = 0; i < FaceQuality.REQUIRED; i++) {
            check(batch.add(i % 2 == 0 ? a : rotatedVector()), "Consistent batch");
        }
        float[] average = batch.average();
        check(Math.abs(FaceQuality.dot(average, average) - 1) < 1e-5, "Average is normalized");
        check(Math.abs(average[0] / average[1] - 3) < 1e-5, "Mean direction");
        batch.reset();
        check(batch.size() == 0 && !batch.ready() && a[0] == 1, "Independent samples");
        System.out.println("Enrollment checks passed on synthetic crops and vectors, including a mixed batch.");
    }

    private static float[] rotatedVector() {
        float[] vector = new float[128];
        vector[0] = .8f;
        vector[1] = .6f;
        return vector;
    }

    private static void checkImage(FaceDetectorYN detector, FaceRecognizerSF recognizer,
                                   Path fixture) throws Exception {
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(Files.readAllBytes(fixture));
        check(HexFormat.of().formatHex(digest).equals(
                "1d570e49654e84c7a943918537bd9e5e1ef82920152e147c834006e235be97c9"),
                "Expected the unmodified OpenCV samples/data/messi5.jpg test fixture");
        Mat input = Imgcodecs.imread(fixture.toString()), faces = new Mat(), variant = new Mat();
        FaceQuality.SampleSet batch = new FaceQuality.SampleSet();
        try {
            check(!input.empty(), "Could not decode the fixture");
            detector.setInputSize(input.size());
            float[] baseline = null;
            double lowest = 1;
            for (int brightness : new int[]{0, -2, 2, -4, 4, 6}) {
                input.convertTo(variant, -1, 1, brightness);
                detector.detect(variant, faces);
                check(faces.rows() == 1 && faces.cols() == 15, "Expected one 15-value YuNet row");
                Mat face = faces.row(0);
                try {
                    float[] vector = FaceQuality.embedding(recognizer, variant, face);
                    double norm = Math.sqrt(FaceQuality.dot(vector, vector));
                    check(vector.length == 128 && Math.abs(norm - 1) < 1e-5, "Invalid SFace output");
                    if (baseline == null) {
                        baseline = vector;
                        float[] row = new float[15];
                        face.get(0, 0, row);
                        System.out.printf(Locale.ROOT,
                                "YuNet found one %.0f x %.0f px face and five landmarks. Detection score %.3f.%n",
                                row[2], row[3], row[14]);
                        System.out.printf(Locale.ROOT,
                                "SFace returned %d numbers. The normalized vector has length %.5f.%n",
                                vector.length, norm);
                        String issue = FaceQuality.enrollmentIssue(variant, row, 1);
                        if (issue != null) System.out.println("Enrollment would decline this test picture. " + issue + ".");
                    }
                    lowest = Math.min(lowest, FaceQuality.dot(baseline, vector));
                    check(batch.add(vector), "Brightness variation gave inconsistent embeddings");
                } finally { face.release(); }
            }
            check(batch.ready(), "Missing test variations");
            System.out.printf(Locale.ROOT,
                    "Cosine compared with original, lowest %.4f, six-sample mean %.4f.%n",
                    lowest, FaceQuality.dot(baseline, batch.average()));
        } finally {
            batch.reset();
            variant.release();
            faces.release();
            input.release();
        }
    }

    public static void main(String[] args) throws Exception {
        OpenCV.loadLocally();
        System.out.println("Loaded OpenCV " + Core.VERSION + ". Camera and attendance API are off.");
        checkFramingHints();
        checkEnrollment();
        var detector = FaceDetectorYN.create(".cache/yunet.onnx", "", new Size(320, 320), .9f, .3f, 5000);
        var recognizer = FaceRecognizerSF.create(".cache/sface.onnx", "");
        Mat blank = Mat.zeros(320, 320, CvType.CV_8UC3), faces = new Mat();
        try {
            detector.detect(blank, faces);
            check(faces.rows() == 0, "Unexpected detection on a blank frame");
            System.out.println("YuNet found zero faces in a blank frame.");
        } finally {
            blank.release();
            faces.release();
        }
        Path fixture = Path.of(".cache/sample.jpg");
        if (!Files.exists(fixture)) {
            System.out.println("PARTIAL CHECK. No public sample found. See VISION.md to test SFace extraction.");
            return;
        }
        checkImage(detector, recognizer, fixture);
        System.out.println("Model checks passed. A still picture can produce a vector. This is no proof of live presence.");
    }
}
