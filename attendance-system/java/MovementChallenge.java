import java.util.concurrent.ThreadLocalRandom;

/** Educational head-turn sequence; this is not validated presentation attack detection. */
public final class MovementChallenge {
    public enum State { IDLE, TURN, RETURN, PASSED, FAILED }
    private State state = State.IDLE;
    private String roll;
    private double baseline;
    private int direction;
    private int consecutive;
    private long startedAt;

    public State state() { return state; }
    public String roll() { return roll; }

    public boolean start(String matchedRoll, double yaw, long now) {
        if (matchedRoll == null || !Double.isFinite(yaw) || Math.abs(yaw) > 0.15) return false;
        roll = matchedRoll;
        baseline = yaw;
        direction = ThreadLocalRandom.current().nextBoolean() ? 1 : -1;
        consecutive = 0;
        startedAt = now;
        state = State.TURN;
        return true;
    }

    public void update(String matchedRoll, double yaw, boolean oneFace, long now) {
        if (state != State.TURN && state != State.RETURN) return;
        if (now - startedAt > 8_000_000_000L || !oneFace || !roll.equals(matchedRoll)
                || !Double.isFinite(yaw)) {
            state = State.FAILED;
            return;
        }
        boolean action = state == State.TURN
                ? direction * (yaw - baseline) >= 0.20
                : Math.abs(yaw - baseline) <= 0.09;
        consecutive = action ? consecutive + 1 : 0;
        if (consecutive >= 3) {
            state = state == State.TURN ? State.RETURN : State.PASSED;
            consecutive = 0;
        }
    }

    public String message() {
        return switch (state) {
            case IDLE -> "Movement check not started";
            case TURN -> "Turn head until nose moves " + (direction > 0 ? "RIGHT" : "LEFT") + " on screen";
            case RETURN -> "Return to face the camera";
            case PASSED -> "Movement check passed (demo only)";
            case FAILED -> "Movement check failed; retry";
        };
    }
}
