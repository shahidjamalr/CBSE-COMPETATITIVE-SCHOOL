import java.awt.*;
import java.awt.image.BufferedImage;
import java.awt.image.DataBufferByte;
import java.util.Locale;
import javax.swing.*;
import nu.pattern.OpenCV;
import org.opencv.core.Mat;
import org.opencv.core.Scalar;
import org.opencv.core.Size;
import org.opencv.core.Point;
import org.opencv.imgproc.Imgproc;
import org.opencv.objdetect.FaceDetectorYN;
import org.opencv.videoio.VideoCapture;

/** Local camera preview. A detected face is never treated as attendance. */
public class GatePreview {
    private static final int WIDTH = 800;
    private JFrame window;
    private JLabel video;
    private JLabel stats;

    private void showWindow() {
        window = new JFrame("CBSE Competitive School • Camera preview");
        video = new JLabel("Starting camera…", SwingConstants.CENTER);
        stats = new JLabel("Waiting for the first frame");
        window.setDefaultCloseOperation(JFrame.DISPOSE_ON_CLOSE);
        window.getContentPane().setBackground(new Color(16, 32, 52));
        JLabel title = new JLabel("School gate   /   Face detection only");
        for (JLabel label : new JLabel[]{title, stats, video}) {
            label.setForeground(Color.WHITE);
            label.setBorder(BorderFactory.createEmptyBorder(12, 16, 12, 16));
        }
        title.setFont(title.getFont().deriveFont(Font.BOLD, 18f));
        stats.setFont(new Font(Font.MONOSPACED, Font.PLAIN, 14));
        video.setPreferredSize(new Dimension(WIDTH + 32, 474));
        window.add(title, BorderLayout.NORTH);
        window.add(video, BorderLayout.CENTER);
        window.add(stats, BorderLayout.SOUTH);
        window.pack();
        window.setLocationRelativeTo(null);
        window.setVisible(true);
    }

    private static void drawFaces(Mat image, Mat faces) {
        // Each row contains x, y, width, height, five (x,y) landmarks and a score.
        float[] row = new float[15];
        for (int i = 0; i < faces.rows(); i++) {
            faces.get(i, 0, row);
            Point start = new Point(row[0], row[1]);
            Point end = new Point(row[0] + row[2], row[1] + row[3]);
            Imgproc.rectangle(image, start, end, new Scalar(147, 230, 64), 2);
            for (int j = 4; j < 14; j += 2) {
                Imgproc.circle(image, new Point(row[j], row[j+1]), 3, new Scalar(0, 205, 255), -1);
            }
        }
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
                drawFaces(preview, faces);

                frames++;
                long now = System.nanoTime();
                if (now - since >= 1_000_000_000L) {
                    fps = frames * 1_000_000_000.0 / (now - since);
                    frames = 0;
                    since = now;
                }
                String status = String.format(Locale.ROOT,
                        "Faces %d    |    Preview %s FPS    |    YuNet %.1f ms",
                        faces.rows(), fps == 0 ? "…" : String.format(Locale.ROOT, "%.1f", fps), milliseconds);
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
