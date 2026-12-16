import java.util.Locale;
import nu.pattern.OpenCV;
import org.opencv.core.Core;
import org.opencv.core.Mat;
import org.opencv.core.Rect;
import org.opencv.core.Size;
import org.opencv.imgcodecs.Imgcodecs;
import org.opencv.objdetect.FaceDetectorYN;

/** Camera-free check of the complete YuNet -> two MiniFASNet graph path. */
public final class PassiveCheck {
    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    private static double sample(FaceDetectorYN detector, PassiveLiveness pad, String name) {
        Mat image = Imgcodecs.imread(".cache/image_" + name + ".jpg"), faces = new Mat();
        try {
            check(!image.empty(), "Missing public test image " + name);
            check(pad.isFresh(image), "New frame was rejected");
            check(!pad.isFresh(image), "Frozen frame was counted twice");
            pad.clear();
            detector.setInputSize(image.size());
            detector.detect(image, faces);
            check(faces.rows() == 1, "Expected one face on public example " + name);
            Mat face = faces.row(0);
            try {
                long start = System.nanoTime();
                double score = pad.score(image, face);
                String decision = score >= .90 ? "qualifies" : score <= .20 ? "reject" : "uncertain";
                System.out.printf(Locale.ROOT, "%s   live score %.6f   %-9s   two-model time %.1f ms%n",
                        name, score, decision, (System.nanoTime() - start) / 1e6);
                return score;
            } finally { face.release(); }
        } finally {
            faces.release();
            image.release();
        }
    }

    public static void main(String[] args) {
        OpenCV.loadLocally();
        System.out.println("OpenCV " + Core.VERSION + " / passive check / camera and attendance off");
        check(PassiveLiveness.context(640, 480, new float[]{10, 20, 100, 120}, 2.7)
                .equals(new Rect(0, 0, 271, 325)), "Top left crop");
        check(PassiveLiveness.context(640, 480, new float[]{540, 380, 100, 100}, 4)
                .equals(new Rect(239, 79, 401, 401)), "Bottom right crop");
        check(PassiveLiveness.liveClass(new float[]{.8f, .1f, .1f}) < .2, "Class direction");
        for (float[] bad : new float[][]{{1}, {0, Float.NaN, 0}, {0, 1, 1}, {-1, 1, 1}}) {
            try {
                PassiveLiveness.liveClass(bad);
                throw new AssertionError("Invalid probabilities accepted");
            } catch (IllegalStateException expected) { /* Reject invalid model output. */ }
        }
        var detector = FaceDetectorYN.create(".cache/yunet.onnx", "", new Size(320, 320), .9f, .3f, 5000);
        var pad = new PassiveLiveness();
        double live = sample(detector, pad, "T1");
        double print = sample(detector, pad, "F1");
        double screen = sample(detector, pad, "F2");
        // A print can land in the uncertain band. It must never count toward check-in.
        check(live >= .90, "Live example did not qualify");
        check(print < .90 && screen < .90, "An attack example qualified as live");
        System.out.println("Three public model examples passed. This does not validate the gate camera.");
    }
}
