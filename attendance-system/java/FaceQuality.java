import java.util.Arrays;
import org.opencv.core.Core;
import org.opencv.core.CvType;
import org.opencv.core.Mat;
import org.opencv.core.MatOfDouble;
import org.opencv.core.Size;
import org.opencv.imgproc.Imgproc;
import org.opencv.objdetect.FaceRecognizerSF;

/** Enrollment heuristics for the pilot. None of these checks establishes liveness. */
public final class FaceQuality {
    public static final int REQUIRED = 6;
    private static final int DIMENSIONS = 128;
    private static final double MIN_PAIR_COSINE = 0.60;

    private FaceQuality() {}

    /** Null means usable for a reference photo. Do not require front-facing pose during a turn. */
    public static String enrollmentIssue(Mat frame, float[] row, int faceCount) {
        if (faceCount != 1) return "Only one face should be visible";
        if (frame == null || frame.empty() || row == null || row.length < 15)
            return "No usable detection";
        for (int i = 0; i < 15; i++) {
            if (!Float.isFinite(row[i])) return "Invalid face coordinates";
        }
        // YuNet row: box (x,y,width,height), eyes, nose, mouth corners, detector score.
        // A clipped face can also have a low detection score. Fix framing first.
        // The 85% rule only selects a hint, never whether a face passes.
        boolean fillsFrame = row[2] >= frame.cols() * .85 || row[3] >= frame.rows() * .85;
        boolean clipped = row[0] < 0 || row[1] < 0 || row[0] + row[2] > frame.cols()
                || row[1] + row[3] > frame.rows();
        boolean weakDetection = row[14] < 0.95f;
        if (fillsFrame && (clipped || weakDetection))
            return "Step back slightly. Keep your whole face in view";
        if (clipped) return "Center your face inside the frame";
        if (row[2] < 100 || row[3] < 100) return "Move closer to the camera";
        if (weakDetection) return "Look straight at the camera in even light";
        for (int i = 4; i < 14; i += 2) {
            if (row[i] < row[0] || row[i] > row[0] + row[2]
                    || row[i+1] < row[1] || row[i+1] > row[1] + row[3])
                return "Keep both eyes and mouth visible";
        }
        double eyeGap = Math.abs(row[6] - row[4]);
        double offset = row[8] - (row[4] + row[6]) / 2.0;
        if (eyeGap < row[2] * 0.23 || Math.abs(offset) > 0.15 * eyeGap
                || Math.abs(row[5] - row[7]) > 0.18 * eyeGap)
            return "Face the camera straight on";

        Mat crop = frame.submat((int) row[1], (int) (row[1] + row[3]),
                                (int) row[0], (int) (row[0] + row[2]));
        Mat scaled = new Mat(), gray = new Mat(), edges = new Mat();
        MatOfDouble mean = new MatOfDouble(), deviation = new MatOfDouble();
        try {
            // Use a fixed scale so the sharpness score is comparable at different distances.
            Imgproc.resize(crop, scaled, new Size(112, 112), 0, 0, Imgproc.INTER_AREA);
            Imgproc.cvtColor(scaled, gray, Imgproc.COLOR_BGR2GRAY);
            double brightness = Core.mean(gray).val[0];
            if (brightness < 40) return "Face is too dark. Improve lighting";
            if (brightness > 220) return "Reduce glare on the face";
            Imgproc.Laplacian(gray, edges, CvType.CV_32F);
            Core.meanStdDev(edges, mean, deviation);
            double sigma = deviation.toArray()[0];
            if (sigma * sigma < 35) return "Image looks blurred. Hold still";
            return null;
        } finally {
            crop.release();
            scaled.release();
            gray.release();
            edges.release();
            mean.release();
            deviation.release();
        }
    }

    /** Align the face using YuNet's five landmarks, then obtain a unit-length SFace vector. */
    public static float[] embedding(FaceRecognizerSF recognizer, Mat image, Mat face) {
        Mat aligned = new Mat(), feature = new Mat();
        try {
            recognizer.alignCrop(image, face, aligned);
            recognizer.feature(aligned, feature);
            if (feature.type() != CvType.CV_32FC1 || feature.total() != DIMENSIONS)
                throw new IllegalStateException("Unexpected SFace vector format");
            float[] vector = new float[DIMENSIONS];
            feature.get(0, 0, vector);
            normalize(vector);
            return vector;
        } finally {
            aligned.release();
            feature.release();
        }
    }

    // Dot product equals cosine similarity when both vectors have length one.
    static double dot(float[] left, float[] right) {
        double sum = 0;
        for (int i = 0; i < DIMENSIONS; i++) sum += (double) left[i] * right[i];
        return sum;
    }

    private static void normalize(float[] vector) {
        double norm = Math.sqrt(dot(vector, vector));
        if (!Double.isFinite(norm) || norm < 1e-6)
            throw new IllegalArgumentException("Invalid face vector");
        for (int i = 0; i < vector.length; i++) vector[i] /= (float) norm;
    }

    /** Short-lived enrollment batch. Compare every pair to prevent gradual drift. */
    public static final class SampleSet {
        private final float[][] vectors = new float[REQUIRED][];
        private int size;

        public int size() { return size; }
        public boolean ready() { return size == REQUIRED; }

        public boolean add(float[] vector) {
            if (ready()) throw new IllegalStateException("Enrollment batch is already complete");
            if (vector == null || vector.length != DIMENSIONS
                    || !(Math.abs(dot(vector, vector) - 1) < 0.001)) {
                reset();
                return false;
            }
            for (int i = 0; i < size; i++) {
                if (dot(vectors[i], vector) < MIN_PAIR_COSINE) {
                    reset();
                    return false;
                }
            }
            vectors[size++] = vector.clone();
            return true;
        }

        public float[] average() {
            if (!ready()) throw new IllegalStateException("Enrollment batch is incomplete");
            float[] result = new float[DIMENSIONS];
            for (float[] v : vectors) {
                for (int i = 0; i < DIMENSIONS; i++) result[i] += v[i] / REQUIRED;
            }
            normalize(result);
            return result;
        }

        public void reset() {
            for (int i = 0; i < size; i++) {
                Arrays.fill(vectors[i], 0f);
                vectors[i] = null;
            }
            size = 0;
        }
    }
}
