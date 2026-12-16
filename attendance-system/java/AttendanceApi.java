import java.io.IOException;
import java.net.URI;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Single-threaded client. Face vectors travel only to the local gate service. */
public final class AttendanceApi {
    public enum Phase { CENTER, LEFT, RIGHT, RETURN, SCANNING, RETRY, REJECTED, TIMEOUT, PASSED }
    public record Match(String roll, String name, Phase phase, String ticket) {
        @Override public String toString() { return "Match[private]"; }
    }
    private static final Pattern LOCAL = Pattern.compile("http://127\\.0\\.0\\.1:([0-9]{1,5})/?");
    private final HttpClient client = HttpClient.newBuilder()
            .version(HttpClient.Version.HTTP_1_1)
            .proxy(HttpClient.Builder.NO_PROXY)
            .followRedirects(HttpClient.Redirect.NEVER)
            .connectTimeout(Duration.ofSeconds(2)).build();
    private final String base, key;
    private final boolean enrolling, passive;
    private boolean verified, passiveServer;

    public AttendanceApi(String url, boolean enrolling) throws IOException {
        this(url, enrolling, false);
    }

    public AttendanceApi(String url, boolean enrolling, boolean passive) throws IOException {
        Matcher match = LOCAL.matcher(url);
        if (!match.matches() || Integer.parseInt(match.group(1)) < 1 || Integer.parseInt(match.group(1)) > 65535)
            throw new IllegalArgumentException("Use the local gate URL http://127.0.0.1:PORT");
        base = url.replaceAll("/$", "");
        this.enrolling = enrolling;
        this.passive = passive;
        String env = enrolling ? "GATEVISION_ENROLL_KEY" : "GATEVISION_DEVICE_KEY";
        Path file = Path.of("../server/.gatevision", enrolling ? "enroll.key" : "device.key");
        String value = System.getenv(env);
        if (value == null) {
            try { value = Files.readString(file).strip(); }
            catch (IOException e) {
                throw new IOException("Missing local key. Start the gate server first or set " + env);
            }
        }
        if (!value.matches("[!-~]{32,256}")) throw new IllegalArgumentException("Invalid local key for " + env);
        key = value;
    }

    public int health() throws Exception {
        verified = false;
        ReplyJson data = request("/health", null);
        if (!"ccs-face-attendance-api".equals(data.text("service")) || !"ok".equals(data.text("status"))
                || data.count("api_version") != 2 || !"gate".equals(data.text("mode")))
            throw new IllegalStateException("Expected GateVision API v2 in gate mode");
        // Older v2 servers only supported a turn challenge. Never infer passive support.
        String mode = data.textOr("liveness", "motion");
        if (!mode.equals("motion") && !mode.equals("passive"))
            throw new IllegalStateException("Unknown gate liveness mode");
        passiveServer = mode.equals("passive");
        if (passive && !passiveServer)
            throw new IllegalStateException("Start Flask with GATEVISION_LIVENESS=passive first.");
        if (!passive && !enrolling && passiveServer)
            throw new IllegalStateException("This gate requires sh run.sh --passive.");
        int count = data.count("enrolled_students");
        verified = true;
        return count;
    }

    boolean passiveServer() { return passiveServer; }

    public void enroll(String roll, String name, float[] vector) throws Exception {
        if (!enrolling) throw new IllegalStateException("Enrollment requires --enroll");
        if (!verified) health();
        String body = "{\"liveness\":" + quote(passiveServer ? "passive" : "motion")
                + ",\"roll\":" + quote(roll) + ",\"name\":" + quote(name)
                + ",\"embedding\":" + vectorJson(vector) + "}";
        if (!"enrolled".equals(request("/api/students/enroll", body).text("status")))
            throw new IllegalStateException("Enrollment not confirmed");
    }

    public Match match(float[] vector, double yaw, boolean reset) throws Exception {
        return match(vector, yaw, reset, null);
    }

