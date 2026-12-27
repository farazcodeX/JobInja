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
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        checkout = Path(__file__).resolve().parents[1]
        command = (["cmd.exe", "/c", "start.bat"] if os.name == "nt" else ["bash", "start.sh"])
        command += ["--port", str(port)]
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
            process = subprocess.Popen(command, cwd=checkout, stdout=stream, stderr=subprocess.STDOUT, **options)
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
                duplicate = subprocess.run(command, cwd=checkout, capture_output=True, timeout=30)
                assert duplicate.returncode != 0, "Occupied port was accepted"
                with socket.socket() as other:
                    other.bind(("127.0.0.1", 0))
                    other.listen()
                    other_port=other.getsockname()[1]
                    different = other_port + 1 if other_port < 65535 else other_port - 1
                    duplicate = subprocess.run(command[:-1]+[str(different)], cwd=checkout, capture_output=True, timeout=30)
                    assert duplicate.returncode != 0, "Duplicate checkout launch was accepted"
                    assert other.getsockname()[1] == other_port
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
                    try:
                        if os.name == "nt":
                            process.send_signal(signal.CTRL_BREAK_EVENT)
                        else:
                            os.killpg(process.pid, signal.SIGINT)
                        process.wait(timeout=25)
                    finally:
                        if process.poll() is None:
                            # Safety cleanup of only the smoke-owned process tree; test still fails.
                            if os.name == "nt":
                                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
                            else:
                                os.killpg(process.pid, signal.SIGKILL)
                            process.wait(timeout=10)
                cutoff = time.monotonic() + 15
                while time.monotonic() < cutoff:
                    transcript = (root / "server.log").read_text(encoding="utf-8", errors="replace")
                    if "Owned application stopped." in transcript:
                        break
                    time.sleep(.1)
                assert "Application ready at" in transcript and "Owned application stopped." in transcript, "Launcher did not confirm owned shutdown"
        with socket.socket() as sock:
            assert sock.connect_ex(("127.0.0.1", port)) != 0, "Demo still listening after shutdown"
        print("PASS: loopback subprocess startup, liveness, readiness, synthetic scan, XLSX, shutdown")


if __name__ == "__main__":
    main()
