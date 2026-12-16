import org.opencv.core.Core;
import org.opencv.core.CvType;
import org.opencv.core.Mat;
import org.opencv.core.Rect;
import org.opencv.core.Size;
import org.opencv.dnn.Dnn;
import org.opencv.dnn.Net;
import org.opencv.imgproc.Imgproc;

/**
 * Two MiniFASNet views of one raw BGR frame. Use on the capture thread only.
 * See PASSIVE.md for model provenance, input convention and evaluation limits.
 */
final class PassiveLiveness {
    private final Net near = load(".cache/2.7_80x80_MiniFASNetV2.onnx");
    private final Net wide = load(".cache/4_0_0_80x80_MiniFASNetV1SE.onnx");

    private final Mat previous = new Mat();

    // Detect a stalled feed. Fresh pixels by themselves are never evidence of liveness.
    boolean isFresh(Mat frame) {
        if (frame == null || frame.empty() || frame.type() != CvType.CV_8UC3) return false;
        if (!previous.empty() && frame.size().equals(previous.size())
                && Core.norm(frame, previous, Core.NORM_INF) == 0) return false;
        frame.copyTo(previous);
        return true;
    }

    void clear() {
        previous.release();
    }

    private static Net load(String path) {
        Net model = Dnn.readNetFromONNX(path);
        if (model.empty()) throw new IllegalStateException("Cannot load " + path);
        return model;
    }

    // Shift the context rectangle at image edges instead of stretching a clipped crop.
    // MiniVision's reference crops include the last pixel on each axis.
    static Rect context(int width, int height, float[] box, double scale) {
        double x = box[0], y = box[1], w = box[2], h = box[3];
        if (!(x >= 0 && y >= 0 && w >= 2 && h >= 2 && x + w <= width && y + h <= height))
            throw new IllegalArgumentException("A complete face must be in view");
        double s = Math.min(scale, Math.min((width - 1) / w, (height - 1) / h));
        double left = Math.max(0, Math.min(x + (1 - s) * w / 2, width - 1 - s * w));
        double top = Math.max(0, Math.min(y + (1 - s) * h / 2, height - 1 - s * h));
        int right = Math.min(width, 1 + (int) (left + s * w));
        int bottom = Math.min(height, 1 + (int) (top + s * h));
        return new Rect((int) left, (int) top, right - (int) left, bottom - (int) top);
    }

    static double liveClass(float[] scores) {
        if (scores.length != 3) throw new IllegalStateException("Unexpected liveness class count");
        double total = 0;
        for (float p : scores) {
            if (!Float.isFinite(p) || p < 0 || p > 1)
                throw new IllegalStateException("Invalid liveness probability");
            total += p;
        }
        if (Math.abs(total - 1) > 0.001)
            throw new IllegalStateException("Unexpected liveness model output");
        // Both DeepFace exports already include softmax. Index 1 always means live.
        return scores[1];
    }

    private static double predict(Net model, Mat frame, float[] box, double scale) {
        Mat crop = frame.submat(context(frame.cols(), frame.rows(), box, scale));
        Mat small = new Mat(), pixels = new Mat(), input = null, output = null;
        try {
            Imgproc.resize(crop, small, new Size(80, 80), 0, 0, Imgproc.INTER_LINEAR);
            // Keep BGR channel order and raw [0,255] intensity. Graph expects NHWC.
            small.convertTo(pixels, CvType.CV_32F);
            input = pixels.reshape(1, new int[]{1, 80, 80, 3});
            model.setInput(input);
            output = model.forward();
            if (output.type() != CvType.CV_32FC1 || output.rows() != 1 || output.cols() != 3)
                throw new IllegalStateException("Unexpected liveness output shape");
            float[] scores = new float[3];
            if (output.get(0, 0, scores) != 3 * Float.BYTES)
                throw new IllegalStateException("Incomplete liveness output");
            return liveClass(scores);
        } finally {
            if (output != null) output.release();
            if (input != null) input.release();
            pixels.release();
            small.release();
            crop.release();
        }
    }

    double score(Mat frame, Mat face) {
        if (frame == null || frame.empty() || frame.type() != CvType.CV_8UC3
                || face == null || face.type() != CvType.CV_32FC1 || face.rows() != 1 || face.cols() != 15)
            throw new IllegalArgumentException("Expected one YuNet detection and an unmodified BGR frame");
        float[] box = new float[4];
        if (face.get(0, 0, box) != 4 * Float.BYTES)
            throw new IllegalArgumentException("Incomplete face box");
        return (predict(near, frame, box, 2.7) + predict(wide, frame, box, 4.0)) / 2;
    }
}