    public Match match(float[] vector, double yaw, boolean reset, Double padScore) throws Exception {
        if (enrolling) throw new IllegalStateException("Close enrollment before running gate mode");
        if (!Double.isFinite(yaw)) throw new IllegalArgumentException("Invalid face landmarks");
        if (passive != (padScore != null) || (passive
                && (!Double.isFinite(padScore) || padScore < 0 || padScore > 1)))
            throw new IllegalArgumentException("Invalid liveness measurement for this gate");
        String body = "{\"embedding\":" + vectorJson(vector) + ",\"yaw\":" + yaw
                + (passive ? ",\"pad_score\":" + padScore : "")
                + ",\"single_face\":true,\"reset\":" + reset + "}";
        ReplyJson data = request("/api/matches", body);
        ReplyJson candidate = data.nullableObject("match");
        if (candidate == null && !passive) return null;
        Phase phase = Phase.valueOf(data.text("phase"));
        if (candidate == null) {
            if (phase == Phase.RETRY) return null;
            if (phase == Phase.REJECTED || phase == Phase.TIMEOUT) return new Match(null, null, phase, null);
            throw new IllegalStateException("Missing identity for liveness check");
        }
        String ticket = phase == Phase.PASSED ? data.text("ticket") : null;
        return new Match(candidate.text("roll"), candidate.text("name"), phase, ticket);
    }

    public String recordAttendance(Match match) throws Exception {
        if (enrolling) throw new IllegalStateException("Cannot record attendance in enrollment mode");
        if (match.phase() != Phase.PASSED || match.ticket() == null || match.ticket().isBlank())
            throw new IllegalStateException("Complete the liveness check first");
        String body = "{\"roll\":" + quote(match.roll()) + ",\"ticket\":" + quote(match.ticket())
                + (passive ? ",\"passive_check\":true}" : ",\"movement_check\":true}");
        String result = request("/api/attendance", body).text("status");
        if (!result.equals("present") && !result.equals("already_marked"))
            throw new IllegalStateException("Attendance not confirmed");
        return result;
    }

    private ReplyJson request(String path, String body) throws Exception {
        // A disconnect forces a new service check before another face is sent.
        if (body != null && !verified) health();
        HttpRequest.Builder req = HttpRequest.newBuilder(URI.create(base + path))
                .timeout(Duration.ofSeconds(2)).header("Authorization", "Bearer " + key);
        if (body == null) req.GET();
        else req.header("Content-Type", "application/json").POST(HttpRequest.BodyPublishers.ofString(body));
        verified = false;
        HttpResponse<String> response = client.send(req.build(), HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
        int status = response.statusCode();
        if (status != 200 && status != 201) {
            String reason = switch (status) {
                case 401 -> "Gate key rejected. Check local setup.";
                case 403 -> "Check key permissions or retry the scan.";
                case 409 -> enrolling ? "Check enrollment mode or a duplicate roll or face." : "Ticket already used.";
                default -> "GateVision request failed.";
            };
            throw new IllegalStateException(reason + " (HTTP " + status + ")");
        }
        ReplyJson data = ReplyJson.parse(response.body());
        if (body != null) verified = true;
        return data;
    }

    private static String vectorJson(float[] values) {
        if (values.length != 128) throw new IllegalArgumentException("SFace requires 128 numbers");
        StringBuilder b = new StringBuilder("[");
        for (float v : values) {
            if (!Float.isFinite(v)) throw new IllegalArgumentException("Invalid face vector");
            if (b.length() > 1) b.append(',');
            b.append(v);
        }
        return b.append(']').toString();
    }

    private static String quote(String s) {
        StringBuilder b = new StringBuilder("\"");
        for (char c : s.toCharArray()) {
            if (c == '"' || c == '\\') b.append('\\').append(c);
            else if (c < 32) b.append(String.format(Locale.ROOT,"\\u%04x", (int)c));
            else b.append(c);
        }
        return b.append('"').toString();
    }
}
