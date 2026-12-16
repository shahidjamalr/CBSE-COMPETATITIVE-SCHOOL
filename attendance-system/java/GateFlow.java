/** One person per attempt. Only the local server can issue a check-in ticket. */
final class GateFlow {
    enum Status { READY, SCANNING, UNKNOWN, STOPPED, FINISHED }
    private static final long MAX_GAP = 800_000_000L;
    private static final long LIMIT = 5_000_000_000L;
    private static final long STEP_AWAY = 350_000_000L;
    private static final long UNSET = Long.MIN_VALUE;
    private static final String TIMEOUT = "Scan timed out. Step away and try again.";
    private String candidate;
    private long lastSample;
    private long started = UNSET, emptySince = UNSET;
    private AttendanceApi.Phase previous;
    private Status status = Status.READY;
    private String prompt = "Stand alone and face the camera";

    String prompt() { return prompt; }
    Status status() { return status; }
    boolean finished() { return status == Status.FINISHED; }
    boolean unknown() { return status == Status.UNKNOWN; }
    boolean stopped() { return status == Status.STOPPED; }

    void clear(String reason) {
        started = emptySince = UNSET;
        candidate = null;
        interrupt(reason);
    }

    // A blur, dropped frame or brief occlusion cannot transfer this attempt to
    // another student. Restart the server streak but keep our original roll.
    void interrupt(String reason) {
        previous = null;
        status = Status.READY;
        prompt = reason;
    }

    void stop(String reason) {
        candidate = null;
        interrupt(reason);
        status = Status.STOPPED;
    }

    // Call for every camera frame, even between API samples. A bad frame breaks
    // the streak. Only a visibly empty gate can restart the five-second clock.
    boolean passiveFrame(int faces, String issue, long now) {
        if (faces == 0) {
            if (emptySince == UNSET) emptySince = now;
            if (now - emptySince >= STEP_AWAY) clear("Stand alone and face the camera");
            else if (!finished() && !stopped()) interrupt("Stand alone and face the camera");
            return false;
        }
        emptySince = UNSET;
        if (finished() || stopped()) return false;
        if (faces != 1) {
            if (started != UNSET) stop("Multiple faces. Please step away.");
            else interrupt("One person at a time");
            return false;
        }
        if (started == UNSET) started = now;
        if (now - started >= LIMIT) stop(TIMEOUT);
        else if (issue != null) interrupt(issue);
        else return true;
        return false;
    }

    // Hide the candidate throughout scanning. Return a display-only identity
    // without a ticket only after Flask confirms the database transaction.
    AttendanceApi.Match passiveSample(AttendanceApi api, float[] embedding, double yaw,
                                      double padScore, long captured) throws Exception {
        if (started == UNSET || finished() || stopped()) return null;
        long now = System.nanoTime();
        if (now - started >= LIMIT) {
            stop(TIMEOUT);
            return null;
        }
        if (now - captured > MAX_GAP || (previous != null && captured - lastSample > MAX_GAP)) {
            interrupt("Scan interrupted. Hold still.");
            return null;
        }
        AttendanceApi.Match match = api.match(embedding, yaw, previous == null, padScore);
        now = System.nanoTime();
        if (now - started >= LIMIT || (match != null && match.phase() == AttendanceApi.Phase.TIMEOUT)) {
            stop(TIMEOUT);
        } else if (match != null && match.phase() == AttendanceApi.Phase.REJECTED) {
            stop("Liveness check failed. Please step away.");
        } else if (now - captured > MAX_GAP) {
            stop("Slow response. Step away and retry.");
        } else if (match == null) {
            previous = AttendanceApi.Phase.RETRY;
            lastSample = captured;
            prompt = "No clear match. Look straight at the camera.";
            status = Status.UNKNOWN;
        } else if (candidate != null && !candidate.equals(match.roll())) {
            stop("Face changed. Please step away.");
        } else if (match.phase() == AttendanceApi.Phase.PASSED) {
            if (candidate == null || previous != AttendanceApi.Phase.SCANNING) {
                stop("Scan interrupted. Step away and retry.");
            } else {
                confirm(api.recordAttendance(match));
                return new AttendanceApi.Match(match.roll(), match.name(), match.phase(), null);
            }
        } else if (match.phase() == AttendanceApi.Phase.SCANNING || match.phase() == AttendanceApi.Phase.RETRY) {
            candidate = match.roll();
            previous = match.phase();
            lastSample = captured;
            status = Status.SCANNING;
            prompt = previous == AttendanceApi.Phase.SCANNING
                    ? "Checking liveness. Hold still." : "Hold still and face the light.";
        } else {
            stop("Unexpected check. Please step away.");
        }
        return null;
    }

    private void confirm(String result) {
        candidate = null;
        status = Status.FINISHED;
        prompt = result.equals("present") ? "Attendance recorded. Please step away."
                : "Already checked in today. Please step away.";
    }

    AttendanceApi.Match sample(AttendanceApi api, float[] embedding, double yaw, long captured) throws Exception {
        if (finished() || stopped()) return null;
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
            status = Status.UNKNOWN;
            return null;
        }
        status = Status.SCANNING;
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
            confirm(api.recordAttendance(match));
            return null;
        }
        candidate = match.roll();
        previous = match.phase();
        lastSample = captured;
        prompt = switch (previous) {
            case CENTER -> "Look straight and hold still";
            case LEFT, RIGHT -> "Turn until your nose moves " + previous + " on screen";
            case RETURN -> "Return to face the camera";
            default -> throw new IllegalStateException("Unexpected movement check");
        };
        return match;
    }
}
