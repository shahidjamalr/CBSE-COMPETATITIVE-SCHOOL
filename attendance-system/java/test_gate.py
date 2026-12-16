"""Camera-free Java to Flask integration test with a temporary roster and random keys."""
import os
from pathlib import Path
import runpy
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread
from unittest.mock import patch

from werkzeug.serving import make_server, WSGIRequestHandler


class Quiet(WSGIRequestHandler):
    def log(self, *args):
        pass


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    subprocess.run(["sh", "run.sh", "--prepare"], check=True)
    sys.path.insert(0, str(root.parent / "server"))
    with tempfile.TemporaryDirectory() as temp:
        jar = ".cache/opencv.jar"
        sources = ["GatePreview", "GateDisplay", "AttendanceApi", "ReplyJson", "GateFlow",
                   "FaceQuality", "EnrollmentBatch", "PassiveLiveness", "GateCheck"]
        subprocess.run(["javac", "--release", "17", "-encoding", "UTF-8", "-cp", jar, "-d", temp,
                        *[s + ".java" for s in sources]], check=True)
        for mode in ("motion", "passive"):
            check_mode(root, temp, jar, mode)


def check_mode(root, temp, jar, mode):
    with patch.dict(os.environ, GATEVISION_LIVENESS=mode):
        db = str(Path(temp) / f"{mode}.sqlite3")
        os.environ.update(GATEVISION_MODE="gate", ATTENDANCE_DB=db,
                          GATEVISION_STATE_DIR=str(Path(temp) / mode),
                          GATEVISION_ENROLL_KEY=secrets.token_urlsafe(32),
                          GATEVISION_DEVICE_KEY=secrets.token_urlsafe(32))
        app = runpy.run_path(str(root.parent / "server" / "app.py"), run_name="test_gate_app")["app"]
        server = make_server("127.0.0.1", 0, app, request_handler=Quiet)
        os.environ["GATEVISION_TEST_URL"] = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            subprocess.run(["java", "-Djava.awt.headless=true", "-Djava.net.preferIPv4Stack=true",
                            "-cp", os.pathsep.join([temp,jar]), "GateCheck"], check=True, timeout=35)
        finally:
            server.shutdown()
            thread.join()
            server.server_close()
        with sqlite3.connect(db) as con:
            assert con.execute("SELECT roll FROM attendance").fetchall() == [("0001",)]
        print(f"{mode}: confirmed one attendance row in disposable SQLite. Camera stayed off.")


if __name__ == "__main__":
    main()
