"""Camera-free Java to Flask integration test with a temporary roster and random keys."""
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread

from werkzeug.serving import make_server, WSGIRequestHandler


class Quiet(WSGIRequestHandler):
    def log(self, *args):
        pass


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    subprocess.run(["sh", "run.sh", "--prepare"], check=True)
    with tempfile.TemporaryDirectory() as temp:
        db = str(Path(temp) / "test.sqlite3")
        os.environ.update(GATEVISION_MODE="gate", ATTENDANCE_DB=db,
                          GATEVISION_STATE_DIR=str(Path(temp) / "state"),
                          GATEVISION_ENROLL_KEY=secrets.token_urlsafe(32),
                          GATEVISION_DEVICE_KEY=secrets.token_urlsafe(32))
        sys.path.insert(0, str(root.parent / "server"))
        from app import app
        server = make_server("127.0.0.1", 0, app, request_handler=Quiet)
        os.environ["GATEVISION_TEST_URL"] = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            jar = ".cache/opencv.jar"
            sources = ["GatePreview", "GateDisplay", "AttendanceApi", "ReplyJson", "GateFlow",
                       "FaceQuality", "EnrollmentBatch", "GateCheck"]
            subprocess.run(["javac", "--release", "17", "-encoding", "UTF-8", "-cp", jar, "-d", temp,
                            *[s + ".java" for s in sources]], check=True)
            subprocess.run(["java", "-Djava.awt.headless=true", "-Djava.net.preferIPv4Stack=true",
                            "-cp", os.pathsep.join([temp,jar]), "GateCheck"], check=True, timeout=35)
        finally:
            server.shutdown()
            thread.join()
            server.server_close()
        with sqlite3.connect(db) as con:
            assert con.execute("SELECT roll FROM attendance").fetchall() == [("0001",)]
        print("Confirmed exactly one attendance row in disposable SQLite. Camera stayed off.")


if __name__ == "__main__":
    main()
