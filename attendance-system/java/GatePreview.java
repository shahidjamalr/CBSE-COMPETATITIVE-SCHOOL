import java.awt.*;
import java.awt.image.BufferedImage;
import java.awt.image.DataBufferByte;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicReference;
import java.util.concurrent.atomic.AtomicBoolean;
import javax.swing.*;
import nu.pattern.OpenCV;
import org.opencv.core.Mat;
import org.opencv.core.CvType;
import org.opencv.core.Scalar;
import org.opencv.core.Size;
import org.opencv.core.Point;
import org.opencv.imgproc.Imgproc;
import org.opencv.objdetect.FaceDetectorYN;
import org.opencv.objdetect.FaceRecognizerSF;
import org.opencv.videoio.VideoCapture;

/** Local recognition preview. A possible face match is never treated as attendance. */
public class GatePreview {
    private static final int WIDTH = 800;
    // OpenCV Zoo's demo starting point, not calibrated for a school population.
    private JFrame window;
    private JLabel video;
    private JLabel stats;
    private JLabel challengeLabel;
    private JTextField rollField;
    private JTextField nameField;
    private record Enrollment(String roll, String name) {}
    private final AtomicReference<Enrollment> enrollRequest = new AtomicReference<>();
    private final AtomicBoolean challengeRequest = new AtomicBoolean();
    private final MovementChallenge challenge = new MovementChallenge();
    private final AttendanceApi api;
    private int enrolledCount;
    private String apiStatus = "API: connecting";
    private String attendanceStatus = "";

    private GatePreview(String apiUrl) { api = new AttendanceApi(apiUrl); }

    private void showWindow() {
        window = new JFrame("CBSE Competitive School • Recognition preview");
        video = new JLabel("Starting camera…", SwingConstants.CENTER);
        stats = new JLabel("Waiting for the first frame");
        challengeLabel = new JLabel("Movement check not started", SwingConstants.CENTER);
        rollField = new JTextField(8);
        nameField = new JTextField(17);
        JButton enroll = new JButton("Enroll one face");
        JButton check = new JButton("Start movement check");
        check.addActionListener(event -> challengeRequest.set(true));
        enroll.addActionListener(event -> {
            String roll = rollField.getText().trim();
            String name = nameField.getText().trim();
            if (roll.isEmpty() || name.isEmpty()) {
                stats.setText("Enter both roll number and name first."); return;
            }
            enrollRequest.set(new Enrollment(roll, name));
            stats.setText("Enrollment requested for roll " + roll + "; face the camera alone.");
        });
        window.setDefaultCloseOperation(JFrame.DISPOSE_ON_CLOSE);
        window.getContentPane().setBackground(new Color(16, 32, 52));
        JLabel title = new JLabel("School gate   /   Camera match + attendance demo");
        for (JLabel label : new JLabel[]{title, stats, video, challengeLabel}) {
            label.setForeground(Color.WHITE);
            label.setBorder(BorderFactory.createEmptyBorder(12, 16, 12, 16));
        }
        title.setFont(title.getFont().deriveFont(Font.BOLD, 18f));
        stats.setFont(new Font(Font.MONOSPACED, Font.PLAIN, 14));
        challengeLabel.setFont(challengeLabel.getFont().deriveFont(Font.BOLD, 18f));
        video.setPreferredSize(new Dimension(WIDTH + 32, 474));
        JPanel footer = new JPanel(new BorderLayout());
        JPanel controls = new JPanel();
        footer.setBackground(new Color(16, 32, 52));
        controls.setBackground(new Color(235, 239, 244));
        controls.add(new JLabel("Roll number:"));
        controls.add(rollField);
        controls.add(new JLabel("Name:"));
        controls.add(nameField);
        controls.add(enroll);
        controls.add(check);
        footer.add(controls, BorderLayout.NORTH);
        footer.add(challengeLabel, BorderLayout.CENTER);
        footer.add(stats, BorderLayout.SOUTH);
        window.add(title, BorderLayout.NORTH);
        window.add(video, BorderLayout.CENTER);
        window.add(footer, BorderLayout.SOUTH);
        window.pack();
        window.setLocationRelativeTo(null);
        window.setVisible(true);
    }

