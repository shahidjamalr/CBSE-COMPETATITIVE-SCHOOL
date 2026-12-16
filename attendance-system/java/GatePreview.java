import java.awt.*;
import java.awt.image.BufferedImage;
import java.awt.image.DataBufferByte;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicReference;
import javax.swing.*;
import nu.pattern.OpenCV;
import org.opencv.core.Mat;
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
    private static final long SAMPLE_INTERVAL = 150_000_000L;
    private JFrame window;
    private JLabel video;
    private GateDisplay gateDisplay;
    private final boolean portrait;
    private JLabel stats;
    private JLabel challengeLabel;
    private JButton enrollButton;
    private EnrollmentBatch.Frame displayed; // accessed only by Swing's event thread
    private final AtomicReference<EnrollmentBatch.Request> enrollRequest = new AtomicReference<>();
    private final EnrollmentBatch batch = new EnrollmentBatch();
    private final GateFlow flow = new GateFlow();
    private final AttendanceApi api;
    private final boolean enrolling, passive;
    private int enrolledCount;
    private String prompt = "";
    private String apiStatus = "API connected";

    private GatePreview(String apiUrl, boolean enrolling, boolean portrait, boolean passive) throws Exception {
        this.portrait = portrait;
        this.enrolling = enrolling;
        this.passive = passive && !enrolling;
        api = new AttendanceApi(apiUrl, enrolling, passive);
    }

    private JPanel enrollmentControls() {
        JTextField rollField = new JTextField(8);
        JTextField nameField = new JTextField(17);
        enrollButton = new JButton("Enroll one face");
        enrollButton.setEnabled(false);
        enrollButton.addActionListener(event -> {
            enrollButton.setEnabled(false);
            enrollRequest.compareAndSet(null, new EnrollmentBatch.Request(
                    rollField.getText().strip(), nameField.getText().strip(), displayed));
        });
        JPanel controls = new JPanel();
        controls.setBackground(new Color(235, 239, 244));
        controls.add(new JLabel("Roll number"));
        controls.add(rollField);
        controls.add(new JLabel("Name"));
        controls.add(nameField);
        controls.add(enrollButton);
        return controls;
    }

    private void showWindow() {
        window = new JFrame("CBSE Competitive School • Recognition preview");
        window.setDefaultCloseOperation(JFrame.DISPOSE_ON_CLOSE);
        if (portrait) {
            gateDisplay = new GateDisplay(passive);
            Rectangle screen = GraphicsEnvironment.getLocalGraphicsEnvironment().getMaximumWindowBounds();
            double factor = Math.min((screen.width - 30) / 720.0, (screen.height - 60) / 1280.0);
            gateDisplay.setPreferredSize(new Dimension((int)(720 * factor), (int)(1280 * factor)));
            window.setContentPane(gateDisplay);
            window.pack();
            window.setLocationRelativeTo(null);
            window.setVisible(true);
            return;
        }
        video = new JLabel("Starting camera…", SwingConstants.CENTER);
        stats = new JLabel("Waiting for the first frame");
        challengeLabel = new JLabel("Starting…", SwingConstants.CENTER);
        challengeLabel.putClientProperty("html.disable", Boolean.TRUE);
        window.getContentPane().setBackground(new Color(16, 32, 52));
        String mode = api.passiveServer() ? "Passive liveness pilot" : "Head-turn pilot";
        JLabel title = new JLabel((enrolling ? "Staff enrollment   /   Attendance disabled   /   "
                : "School gate   /   ") + mode);
        for (JLabel label : new JLabel[]{title, stats, video, challengeLabel}) {
            label.setForeground(Color.WHITE);
            label.setBorder(BorderFactory.createEmptyBorder(12, 16, 12, 16));
        }
        title.setFont(title.getFont().deriveFont(Font.BOLD, 18f));
        stats.setFont(new Font(Font.MONOSPACED, Font.PLAIN, 14));
        challengeLabel.setFont(challengeLabel.getFont().deriveFont(Font.BOLD, 18f));
        video.setPreferredSize(new Dimension(WIDTH + 32, 474));
        JPanel footer = new JPanel(new BorderLayout());
        footer.setBackground(new Color(16, 32, 52));
        if (enrolling) footer.add(enrollmentControls(), BorderLayout.NORTH);
        footer.add(challengeLabel, BorderLayout.CENTER);
        footer.add(stats, BorderLayout.SOUTH);
        window.add(title, BorderLayout.NORTH);
        window.add(video, BorderLayout.CENTER);
        window.add(footer, BorderLayout.SOUTH);
        window.pack();
        window.setLocationRelativeTo(null);
        window.setVisible(true);
    }

    private static void drawFace(Mat image, float[] row, AttendanceApi.Match student,
                                 boolean hideIdentity, boolean portrait, boolean stopped) {
        // Each row contains x, y, width, height, five (x,y) landmarks and a score.
        Point start = new Point(row[0], row[1]);
        Point end = new Point(row[0] + row[2], row[1] + row[3]);
        boolean known = student != null;
        // OpenCV's Scalar is BGR: green for a possible match, red for unknown.
        Imgproc.rectangle(image, start, end, known ? new Scalar(70, 220, 50)
                : hideIdentity ? new Scalar(255, 190, 100) : new Scalar(40, 50, 235), 3);
        for (int j = 4; j < 14; j += 2) {
            Imgproc.circle(image, new Point(row[j], row[j+1]), 3, new Scalar(0, 205, 255), -1);
        }
        if (hideIdentity || portrait) return;
        double x = Math.max(8, Math.min(row[0], image.cols() - 370));
        double top = row[1] >= 112 ? row[1] - 104 : row[1] + 8;
        int width = Math.max(210, Math.min(370, image.cols() - (int) x - 8));
        Imgproc.rectangle(image, new Point(x - 5, top - 3), new Point(x + width, top + (known ? 89 : 42)),
                new Scalar(18, 28, 20), -1);
        if (known) {
            putLabel(image, student.phase() == AttendanceApi.Phase.PASSED ? "CHECKED IN" : "POSSIBLE MATCH", x + 6, top + 19,
                    0.52, new Scalar(185, 230, 185), 1);
            putLabel(image, "ROLL " + student.roll(), x + 6, top + 51,
                    0.95, new Scalar(75, 255, 70), 2);
            putLabel(image, student.name(), x + 6, top + 78,
                    0.72, new Scalar(165, 255, 165), 2);
        } else {
            putLabel(image, stopped ? "STEP AWAY" : "UNKNOWN FACE", x + 6, top + 30,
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

    // Positive when the nose moves toward the right side of the camera image.
    private static double noseOffset(float[] row) {
        double eyes = Math.abs(row[6] - row[4]);
        if (eyes < 12) return Double.NaN;
        return (row[8] - (row[4] + row[6]) / 2.0) / eyes;
    }

    private static float[] extract(FaceRecognizerSF recognizer, Mat preview, Mat faces) {
        Mat face = faces.row(0);
        try { return FaceQuality.embedding(recognizer, preview, face); }
        finally { face.release(); }
    }

    private EnrollmentBatch.Frame enroll(FaceRecognizerSF recognizer, Mat preview, Mat faces, float[] row) {
        long captured = System.nanoTime();
        String issue = FaceQuality.enrollmentIssue(preview, row, faces.rows());
        EnrollmentBatch.Frame frame = issue == null
                ? new EnrollmentBatch.Frame(captured, extract(recognizer, preview, faces)) : null;
        EnrollmentBatch.Completed result = batch.observe(enrollRequest.getAndSet(null), frame);
        if (result != null && window.isDisplayable()) {
            try {
                api.enroll(result.roll(), result.name(), result.vector());
                enrolledCount++;
                apiStatus = "API connected";
                batch.result("Enrolled roll " + result.roll());
            } catch (Exception e) {
                apiStatus = "Enrollment failed";
                batch.result(errorText(e));
            } finally {
                java.util.Arrays.fill(result.vector(), 0f);
            }
        }
        prompt = issue == null ? batch.prompt() : issue;
        return batch.busy() || result != null ? null : frame;
    }

    private static String errorText(Exception e) {
        return e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
    }

    private AttendanceApi.Match sample(FaceRecognizerSF recognizer, Mat preview, Mat faces,
                                       double yaw, long captured, PassiveLiveness liveness) {
        Mat face = faces.row(0);
        float[] vector = null;
        try {
            // The detector, PAD model and SFace must all see the same unmarked image.
            if (passive && !liveness.isFresh(preview)) {
                flow.interrupt("Waiting for a new camera frame.");
                return null;
            }
            vector = FaceQuality.embedding(recognizer, preview, face);
            AttendanceApi.Match match = passive
                    ? flow.passiveSample(api, vector, yaw, liveness.score(preview, face), captured)
                    : flow.sample(api, vector, yaw, captured);
            apiStatus = "API connected";
            return match;
        } catch (Exception e) {
            if (passive) flow.stop("Scan interrupted. Step away and retry.");
            else flow.clear(errorText(e));
            apiStatus = "Check-in interrupted";
            return null;
        } finally {
            face.release();
            if (vector != null) java.util.Arrays.fill(vector, 0f);
        }
    }

    private void capture(int index, PassiveLiveness liveness) throws Exception {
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
            prompt = enrolling ? "Enter a roll and name, then face the camera alone." : flow.prompt();
            int frames = 0;
            double fps = 0;
            AttendanceApi.Match cachedMatch = null;
            while (window.isDisplayable()) {
                if (!camera.read(frame) || frame.empty()) {
                    throw new IllegalStateException("Camera stopped providing frames. Reconnect and restart.");
                }
                long captured = System.nanoTime();
                double scale = Math.min(1.0, Math.min((double) WIDTH / frame.cols(), (portrait ? 1100.0 : 600.0) / frame.rows()));
                Imgproc.resize(frame, preview, new Size(), scale, scale, Imgproc.INTER_AREA);
                detector.setInputSize(preview.size());
                long start = System.nanoTime();
                detector.detect(preview, faces);
                preview.copyTo(annotated);
                double milliseconds = (System.nanoTime() - start) / 1_000_000.0;
                float[] row = new float[15];
                boolean oneFace = faces.rows() == 1;
                if (oneFace) faces.get(0, 0, row);
                double yaw = oneFace ? noseOffset(row) : Double.NaN;
                EnrollmentBatch.Frame shown = enrolling ? enroll(recognizer, preview, faces, row) : null;
                if (!enrolling) {
                    boolean ready;
                    if (passive) {
                        String issue = FaceQuality.enrollmentIssue(preview, row, faces.rows());
                        ready = flow.passiveFrame(faces.rows(), issue, captured);
                        if (!oneFace || flow.finished() || flow.stopped()) liveness.clear();
                        // Briefly show only a confirmed identity, and hide it immediately on face loss.
                        if (!ready && (!flow.finished() || issue != null || captured - lastMatchRequest >= 1_200_000_000L))
                            cachedMatch = null;
                    } else {
                        if (!oneFace || !Double.isFinite(yaw) || row[2] < 80 || row[3] < 80) {
                            flow.clear(oneFace ? "Move closer and face the camera" : "Stand alone and face the camera");
                            cachedMatch = null;
                            lastMatchRequest = 0;
                        }
                        ready = oneFace && Double.isFinite(yaw) && row[2] >= 80 && row[3] >= 80 && !flow.finished();
                    }
                    if (ready && (lastMatchRequest == 0 || captured - lastMatchRequest >= SAMPLE_INTERVAL)) {
                        lastMatchRequest = captured;
                        cachedMatch = sample(recognizer, preview, faces, yaw, captured, liveness);
                    }
                }
                // The cache is solely for the overlay between API samples.
                for (int i = 0; i < faces.rows(); i++) {
                    faces.get(i, 0, row);
                    boolean hide = passive ? cachedMatch == null && !flow.unknown() && !flow.stopped()
                                           : enrolling || flow.finished();
                    drawFace(annotated, row, cachedMatch, hide, portrait, flow.stopped());
                }

                frames++;
                long now = System.nanoTime();
                if (now - since >= 1_000_000_000L) {
                    fps = frames * 1_000_000_000.0 / (now - since);
                    frames = 0;
                    since = now;
                }
                String status = String.format(Locale.ROOT,
                        "Faces %d  |  Enrolled %d  |  Preview %.1f FPS  |  Detection %.1f ms  |  %s",
                        faces.rows(), enrolledCount, fps, milliseconds, apiStatus);
                String challengeStatus = enrolling ? prompt : flow.prompt();
                boolean checkedIn = flow.finished();
                AttendanceApi.Match displayedMatch = cachedMatch;
                BufferedImage image = new BufferedImage(annotated.cols(), annotated.rows(), BufferedImage.TYPE_3BYTE_BGR);
                annotated.get(0, 0, ((DataBufferByte) image.getRaster().getDataBuffer()).getData());
                // Wait for the UI so slow rendering cannot queue up old camera frames.
                SwingUtilities.invokeAndWait(() -> {
                    if (!window.isDisplayable()) return;
                    if (portrait) {
                        gateDisplay.present(image, displayedMatch, challengeStatus, flow.status());
                        return;
                    }
                    if (video.getIcon() == null || video.getIcon().getIconHeight() != image.getHeight()
                            || video.getIcon().getIconWidth() != image.getWidth()) {
                        video.setPreferredSize(new Dimension(image.getWidth()+32, image.getHeight()+24));
                        window.pack();
                    }
                    video.setText(null);
                    video.setIcon(new ImageIcon(image));
                    stats.setText(status);
                    challengeLabel.setText(challengeStatus);
                    challengeLabel.setForeground(checkedIn ? new Color(140, 255, 140)
                            : flow.unknown() || flow.stopped() ? new Color(255, 107, 125) : new Color(255, 218, 116));
                    if (enrolling) {
                        displayed = shown;
                        enrollButton.setEnabled(shown != null && enrollRequest.get() == null);
                    }
                });
            }
        } finally {
            if (liveness != null) liveness.clear();
            camera.release();
            frame.release();
            preview.release();
            annotated.release();
            faces.release();
            if (window != null) SwingUtilities.invokeLater(window::dispose);
        }
    }

    public static void main(String[] args) throws Exception {
        boolean enrolling = false, portrait = false, passive = false;
        int offset = 0;
        while (offset < args.length) {
            String option = args[offset];
            if (option.equals("--enroll") && !enrolling) enrolling = true;
            else if (option.equals("--portrait") && !portrait) portrait = true;
            else if (option.equals("--passive") && !passive) passive = true;
            else break;
            offset++;
        }
        if ((enrolling && portrait) || args.length > offset + 2
                || (args.length > offset && !args[offset].matches("[0-9]{1,4}"))) {
            System.err.println("Usage: sh run.sh [--passive] [--enroll|--portrait] [camera-index] [http://127.0.0.1:PORT]");
            System.exit(1);
        }
        int cameraIndex = args.length > offset ? Integer.parseInt(args[offset]) : 0;
        String port = System.getenv().getOrDefault("ATTENDANCE_PORT", "5055");
        String apiUrl = args.length > offset + 1 ? args[offset + 1] : "http://127.0.0.1:" + port;
        GatePreview preview;
        PassiveLiveness liveness;
        try {
            preview = new GatePreview(apiUrl, enrolling, portrait, passive);
            preview.enrolledCount = preview.api.health();
            OpenCV.loadLocally();
            liveness = preview.passive ? new PassiveLiveness() : null;
        } catch (Exception e) {
            System.err.println("Camera did not start. " + errorText(e));
            System.err.println("Check the local gate server, port, keys and models. Then retry the same command.");
            System.exit(1);
            return;
        }
        preview.capture(cameraIndex, liveness);
    }
}
