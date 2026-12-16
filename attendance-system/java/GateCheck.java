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
        var display = new GateDisplay(false);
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
                "Turn left",GateFlow.Status.SCANNING);
        display.paint(g);
        ImageIO.write(canvas, "png", new File(".cache/portrait-check.png"));
        int[] old = canvas.getRGB(60,950,600,220,null,0,600);
        display.present(scene,null,"Please step away",GateFlow.Status.FINISHED);
        display.paint(g);
        int[] updated = canvas.getRGB(60,950,600,220,null,0,600);
        require(!java.util.Arrays.equals(old,updated),"Old identity stayed on screen");
        display = new GateDisplay(true);
        display.setSize(720, 1280);
        var candidate = new AttendanceApi.Match("0001", "Synthetic", AttendanceApi.Phase.SCANNING, null);
        display.present(scene,null,"Hold still",GateFlow.Status.SCANNING);
        display.paint(g);
        old = canvas.getRGB(60,950,600,220,null,0,600);
        display.present(scene,candidate,"Hold still",GateFlow.Status.SCANNING);
        display.paint(g);
        updated = canvas.getRGB(60,950,600,220,null,0,600);
        require(java.util.Arrays.equals(old, updated), "Leaked a candidate before confirmation");
        ImageIO.write(canvas, "png", new File(".cache/passive-portrait-check.png"));
        g.dispose();
    }

    private static AttendanceApi.Match passive(GateFlow flow, AttendanceApi gate, int id, double score)
            throws Exception {
        long now = System.nanoTime();
        require(flow.passiveFrame(1, null, now), "Camera should be ready");
        return flow.passiveSample(gate, unit(id), 0, score, now);
    }

    private static void passiveTests(AttendanceApi gate) throws Exception {
        for (double score : new double[]{Double.NaN, Double.POSITIVE_INFINITY, -1, 1.1}) {
            try { gate.match(unit(0), 0, true, score); throw new AssertionError("Invalid score accepted"); }
            catch (IllegalArgumentException expected) {}
        }
        try { gate.match(unit(0), 0, true); throw new AssertionError("Missing score accepted"); }
        catch (IllegalArgumentException expected) {}
        GateFlow flow = new GateFlow();
        require(passive(flow,gate,0,.1)==null && flow.stopped() && !flow.finished(), "Spoof accepted");
        long now = System.nanoTime();
        require(!flow.passiveFrame(1,null,now), "Missing step-away guard");
        flow.passiveFrame(0,null,now);
        require(!flow.passiveFrame(1,null,now+100_000_000L),"One blank frame reset the gate");
        flow.passiveFrame(0,null,now+200_000_000L);
        flow.passiveFrame(0,null,now+600_000_000L);
        require(passive(flow,gate,2,.99)==null && flow.unknown(),"Unknown accepted");
        require(passive(flow,gate,2,.10)==null && flow.stopped(),"Unmatched rejection lost");
        flow.clear("Next attempt");
        require(passive(flow,gate,0,.99)==null && !flow.finished(),"Single frame accepted");
        require(passive(flow,gate,1,.99)==null && flow.stopped(),"Mixed identities accepted");
        flow.clear("Next attempt");
        passive(flow,gate,0,.99);
        flow.interrupt("Blur");
        require(passive(flow,gate,1,.99)==null && flow.stopped(),"Face changed after blur");
        flow.clear("Next attempt");
        passive(flow,gate,0,.99);
        require(!flow.passiveFrame(2,null,System.nanoTime()) && flow.stopped(),"Two faces accepted");
        flow.clear("Next attempt");
        now = System.nanoTime();
        flow.passiveFrame(1,"Blur",now);
        flow.passiveFrame(1,null,now+4_999_000_000L);
        flow.interrupt("Frozen frame");
        require(!flow.passiveFrame(1,null,now+5_000_000_000L) && flow.stopped() && !flow.finished(),
                "Uncertain or frozen frame extended deadline");
        for (int attempt=0; attempt<2; attempt++) {
            flow.clear("Next attempt");
            require(passive(flow,gate,0,.65)==null && !flow.finished(), "Uncertain score accepted");
            long begin = System.nanoTime();
            AttendanceApi.Match shown = null;
            for (int i=0; i<20 && !flow.finished(); i++) {
                Thread.sleep(160);
                shown = passive(flow,gate,0,.99);
                if (!flow.finished()) require(shown==null,"Identity leaked while scanning");
            }
            long elapsed = System.nanoTime() - begin;
            System.out.printf("Synthetic passive check-in %d completed in %.2f s%n", attempt + 1, elapsed / 1e9);
            require(elapsed>=2_000_000_000L && elapsed<5_000_000_000L, "Unexpected scan timing");
            require(flow.finished() && shown!=null && shown.roll().equals("0001") && shown.ticket()==null,
                    "Missing confirmation or displayed a live ticket");
            require(flow.prompt().contains(attempt==0 ? "recorded" : "Already"),"Missing repeat status");
            require(!flow.passiveFrame(1,null,System.nanoTime()), "Duplicate attempt");
        }
        System.out.println("Passed passive timing, unknown, spoof, identity, interruption and retry checks.");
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
        boolean passive = "passive".equals(System.getenv("GATEVISION_LIVENESS"));
        if (!passive) {
            batchTests();
            portraitTest();
        }
        for (String invalid : new String[]{"http://example.invalid",url+"/path","http://127.0.0.1:65536",url+"@bad.invalid"}) {
            try { new AttendanceApi(invalid, false); throw new AssertionError("Accepted invalid target"); }
            catch (IllegalArgumentException expected) {}
        }
        try { new AttendanceApi(url,false,!passive).health(); throw new AssertionError("Wrong gate mode accepted"); }
        catch (IllegalStateException expected) {}
        var gate = new AttendanceApi(url,false,passive);
        var staff = new AttendanceApi(url,true,passive);
        require(gate.health()==0 && staff.health()==0, "Expected empty temporary roster");
        try { gate.enroll("003","Forbidden",unit(2)); throw new AssertionError("Gate can enroll"); }
        catch (IllegalStateException expected) {}
        try { staff.match(unit(0),0,true); throw new AssertionError("Enrollment can match"); }
        catch (IllegalStateException expected) {}
        staff.enroll("0001","Test } \"क\" \\ A",unit(0));
        staff.enroll("0002","Synthetic B",unit(1));
        require(gate.health()==2,"Enrollment failed");
        if (passive) {
            passiveTests(gate);
            return;
        }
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