    private static void drawFace(Mat image, float[] row, AttendanceApi.Match student, boolean enrolled) {
        // Each row contains x, y, width, height, five (x,y) landmarks and a score.
        Point start = new Point(row[0], row[1]);
        Point end = new Point(row[0] + row[2], row[1] + row[3]);
        boolean known = student != null;
        // OpenCV's Scalar is BGR: green for a possible match, red for unknown.
        Imgproc.rectangle(image, start, end, known ? new Scalar(70, 220, 50) : new Scalar(40, 50, 235), 3);
        for (int j = 4; j < 14; j += 2) {
            Imgproc.circle(image, new Point(row[j], row[j+1]), 3, new Scalar(0, 205, 255), -1);
        }
        double x = Math.max(8, Math.min(row[0], image.cols() - 370));
        double top = row[1] >= 112 ? row[1] - 104 : row[1] + 8;
        int width = Math.max(210, Math.min(370, image.cols() - (int) x - 8));
        Imgproc.rectangle(image, new Point(x - 5, top - 3), new Point(x + width, top + (known ? 89 : 42)),
                new Scalar(18, 28, 20), -1);
        if (known) {
            putLabel(image, enrolled ? "ENROLLED" : "POSSIBLE MATCH", x + 6, top + 19,
                    0.52, new Scalar(185, 230, 185), 1);
            putLabel(image, "ROLL " + student.roll(), x + 6, top + 51,
                    0.95, new Scalar(75, 255, 70), 2);
            putLabel(image, student.name(), x + 6, top + 78,
                    0.72, new Scalar(165, 255, 165), 2);
        } else {
            putLabel(image, "UNKNOWN FACE", x + 6, top + 30,
                    0.82, new Scalar(60, 70, 255), 2);
        }
    }

    private static void putLabel(Mat image, String text, double x, double y, double scale,
                                 Scalar color, int thickness) {
        int maxWidth = Math.max(40, image.cols() - (int) x - 10);
        String original = text;
        if (Imgproc.getTextSize(text, Imgproc.FONT_HERSHEY_SIMPLEX,
                scale, thickness, new int[1]).width > maxWidth) {
            while (!text.isEmpty() && Imgproc.getTextSize(text + "...", Imgproc.FONT_HERSHEY_SIMPLEX,
                    scale, thickness, new int[1]).width > maxWidth) {
                text = text.substring(0, text.length() - 1);
            }
        }
        if (text.length() < original.length()) text += "...";
        Imgproc.putText(image, text, new Point(x, y), Imgproc.FONT_HERSHEY_SIMPLEX,
                scale, new Scalar(0, 0, 0), thickness + 3);
        Imgproc.putText(image, text, new Point(x, y), Imgproc.FONT_HERSHEY_SIMPLEX,
                scale, color, thickness);
    }

    private static float[] embedding(FaceRecognizerSF recognizer, Mat image, Mat face) {
        Mat aligned = new Mat(), feature = new Mat();
        try {
            recognizer.alignCrop(image, face, aligned);
            recognizer.feature(aligned, feature);
            float[] vector = new float[(int) feature.total()];
            if (feature.type() != CvType.CV_32FC1 || vector.length != 128)
                throw new IllegalStateException("Unexpected SFace vector format");
            feature.get(0, 0, vector);
            double norm = 0;
            for (float value : vector) norm += (double) value * value;
            if (!Double.isFinite(norm) || norm < 1e-12) throw new IllegalStateException("Invalid face vector");
            norm = Math.sqrt(norm);
            for (int i = 0; i < vector.length; i++) vector[i] /= (float) norm;
            return vector;
        } finally {
            aligned.release();
            feature.release();
        }
    }

    // Positive when the nose moves toward the right side of the camera image.
    private static double noseOffset(float[] row) {
        double eyes = Math.abs(row[6] - row[4]);
        if (eyes < 12) return Double.NaN;
        return (row[8] - (row[4] + row[6]) / 2.0) / eyes;
    }

