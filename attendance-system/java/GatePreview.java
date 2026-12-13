import java.awt.*;
import java.awt.image.BufferedImage;
import java.awt.image.DataBufferByte;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;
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
    private static final double COSINE_THRESHOLD = 0.363;
    private static final double MIN_GAP = 0.08;
    private JFrame window;
    private JLabel video;
    private JLabel stats;
    private JTextField studentId;
    private final AtomicReference<String> enrollRequest = new AtomicReference<>();
    private final EmbeddingStore roster;

    private GatePreview() throws Exception { roster = new EmbeddingStore(); }

    private void showWindow() {
        window = new JFrame("CBSE Competitive School • Recognition preview");
        video = new JLabel("Starting camera…", SwingConstants.CENTER);
        stats = new JLabel("Waiting for the first frame");
        studentId = new JTextField(18);
        JButton enroll = new JButton("Enroll one face");
        enroll.addActionListener(event -> {
            String id = studentId.getText().trim();
            if (id.isEmpty()) { stats.setText("Enter a student ID or name first."); return; }
            enrollRequest.set(id);
            stats.setText("Enrollment requested for " + id + "; face the camera alone.");
        });
        window.setDefaultCloseOperation(JFrame.DISPOSE_ON_CLOSE);
        window.getContentPane().setBackground(new Color(16, 32, 52));
        JLabel title = new JLabel("School gate   /   Recognition preview only — no attendance");
        for (JLabel label : new JLabel[]{title, stats, video}) {
            label.setForeground(Color.WHITE);
            label.setBorder(BorderFactory.createEmptyBorder(12, 16, 12, 16));
        }
        title.setFont(title.getFont().deriveFont(Font.BOLD, 18f));
        stats.setFont(new Font(Font.MONOSPACED, Font.PLAIN, 14));
        video.setPreferredSize(new Dimension(WIDTH + 32, 474));
        JPanel footer = new JPanel(new BorderLayout());
        JPanel controls = new JPanel();
        footer.setBackground(new Color(16, 32, 52));
        controls.setBackground(new Color(235, 239, 244));
        controls.add(new JLabel("Student ID / name:"));
        controls.add(studentId);
        controls.add(enroll);
        footer.add(controls, BorderLayout.NORTH);
        footer.add(stats, BorderLayout.SOUTH);
        window.add(title, BorderLayout.NORTH);
        window.add(video, BorderLayout.CENTER);
        window.add(footer, BorderLayout.SOUTH);
        window.pack();
        window.setLocationRelativeTo(null);
        window.setVisible(true);
    }

    private static void drawFace(Mat image, float[] row, String label) {
        // Each row contains x, y, width, height, five (x,y) landmarks and a score.
        Point start = new Point(row[0], row[1]);
        Point end = new Point(row[0] + row[2], row[1] + row[3]);
        Imgproc.rectangle(image, start, end, new Scalar(147, 230, 64), 2);
        for (int j = 4; j < 14; j += 2) {
            Imgproc.circle(image, new Point(row[j], row[j+1]), 3, new Scalar(0, 205, 255), -1);
        }
        Imgproc.putText(image, label, new Point(Math.max(0, row[0]), Math.max(22, row[1] - 8)),
                Imgproc.FONT_HERSHEY_SIMPLEX, 0.65, new Scalar(255, 255, 255), 2);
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

    private String possibleMatch(float[] vector) {
        double best = -1, second = -1;
        String name = "Unknown";
        for (Map.Entry<String, float[]> entry : roster.entries().entrySet()) {
            double score = 0;
            float[] saved = entry.getValue();
            for (int i = 0; i < vector.length; i++) score += (double) vector[i] * saved[i];
            if (score > best) { second = best; best = score; name = entry.getKey(); }
            else if (score > second) second = score;
        }
        if (best < COSINE_THRESHOLD || (second >= 0 && best - second < MIN_GAP)) return "Unknown";
        return "Possible: " + name;
    }

    private void capture(int index) throws Exception {
        VideoCapture camera = new VideoCapture();
        Mat frame = new Mat(), preview = new Mat(), faces = new Mat();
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
            int frames = 0;
            double fps = 0;
            while (window.isDisplayable()) {
                if (!camera.read(frame) || frame.empty()) {
                    throw new IllegalStateException("Camera stopped providing frames. Reconnect and restart.");
                }
                double scale = Math.min(1.0, Math.min((double) WIDTH / frame.cols(), 600.0 / frame.rows()));
                Imgproc.resize(frame, preview, new Size(), scale, scale, Imgproc.INTER_AREA);
                detector.setInputSize(preview.size());
                long start = System.nanoTime();
                detector.detect(preview, faces);
                double milliseconds = (System.nanoTime() - start) / 1_000_000.0;
                String request = enrollRequest.get();
                for (int i = 0; i < faces.rows(); i++) {
                    float[] row = new float[15];
                    faces.get(i, 0, row);
                    Mat face = faces.row(i);
                    try {
                        float[] vector = embedding(recognizer, preview, face);
                        String label = possibleMatch(vector);
                        if (request != null && faces.rows() == 1 && row[14] >= 0.95f
                                && row[2] >= 100 && row[3] >= 100
                                && enrollRequest.compareAndSet(request, null)) {
                            try {
                                roster.add(request, vector);
                                label = "Enrolled: " + request;
                            } catch (Exception e) {
                                label = "Enrollment failed";
                                System.err.println("Could not save enrollment: " + e.getMessage());
                            }
                        }
                        drawFace(preview, row, label);
                    } finally { face.release(); }
                }

                frames++;
                long now = System.nanoTime();
                if (now - since >= 1_000_000_000L) {
                    fps = frames * 1_000_000_000.0 / (now - since);
                    frames = 0;
                    since = now;
                }
                String status = String.format(Locale.ROOT,
                        "Faces %d  |  Enrolled %d  |  Preview %s FPS  |  Detection + matching %.1f ms%s",
                        faces.rows(), roster.entries().size(),
                        fps == 0 ? "…" : String.format(Locale.ROOT, "%.1f", fps), milliseconds,
                        enrollRequest.get() == null ? "" : "  |  Waiting for one clear face");
                BufferedImage image = new BufferedImage(preview.cols(), preview.rows(), BufferedImage.TYPE_3BYTE_BGR);
                preview.get(0, 0, ((DataBufferByte) image.getRaster().getDataBuffer()).getData());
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
                });
            }
        } finally {
            camera.release();
            frame.release();
            preview.release();
            faces.release();
            if (window != null) SwingUtilities.invokeLater(window::dispose);
        }
    }

    public static void main(String[] args) throws Exception {
        OpenCV.loadLocally();
        int cameraIndex = args.length == 0 ? 0 : Integer.parseInt(args[0]);
        new GatePreview().capture(cameraIndex);
    }
}
