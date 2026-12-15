#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    echo "GateVision needs Python setup. Follow the first-run steps in server/README.md." >&2
    exit 1
fi

exec .venv/bin/python - <<'PY'
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time

host = "127.0.0.1"
value = os.environ.get("ATTENDANCE_PORT", "5055")
if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= 65535:
    sys.exit("Set ATTENDANCE_PORT to a number from 1 to 65535.")
port = int(value)
url = f"http://{host}:{port}/experience?demo=1"


def health():
    # Direct loopback request. Never follow a redirect or use a network proxy.
    conn = http.client.HTTPConnection(host, port, timeout=1)
    try:
        conn.request("GET", "/health")
        response = conn.getresponse()
        data = json.loads(response.read(4096))
        if (response.status == 200 and isinstance(data, dict)
                and data.get("service") == "ccs-face-attendance-api" and data.get("status") == "ok"):
            return "ready"
    except ConnectionRefusedError:
        return "free"
    except (OSError, http.client.HTTPException, ValueError):
        pass
    finally:
        conn.close()
    return "busy"


def show_demo():
    print(f"Open {url}", flush=True)
    try:
        subprocess.run(["open", url], check=True)
    except (OSError, subprocess.CalledProcessError):
        print("Paste the address above into your browser.")


def wait_for_server():
    for _ in range(50):
        time.sleep(0.2)
        if health() == "ready":
            show_demo()
            return
    print(f"GateVision is still starting. Once ready, open {url}")


state = health()
if state == "ready":
    print("GateVision is already running. Keep the original server window open.")
    show_demo()
elif state == "busy":
    sys.exit(f"Port {port} is busy. Choose another ATTENDANCE_PORT for both GateVision and Java.")
else:
    try:
        from app import app
    except ModuleNotFoundError as error:
        sys.exit(f"Missing {error.name}. Follow the first-run steps in server/README.md.")
    print("Keep this window open. Press Control+C here to stop GateVision.", flush=True)
    threading.Thread(target=wait_for_server, daemon=True).start()
    app.run(host=host, port=port, debug=False)
PY
