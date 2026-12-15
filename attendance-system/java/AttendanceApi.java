import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Small HTTP client for the local Flask API. */
public final class AttendanceApi {
    public record Match(String roll, String name) {}
    private final HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(2)).build();
    private final String base;
    private boolean verified;
    public AttendanceApi(String base) { this.base = base.replaceAll("/$", ""); }

    public int health() throws Exception {
        verified = false;
        HttpRequest request = HttpRequest.newBuilder(URI.create(base + "/health"))
                .timeout(Duration.ofSeconds(2)).GET().build();
        HttpResponse<String> response = client.send(request, HttpResponse.BodyHandlers.ofString());
        if (response.statusCode() != 200)
            throw new IllegalStateException("Health check returned HTTP " + response.statusCode());
        String service = jsonStringField(response.body(), "service");
        if (!"ccs-face-attendance-api".equals(service))
            throw new IllegalStateException("Expected ccs-face-attendance-api at " + base);
        if (!"ok".equals(jsonStringField(response.body(), "status")))
            throw new IllegalStateException("Attendance service is unavailable");
        Matcher m = Pattern.compile("\\\"enrolled_students\\\"\\s*:\\s*(\\d+)").matcher(response.body());
        if (!m.find()) throw new IllegalStateException("invalid health response");
        int count = Integer.parseInt(m.group(1));
        verified = true;
        return count;
    }

    public String enroll(String roll, String name, float[] vector) throws Exception {
        String body = "{\"roll\":" + quote(roll) + ",\"name\":" + quote(name)
                + ",\"embedding\":" + vectorJson(vector) + "}";
        HttpResponse<String> response = post("/api/students/enroll", body);
        if (response.statusCode() != 201) throw new IllegalStateException(error(response.body(), response.statusCode()));
        return "Enrolled";
    }

    public Match match(float[] vector) throws Exception {
        HttpResponse<String> response = post("/api/matches", "{\"embedding\":" + vectorJson(vector) + "}");
        if (response.statusCode() != 200) throw new IllegalStateException(error(response.body(), response.statusCode()));
        Matcher matchObject = Pattern.compile("\\\"match\\\"\\s*:\\s*(\\{[^}]*\\}|null)")
                .matcher(response.body());
        if (!matchObject.find() || "null".equals(matchObject.group(1))) return null;
        String object = matchObject.group(1);
        String roll = jsonStringField(object, "roll");
        String name = jsonStringField(object, "name");
        if (roll == null || name == null) throw new IllegalStateException("Flask returned an invalid match object");
        return new Match(roll, name);
    }

    public String recordAttendance(String roll) throws Exception {
        HttpResponse<String> response = post("/api/attendance", "{\"roll\":" + quote(roll)
                + ",\"movement_check\":true}");
        if (response.statusCode() != 201 && response.statusCode() != 200)
            throw new IllegalStateException(error(response.body(), response.statusCode()));
        Matcher m = Pattern.compile("\\\"status\\\"\\s*:\\s*\\\"([^\\\"]+)\\\"").matcher(response.body());
        return m.find() ? m.group(1) : "recorded";
    }

    private HttpResponse<String> post(String path, String body) throws Exception {
        // Check the service again after a disconnect before sending more student data.
        if (!verified) health();
        HttpRequest request = HttpRequest.newBuilder(URI.create(base + path)).timeout(Duration.ofSeconds(2))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(body)).build();
        verified = false;
        HttpResponse<String> response = client.send(request, HttpResponse.BodyHandlers.ofString());
        verified = response.statusCode() >= 200 && response.statusCode() < 300;
        return response;
    }

    private static String error(String body, int status) {
        Matcher m = Pattern.compile("\\\"error\\\"\\s*:\\s*\\\"([^\\\"]*)\\\"").matcher(body);
        return "API request failed (HTTP " + status + "): " + (m.find() ? unescape(m.group(1)) : shortBody(body));
    }

    private static String shortBody(String body) {
        String compact = body == null ? "" : body.replaceAll("\\s+", " ").trim();
        return compact.length() <= 240 ? compact : compact.substring(0, 240) + "…";
    }

    private static String jsonStringField(String object, String field) {
        String pattern = "\\\"" + Pattern.quote(field)
                + "\\\"\\s*:\\s*\\\"((?:\\\\.|[^\\\"])*)\\\"";
        Matcher matcher = Pattern.compile(pattern).matcher(object);
        return matcher.find() ? unescape(matcher.group(1)) : null;
    }

    private static String vectorJson(float[] values) {
        StringBuilder b = new StringBuilder("[");
        for (int i=0;i<values.length;i++) { if (i>0) b.append(','); b.append(String.format(Locale.ROOT,"%.9g",values[i])); }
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
    private static String unescape(String s) { return s.replace("\\\"", "\"").replace("\\\\", "\\"); }
}