    private void capture(int index) throws Exception {
        VideoCapture camera = new VideoCapture();
        Mat frame = new Mat(), preview = new Mat(), annotated = new Mat(), faces = new Mat();
        try {
            if (!camera.open(index)) {
                throw new IllegalStateException("Cannot open camera " + index +
                        ". Allow camera access for Terminal in System Settings > Privacy & Security > Camera, " +
                        "close other camera apps, or try another index.");
            }
            FaceDetectorYN detector = FaceDetectorYN.create(".cache/yunet.onnx", "",
                    new Size(320, 320), 0.9f, 0.3f, 5000);
            FaceRecognizerSF recognizer = FaceRecognizerSF.create(".cache/sface.onnx", "");
            SwingUtilities.invokeAndWait(this::showWindow);
            long since = System.nanoTime();
            long lastMatchRequest = 0;
            int frames = 0;
            double fps = 0;
            AttendanceApi.Match cachedMatch = null;
            MovementChallenge.State previousChallengeState = challenge.state();
            while (window.isDisplayable()) {
                if (!camera.read(frame) || frame.empty()) {
                    throw new IllegalStateException("Camera stopped providing frames. Reconnect and restart.");
                }
                double scale = Math.min(1.0, Math.min((double) WIDTH / frame.cols(), 600.0 / frame.rows()));
                Imgproc.resize(frame, preview, new Size(), scale, scale, Imgproc.INTER_AREA);
                detector.setInputSize(preview.size());
                long start = System.nanoTime();
                detector.detect(preview, faces);
                preview.copyTo(annotated);
                double milliseconds = (System.nanoTime() - start) / 1_000_000.0;
                Enrollment request = enrollRequest.get();
                String observedRoll = null;
                double observedYaw = Double.NaN;
                String enrollmentResult = "";
                for (int i = 0; i < faces.rows(); i++) {
                    float[] row = new float[15];
                    faces.get(i, 0, row);
                    Mat face = faces.row(i);
                    try {
                        float[] vector = embedding(recognizer, preview, face);
                        AttendanceApi.Match match = null;
                        boolean justEnrolled = false;
                        if (request != null && faces.rows() == 1 && row[14] >= 0.95f
                                && row[2] >= 100 && row[3] >= 100
                                && enrollRequest.compareAndSet(request, null)) {
                            try {
                                api.enroll(request.roll(), request.name(), vector);
                                match = new AttendanceApi.Match(request.roll(), request.name());
                                justEnrolled = true;
                                enrolledCount++;
                                enrollmentResult = "Enrolled roll " + request.roll() + " in Flask/SQLite";
                            } catch (Exception e) {
                                enrollmentResult = "Enrollment failed: " + e.getMessage();
                                System.err.println("Could not save enrollment: " + e.getMessage());
                            }
                        } else if (faces.rows() == 1) {
                            long requestNow = System.nanoTime();
                            if (requestNow - lastMatchRequest >= 500_000_000L) {
                                lastMatchRequest = requestNow;
                                try {
                                    cachedMatch = api.match(vector);
                                    apiStatus = "API connected";
                                } catch (Exception e) {
                                    cachedMatch = null;
                                    apiStatus = "API error: " + e.getMessage();
                                }
                            }
                            if (cachedMatch != null) match = cachedMatch;
                        }
                        if (faces.rows() == 1 && match != null) {
                            observedRoll = match.roll();
                            observedYaw = noseOffset(row);
                        }
                        drawFace(annotated, row, match, justEnrolled);
                    } finally { face.release(); }
                }
                long challengeNow = System.nanoTime();
                if (challengeRequest.get() && faces.rows() == 1 && observedRoll != null
                        && challenge.start(observedRoll, observedYaw, challengeNow)) {
                    challengeRequest.set(false);
                }
                challenge.update(observedRoll, observedYaw, faces.rows() == 1, challengeNow);
                MovementChallenge.State currentChallengeState = challenge.state();
                if (currentChallengeState == MovementChallenge.State.PASSED
                        && previousChallengeState != MovementChallenge.State.PASSED) {
                    try {
                        attendanceStatus = "Attendance: " + api.recordAttendance(challenge.roll());
                    } catch (Exception e) {
                        attendanceStatus = "Attendance API error: " + e.getMessage();
                    }
                }
                if (currentChallengeState == MovementChallenge.State.TURN
                        && previousChallengeState != MovementChallenge.State.TURN) attendanceStatus = "";
                previousChallengeState = currentChallengeState;

                frames++;
                long now = System.nanoTime();
                if (now - since >= 1_000_000_000L) {
                    fps = frames * 1_000_000_000.0 / (now - since);
                    frames = 0;
                    since = now;
                }
                String status = String.format(Locale.ROOT,
                        "Faces %d  |  Enrolled %d  |  Preview %s FPS  |  CV %.1f ms  |  %s%s%s",
                        faces.rows(), enrolledCount,
                        fps == 0 ? "…" : String.format(Locale.ROOT, "%.1f", fps), milliseconds,
                        apiStatus, enrollmentResult.isEmpty() ? "" : "  |  " + enrollmentResult,
                        attendanceStatus.isEmpty() ? "" : "  |  " + attendanceStatus);
                String challengeStatus = challengeRequest.get()
                        ? "Face camera alone for the movement check" : challenge.message();
                MovementChallenge.State challengeState = challenge.state();
                BufferedImage image = new BufferedImage(annotated.cols(), annotated.rows(), BufferedImage.TYPE_3BYTE_BGR);
                annotated.get(0, 0, ((DataBufferByte) image.getRaster().getDataBuffer()).getData());
                // Wait for the UI so slow rendering cannot queue up old camera frames.
                SwingUtilities.invokeAndWait(() -> {
                    if (!window.isDisplayable()) return;
                    if (video.getIcon() == null || video.getIcon().getIconHeight() != image.getHeight()
                            || video.getIcon().getIconWidth() != image.getWidth()) {
                        video.setPreferredSize(new Dimension(image.getWidth()+32, image.getHeight()+24));
                        window.pack();
                    }
                    video.setText(null);
                    video.setIcon(new ImageIcon(image));
                    stats.setText(status);
                    challengeLabel.setText(challengeStatus);
                    challengeLabel.setForeground(challengeState == MovementChallenge.State.PASSED
                            ? new Color(140, 255, 140) : challengeState == MovementChallenge.State.FAILED
                            ? new Color(255, 125, 125) : new Color(255, 218, 116));
                });
            }
        } finally {
            camera.release();
            frame.release();
            preview.release();
            annotated.release();
            faces.release();
            if (window != null) SwingUtilities.invokeLater(window::dispose);
        }
    }

    public static void main(String[] args) throws Exception {
        int cameraIndex = args.length == 0 ? 0 : Integer.parseInt(args[0]);
        String port = System.getenv().getOrDefault("ATTENDANCE_PORT", "5055");
        if (args.length < 2 && (!port.matches("[0-9]{1,5}") || Integer.parseInt(port) < 1
                || Integer.parseInt(port) > 65535)) {
            System.err.println("Set ATTENDANCE_PORT to a number from 1 to 65535 in both Terminal windows.");
            System.exit(1);
        }
        String apiUrl = args.length > 1 ? args[1].replaceAll("/$", "") : "http://127.0.0.1:" + port;
        GatePreview preview = new GatePreview(apiUrl);
        try {
            preview.enrolledCount = preview.api.health();
            preview.apiStatus = "Flask/SQLite connected";
        } catch (Exception e) {
            String reason = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
            System.err.println("Camera did not start. Could not verify " + apiUrl + "/health (" + reason + ").");
            System.err.println("Start the attendance server in Terminal 1 and check its URL. Then run sh run.sh again in Terminal 2.");
            System.exit(1);
        }
        OpenCV.loadLocally();
        preview.capture(cameraIndex);
    }
}
