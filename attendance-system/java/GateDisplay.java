import java.awt.*;
import java.awt.geom.RoundRectangle2D;
import java.awt.image.BufferedImage;
import java.time.LocalTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.Locale;
import javax.swing.JPanel;

/** Student-facing layout for a vertical screen. The camera image always fits inside the view. */
final class GateDisplay extends JPanel {
    private static final Color ICE = new Color(0x78E7FF), LIGHT = new Color(0xACCCE8);
    private static final Color GREEN = new Color(0x5BFF92), RED = new Color(0xFF697D);
    private static final int W = 720, H = 1280;
    private static final DateTimeFormatter CLOCK = DateTimeFormatter.ofPattern("hh:mm a", Locale.ENGLISH);
    private BufferedImage frame;
    private String prompt = "Starting camera";
    private AttendanceApi.Match match;
    private final boolean passive;
    private GateFlow.Status status = GateFlow.Status.READY;

    GateDisplay(boolean passive) {
        this.passive = passive;
        setBackground(new Color(0x040C18));
    }

    void present(BufferedImage frame, AttendanceApi.Match match, String prompt, GateFlow.Status status) {
        this.frame = frame;
        this.match = passive
                ? (status == GateFlow.Status.FINISHED && match != null && match.phase() == AttendanceApi.Phase.PASSED ? match : null)
                : (status == GateFlow.Status.SCANNING ? match : null);
        this.prompt = prompt;
        this.status = status;
        repaint();
    }

    private void line(Graphics2D g, String value, int baseline, int size, Color color) {
        Font font = new Font(Font.SANS_SERIF, Font.BOLD, size);
        while (size > 18 && g.getFontMetrics(font).stringWidth(value) > 626)
            font = font.deriveFont((float) --size);
        FontMetrics metrics = g.getFontMetrics(font);
        if (metrics.stringWidth(value) > 626) {
            while (metrics.stringWidth(value + "…") > 626)
                value = value.substring(0, value.offsetByCodePoints(value.length(), -1));
            value += "…";
        }
        g.setFont(font);
        g.setColor(color);
        g.drawString(value, (W - metrics.stringWidth(value)) / 2, baseline);
    }

    @Override protected void paintComponent(Graphics graphics) {
        super.paintComponent(graphics);
        Graphics2D g = (Graphics2D) graphics.create();
        try {
            double scale = Math.min((double) getWidth()/W, (double) getHeight()/H);
            g.translate((getWidth()-W*scale)/2, (getHeight()-H*scale)/2);
            g.scale(scale, scale);
            g.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
            g.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BILINEAR);
            g.setPaint(new GradientPaint(0, 0, new Color(0x102745), 0, H, getBackground()));
            g.fillRect(0, 0, W, H);
            boolean finished = status == GateFlow.Status.FINISHED;
            boolean unknown = status == GateFlow.Status.UNKNOWN;
            boolean stopped = status == GateFlow.Status.STOPPED;
            Color accent = finished || match != null ? GREEN : unknown || stopped ? RED : ICE;
            line(g, "CBSE Competitive School", 71, 39, Color.WHITE);
            String clock = LocalTime.now(ZoneId.of("Asia/Kolkata")).format(CLOCK);
            line(g, "MOHANIA     /     GATEVISION     /     " + clock, 117, 22, LIGHT);

            int x = 38, y = 165, width = W - x*2, height = 608;
            Shape mask = new RoundRectangle2D.Double(x, y, width, height, 40, 40);
            g.setColor(new Color(0x020B17));
            g.fill(mask);
            if (frame != null) {
                double fit = Math.min((double) width/frame.getWidth(), (double) height/frame.getHeight());
                int fw = (int) (fit*frame.getWidth()), fh = (int) (fit*frame.getHeight());
                g.drawImage(frame, x + (width-fw)/2, y + (height-fh)/2, fw, fh, null);
            }
            g.setColor(accent);
            g.setStroke(new BasicStroke(4f));
            g.draw(mask);

            int step = finished ? 3 : passive && status == GateFlow.Status.SCANNING ? 1
                    : match == null ? 0 : switch (match.phase()) {
                case LEFT, RIGHT -> 1;
                case RETURN -> 2;
                case PASSED -> 3;
                default -> 0;
            };
            String[] labels = passive ? new String[]{"Face", "Liveness", "Check-in"}
                    : new String[]{"Face", "Turn", "Return"};
            for (int i = 0; i < 3; i++) {
                Color color = i < step ? GREEN : i == step ? accent : LIGHT;
                g.setColor(i <= step ? color : new Color(0x304661));
                g.fillRoundRect(x+220*i, 813, 204, 7, 7, 7);
                g.translate((i-1)*220, 0);
                line(g, labels[i], 856, 21, color);
                g.translate((1-i)*220, 0);
            }
            String instruction = passive || match == null ? prompt : switch (match.phase()) {
                case LEFT -> "←   Turn left on screen";
                case RIGHT -> "Turn right on screen   →";
                case RETURN -> "Look straight again";
                default -> "Hold still";
            };
            line(g, instruction, 939, 46, Color.WHITE);
            if (match != null) {
                line(g, "ROLL " + match.roll(), 1057, 76, GREEN);
                line(g, match.name(), 1124, 44, new Color(0xBCFFD2));
            } else if (finished) {
                line(g, "Check-in complete", 1070, 58, GREEN);
            } else if (stopped) {
                line(g, "Please step away", 1070, 56, RED);
            } else if (unknown) {
                line(g, "Unknown face", 1070, 60, RED);
            } else if (passive && status == GateFlow.Status.SCANNING) {
                line(g, "Look straight at the camera", 1070, 39, LIGHT);
            } else {
                line(g, "One person at a time", 1070, 39, LIGHT);
            }
            line(g, passive ? "PASSIVE LIVENESS PILOT" : "ATTENDANCE PILOT", 1220, 20, LIGHT);
        } finally { g.dispose(); }
    }
}
