import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;
import javax.imageio.ImageIO;

/** Driven solely by test_gate.py with random keys and a disposable Flask server. */
final class GateCheck {
    private static float[] unit(int index) {
        float[] v = new float[128];
        v[index] = 1;
        return v;
    }

    private static void require(boolean ok, String reason) {
        if (!ok) throw new AssertionError(reason);
    }

    private static void batchTests() {
        EnrollmentBatch batch = new EnrollmentBatch();
        var first = new EnrollmentBatch.Frame(0L, unit(0));
        var click = new EnrollmentBatch.Request("0001", "Synthetic", first);
        var second = new EnrollmentBatch.Frame(80_000_000L, unit(0));
        require(batch.observe(click, null) == null && !batch.busy(), "Armed with no one present");
        require(batch.observe(null, second) == null && !batch.busy(), "Captured a passerby");
        batch.observe(click, second);
        batch.observe(null, null);
        require(!batch.busy(), "Did not cancel after face lost");
        batch.observe(click, new EnrollmentBatch.Frame(80_000_000L, unit(1)));
        require(!batch.busy(), "Mixed identities");
        batch.observe(click, new EnrollmentBatch.Frame(1_700_000_000L, unit(0)));
        require(!batch.busy(), "Stale request");
        batch.observe(click, second);
        batch.observe(click, second);
        require(!batch.busy(), "Repeated click");
        for (int i=1; i<FaceQuality.REQUIRED; i++) {
            var result = batch.observe(i == 1 ? click : null, new EnrollmentBatch.Frame(i*80_000_000L, unit(0)));
            if (i < FaceQuality.REQUIRED-1) require(result == null && batch.busy(), "Premature enrollment");
            else require(result != null && result.vector()[0] == 1f && !batch.busy(), "Missing averaged enrollment");
        }
    }

    private static void portraitTest() throws Exception {
        var display = new GateDisplay();
        display.setSize(720, 1280);
        var scene = new BufferedImage(800, 450, BufferedImage.TYPE_INT_RGB);
        Graphics2D sd = scene.createGraphics();
        sd.setPaint(new GradientPaint(0,0,new Color(0x174369),800,450,new Color(0x315676)));
        sd.fillRect(0,0,800,450);
        sd.setColor(Color.WHITE);
        sd.setFont(new Font(Font.SANS_SERIF, Font.BOLD, 21));
        sd.drawString("SYNTHETIC FRAME  /  CAMERA OFF", 210, 240);
        sd.dispose();
        var canvas = new BufferedImage(720,1280,BufferedImage.TYPE_INT_RGB);
        Graphics2D g = canvas.createGraphics();
        display.present(scene,new AttendanceApi.Match("0001", "Test Student", AttendanceApi.Phase.LEFT, null),
                "Turn left",false,false);
        display.paint(g);
        ImageIO.write(canvas, "png", new File(".cache/portrait-check.png"));
        int[] old = canvas.getRGB(60,950,600,220,null,0,600);
        display.present(scene,null,"Please step away",true,false);
        display.paint(g);
        int[] updated = canvas.getRGB(60,950,600,220,null,0,600);
        require(!java.util.Arrays.equals(old,updated),"Old identity stayed on screen");
        g.dispose();
    }

    private static AttendanceApi.Match sample(GateFlow flow, AttendanceApi api, int id, double yaw) throws Exception {
        Thread.sleep(105);
        return flow.sample(api, unit(id), yaw, System.nanoTime());
    }

    private static void cycle(GateFlow flow, AttendanceApi gate, boolean duplicate) throws Exception {
        flow.clear("New attempt");
        var one = sample(flow,gate,0,0);
        require(one.phase() == AttendanceApi.Phase.CENTER,"Did not start centered");
        require(one.name().equals("Test } \"क\" \\ A"),"Escaped UTF-8 name corrupted");
        sample(flow,gate,0,0);
        var turn = sample(flow,gate,0,0);
        require(turn.phase() == AttendanceApi.Phase.LEFT || turn.phase() == AttendanceApi.Phase.RIGHT,"No turn prompt");
        double yaw = turn.phase() == AttendanceApi.Phase.LEFT ? -.26 : .26;
        for (int i=0;i<3;i++) sample(flow,gate,0,yaw);
        require(flow.prompt().contains("Return"),"Return prompt missing");
        for (int i=0;i<2;i++) sample(flow,gate,0,0);
        require(!flow.finished(),"Premature completion");
        sample(flow,gate,0,0);
        require(flow.finished() && flow.prompt().contains(duplicate ? "Already" : "recorded"),"Missing check-in");
        require(sample(flow,gate,0,0)==null && flow.finished(),"No step-away guard");
    }

    public static void main(String[] args) throws Exception {
        if (System.getenv("GATEVISION_TEST_URL") == null) throw new IllegalStateException("Use test_gate.py");
        String url = System.getenv("GATEVISION_TEST_URL");
        batchTests();
        portraitTest();
        for (String invalid : new String[]{"http://example.invalid",url+"/path","http://127.0.0.1:65536",url+"@bad.invalid"}) {
            try { new AttendanceApi(invalid, false); throw new AssertionError("Accepted invalid target"); }
            catch (IllegalArgumentException expected) {}
        }
        var gate = new AttendanceApi(url,false);
        var staff = new AttendanceApi(url,true);
        require(gate.health()==0 && staff.health()==0, "Expected empty temporary roster");
        try { gate.enroll("003","Forbidden",unit(2)); throw new AssertionError("Gate can enroll"); }
        catch (IllegalStateException expected) {}
        try { staff.match(unit(0),0,true); throw new AssertionError("Enrollment can match"); }
        catch (IllegalStateException expected) {}
        staff.enroll("0001","Test } \"क\" \\ A",unit(0));
        staff.enroll("0002","Synthetic B",unit(1));
        require(gate.health()==2,"Enrollment failed");
        GateFlow flow = new GateFlow();
        require(sample(flow,gate,2,0)==null && flow.unknown(),"Unknown accepted");
        sample(flow,gate,0,0);
        sample(flow,gate,0,0);
        require(sample(flow,gate,1,0).phase()==AttendanceApi.Phase.CENTER,"Identity switch advanced");
        sample(flow,gate,1,0);
        flow.clear("Two faces");
        require(sample(flow,gate,1,0).phase()==AttendanceApi.Phase.CENTER,"Did not reset server on interruption");
        cycle(flow,gate,false);
        cycle(flow,gate,true);
        System.out.println("Passed Java checks for enrollment, portrait view, local keys, matching, motion and repeat check-ins.");
    }
}
