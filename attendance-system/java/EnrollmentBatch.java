/** Binds a click to the clear face on screen and five immediately following frames.
 * No request is retained if the camera loses the face, quality drops or time runs out.
 */
final class EnrollmentBatch {
    record Frame(long at, float[] vector) {}
    record Request(String roll, String name, Frame displayed) {}
    record Completed(String roll, String name, float[] vector) {}

    private final FaceQuality.SampleSet samples = new FaceQuality.SampleSet();
    private Request active;
    private String prompt = "Face ready. Enter roll and name, then click Enroll one face.";

    String prompt() { return prompt; }
    boolean busy() { return active != null; }

    private void reset(String message) {
        active = null;
        samples.reset();
        prompt = message;
    }

    Completed observe(Request click, Frame current) {
        if (click != null) {
            if (active != null) {
                reset("Repeated click. Please start again.");
                return null;
            }
            if (click.roll().isBlank() || click.name().isBlank()) {
                reset("Enter a roll number and name first.");
                return null;
            }
            if (click.displayed() == null || !samples.add(click.displayed().vector())) {
                reset("No clear face. Click again when ready.");
                return null;
            }
            active = click;
        }
        if (active == null) return null;
        if (current == null || current.at() - active.displayed().at() > 1_500_000_000L
                || !samples.add(current.vector())) {
            reset("Capture interrupted. Click again when ready.");
            return null;
        }
        if (!samples.ready()) {
            prompt = "Hold still  " + samples.size() + " / " + FaceQuality.REQUIRED;
            return null;
        }
        Completed result = new Completed(active.roll(), active.name(), samples.average());
        reset("Capture complete");
        return result;
    }

    void result(String message) { reset(message); }
}
