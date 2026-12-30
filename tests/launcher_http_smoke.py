"""Loopback-only subprocess smoke; --windows-launcher exercises start.bat in CI."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import shutil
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
        source = Path(__file__).resolve().parents[1]
        checkout = root / 'JobInja تست محلی'
        # Never use the developer's data, environment, config or browser profile.
        for directory in ('scripts', 'jobinja'):
            shutil.copytree(source / directory, checkout / directory, ignore=shutil.ignore_patterns('__pycache__'))
        for name in ('start.bat','start.sh','requirements.txt','requirements-demo.txt','requirements-browser.txt'):
            shutil.copyfile(source / name, checkout / name)
        if (source / 'wheelhouse').is_dir():
            shutil.copytree(source / 'wheelhouse', checkout / 'wheelhouse')
        command = (['cmd.exe', '/d', '/c', 'start.bat'] if os.name == 'nt' else ['bash', str(checkout/'start.sh')])
        command += ['--port', str(port)]
        env = dict(os.environ, JOBINJA_API_TOKEN='synthetic-launcher-secret', GEMINI_API_KEY='synthetic-launcher-secret')
        env.pop('JOBINJA_BIND_HOST', None)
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
        def exercise(restarting):
            with (root / "server.log").open("wb") as stream:
                process = subprocess.Popen(command, cwd=checkout, env=env, stdout=stream, stderr=subprocess.STDOUT, **options)
                try:
                    deadline = time.monotonic() + 180
                    while time.monotonic() < deadline:
                        if process.poll() is not None:
                            log = (root / "server.log").read_text(encoding="utf-8", errors="replace")
                            # Report only fixed check identifiers, never the child transcript.
                            stages = re.findall(r"^\[(PASS|BLOCKED|WARNING)\] ([a-z_]+):", log, re.M)
                            raise RuntimeError(f"Demo exited before readiness ({process.returncode}), last checks {stages[-3:]}")
                        try:
                            # The worker may answer health before the supervisor reports readiness.
                            # Wait for both before exercising the app or interrupting a fast restart.
                            if (get("/healthz") == {"status": "alive"}
                                    and b"Application ready at" in (root / "server.log").read_bytes()):
                                break
                        except OSError:
                            pass
                        time.sleep(.25)
                    else:
                        raise RuntimeError("Demo startup timeout.")
                    if restarting:
                        assert get("/api/readiness") == {"status": "ready"}
                        assert get("/api/dashboard")["total_applications"] > 0
                    else:
                        duplicate = subprocess.run(command, cwd=checkout, env=env, capture_output=True, timeout=30)
                        assert duplicate.returncode != 0, "Occupied port was accepted"
                        with socket.socket() as other:
                            other.bind(("127.0.0.1", 0))
                            other.listen()
                            other_port=other.getsockname()[1]
                            with socket.socket() as spare:
                                spare.bind(('127.0.0.1', 0))
                                different = spare.getsockname()[1]
                            duplicate = subprocess.run(command[:-1]+[str(different)], cwd=checkout, env=env, capture_output=True, timeout=30)
                            assert duplicate.returncode != 0, "Duplicate checkout launch was accepted"
                            assert b'Another launcher is active' in duplicate.stdout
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
                        if "Owned application stopped." in transcript or sys.exc_info()[0] is not None:
                            break
                        time.sleep(.1)
                    assert "synthetic-launcher-secret" not in transcript
                    if restarting:
                        assert "Installing existing" not in transcript and "Creating local .venv" not in transcript
                    if sys.exc_info()[0] is None:
                        assert "Application ready at" in transcript and "Owned application stopped." in transcript, "Launcher did not confirm owned shutdown"
            with socket.socket() as sock:
                assert sock.connect_ex(("127.0.0.1", port)) != 0, "Demo still listening after shutdown"
        unrelated = subprocess.Popen([sys.executable, '-I', '-c', 'import sys; sys.stdin.read()'],
                                     stdin=subprocess.PIPE, **options)
        try:
            exercise(False)
            exercise(True)
            assert unrelated.poll() is None, 'Unrelated Python process was stopped'
        finally:
            unrelated.stdin.close()
            unrelated.wait(timeout=10)
        print('PASS: same-port restart without reinstall, unrelated process preserved')
        # Exercise the actual PowerShell entry point outside the checkout with no global Python on PATH.
        cfg = checkout / '.venv/pyvenv.cfg'
        stamp = cfg.stat().st_mtime_ns
        if os.name == 'nt':
            shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
            env.pop('PATH', None)
            env['Path'] = str(Path(os.environ['SystemRoot']) / 'System32')
            env['TEST_START_SCRIPT'] = str(checkout / 'start.bat')
            check = [str(shell), '-NoProfile', '-NonInteractive', '-Command',
                     '& $env:TEST_START_SCRIPT --json --port ' + str(port) + '; exit $LASTEXITCODE']
        else:
            check = [*command, '--json']
        result = subprocess.run(check, cwd=root, env=env, capture_output=True, timeout=60)
        assert result.returncode == 0, 'Unicode path or environment reuse failed'
        report = json.loads(result.stdout)
        assert not report['startup_attempted'] and not any(x['blocking'] for x in report['checks'])
        assert cfg.stat().st_mtime_ns == stamp
        assert all('synthetic-launcher-secret' not in p.read_text(encoding='utf-8')
                   for p in (checkout/'data/launcher').glob('*.log'))
        print('PASS: independent cwd, Unicode checkout, environment reuse, JSON, safe logs')
        print("PASS: loopback subprocess startup, liveness, readiness, synthetic scan, XLSX, shutdown")


if __name__ == "__main__":
    main()
