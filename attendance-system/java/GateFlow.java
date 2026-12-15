/** The server chooses the direction, counts samples and issues the final ticket.
 * Java clears the attempt whenever observation continuity is broken.
 */
final class GateFlow {
    private static final long MAX_GAP = 800_000_000L;
    private String candidate;
    private long lastSample;
    private AttendanceApi.Phase previous;
    private boolean finished, unknown;
    private String prompt = "Stand alone and face the camera";

    String prompt() { return prompt; }
    boolean finished() { return finished; }
    boolean unknown() { return unknown; }

    void clear(String reason) {
        candidate = null;
        previous = null;
        finished = false;
        unknown = false;
        prompt = reason;
    }

    AttendanceApi.Match sample(AttendanceApi api, float[] embedding, double yaw, long captured) throws Exception {
        if (finished) return null;
        if (!Double.isFinite(yaw)) {
            clear("Face the camera");
            return null;
        }
        if (candidate != null && captured - lastSample > MAX_GAP) clear("Look straight and hold still");
        AttendanceApi.Match match = api.match(embedding, yaw, candidate == null);
        if (System.nanoTime() - captured > MAX_GAP) {
            clear("Slow response. Face the camera again.");
            return null;
        }
        if (match == null) {
            clear("No clear match. Face the camera alone.");
            unknown = true;
            return null;
        }
        unknown = false;
        boolean sameRoll = match.roll().equals(candidate);
        if (!sameRoll && match.phase() != AttendanceApi.Phase.CENTER) {
            clear("Look straight and hold still");
            return null;
        }
        if (match.phase() == AttendanceApi.Phase.PASSED) {
            // Reject a stale or out-of-order completion. Never reuse a cached
            // overlay or ticket. This sample itself must match after the turn.
            if (!sameRoll || previous != AttendanceApi.Phase.RETURN) {
                clear("Movement interrupted. Try again.");
                return null;
            }
            String result = api.recordAttendance(match);
            finished = true;
            prompt = result.equals("present") ? "Attendance recorded. Please step away."
                    : "Already checked in today. Please step away.";
            return null;
        }
        candidate = match.roll();
        previous = match.phase();
        lastSample = captured;
        prompt = switch (previous) {
            case CENTER -> "Look straight and hold still";
            case LEFT, RIGHT -> "Turn until your nose moves " + previous + " on screen";
            case RETURN -> "Return to face the camera";
            case PASSED -> throw new IllegalStateException("Unexpected completed check");
        };
        return match;
    }
}
