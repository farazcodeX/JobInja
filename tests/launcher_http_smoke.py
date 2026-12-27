"""Loopback-only subprocess smoke; --windows-launcher exercises start.bat in CI."""
import argparse
import io
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen

from openpyxl import load_workbook


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--windows-launcher", action="store_true")
    args = parser.parse_args()
    if args.windows_launcher and os.name != "nt":
        parser.error("The batch launcher requires native Windows")
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        if args.windows_launcher:
            port = 3000
            command = ["cmd.exe", "/c", "start.bat"]
        else:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            command = [sys.executable, "-m", "jobinja.demo", "--serve",
                       "--output-dir", str(root / "synthetic"), "--port", str(port)]
        with socket.socket() as sock:
            # Refuse to attach to an existing service.
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError("Smoke test port already in use.")
        options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        base = f"http://127.0.0.1:{port}"
        def request(path, method="GET"):
            with urlopen(Request(base + path, method=method), timeout=5) as response:
                return response.status, response.read()
        def get(path):
            status, body = request(path)
            assert status == 200
            return json.loads(body)
        with (root / "server.log").open("wb") as stream:
            process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT, **options)
            try:
                deadline = time.monotonic() + 180
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError("Demo process exited before readiness.")
                    try:
                        if get("/healthz") == {"status": "alive"}:
                            break
                    except OSError:
                        time.sleep(.25)
                else:
                    raise RuntimeError("Demo startup timeout.")
                assert get("/api/readiness") == {"status": "ready"}
                assert get("/api/dashboard")["total_applications"] > 0
                status, body = request("/api/scan", "POST")
                assert status == 202
                run_id = json.loads(body)["run_id"]
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    result = get("/api/scan/status?run_id=" + run_id)
                    if result["status"] != "running":
                        assert result["status"] == "completed", result
                        break
                    time.sleep(.1)
                else:
                    raise RuntimeError("Synthetic scan timeout.")
                status, content = request("/api/export")
                assert status == 200
                workbook = load_workbook(io.BytesIO(content))
                try:
                    assert workbook.active.max_row > 1
                finally:
                    workbook.close()
            finally:
                if process.poll() is None:
                    if os.name == "nt":
                        try:
                            process.send_signal(signal.CTRL_BREAK_EVENT)
                            process.wait(timeout=10)
                        except (OSError, subprocess.TimeoutExpired):
                            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                           capture_output=True, check=False)
                            process.wait(timeout=10)
                    else:
                        os.killpg(process.pid, signal.SIGTERM)
                        process.wait(timeout=10)
        with socket.socket() as sock:
            assert sock.connect_ex(("127.0.0.1", port)) != 0, "Demo still listening after shutdown"
        print("PASS: loopback subprocess startup, liveness, readiness, synthetic scan, XLSX, shutdown")


if __name__ == "__main__":
    main()
