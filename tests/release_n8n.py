"""Isolated n8n subprocess helpers for the release acceptance check."""

from contextlib import contextmanager
from datetime import datetime, timedelta
from email import policy
from email.parser import BytesParser
import json
import os
from pathlib import Path
import socket
from socketserver import StreamRequestHandler, TCPServer
import subprocess
from threading import Thread
import time
from urllib.error import URLError
from urllib.request import urlopen
from zoneinfo import ZoneInfo


WORKFLOW = Path(__file__).resolve().parents[1] / "workflows/jobinja-daily-scan.json"


class LocalN8n:
    def __init__(self, binary: str, root: Path, url: str, token: str) -> None:
        self.binary = str(Path(binary).resolve())
        self.root = root
        self.root.mkdir()
        self.workflow = json.loads(WORKFLOW.read_text(encoding="utf-8"))
        self.workflow["id"] = "releaseAudit0001"
        self.header = {"id": "releaseAuditAuth", "name": "Synthetic release audit"}
        self.credentials = [self.header | {
            "type": "httpHeaderAuth",
            "data": {"name": "Authorization", "value": f"Bearer {token}"},
        }]
        self.nodes = {node["name"]: node for node in self.workflow["nodes"]}
        self.set_url(url)
        wait = self.nodes["Wait Before Poll"]["parameters"]
        self.stock_wait = wait["amount"]
        wait["amount"] = 1
        for name in ("Start Scan", "Read Scan Status"):
            self.nodes[name]["credentials"] = {"httpHeaderAuth": self.header}
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            broker_port = sock.getsockname()[1]
        # Exercise only the isolated test runner and never inherit a deployment's DB or queue.
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("N8N_", "DB_", "QUEUE_", "EXECUTIONS_"))} | {
            "DB_TYPE": "sqlite", "EXECUTIONS_MODE": "regular",
            "N8N_USER_FOLDER": str(root), "N8N_RUNNERS_BROKER_PORT": str(broker_port),
            "N8N_DIAGNOSTICS_ENABLED": "false", "N8N_VERSION_NOTIFICATIONS_ENABLED": "false",
            "N8N_TEMPLATES_ENABLED": "false", "N8N_LOG_LEVEL": "error",
            "N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS": "true",
        }

    def set_url(self, url: str) -> None:
        self.nodes["Settings"]["parameters"]["assignments"]["assignments"][0]["value"] = url

    def _invoke(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [self.binary, *args], env=self.env, text=True, capture_output=True, timeout=90,
        )

    def install(self) -> None:
        credentials = self.root / "credentials.json"
        workflow = self.root / "workflow.json"
        credentials.write_text(json.dumps(self.credentials), encoding="utf-8")
        credentials.chmod(0o600)
        workflow.write_text(json.dumps(self.workflow), encoding="utf-8")
        try:
            self._invoke("import:credentials", f"--input={credentials}").check_returncode()
            self._invoke("import:workflow", f"--input={workflow}").check_returncode()
        finally:
            credentials.unlink(missing_ok=True)
            workflow.unlink(missing_ok=True)

    def execute(self, expected: str) -> subprocess.CompletedProcess:
        result = self._invoke("execute", f"--id={self.workflow['id']}", "--rawOutput")
        if expected == "completed":
            result.check_returncode()
        else:
            assert result.returncode != 0
            assert f"JobInja scan: {expected}" in result.stdout + result.stderr, result.stdout + result.stderr
        return result

    def verify_schedule(self) -> None:
        schedule = self.nodes["Daily at 09:00 Tehran"]["parameters"]["rule"]["interval"][0]
        timezone = self.workflow["settings"]["timezone"]
        assert timezone == "Asia/Tehran" and not self.workflow["active"]
        script = """
const { createRequire } = require('node:module');
const assert = require('node:assert/strict');
const fromN8n = createRequire(process.argv[1]);
const { CronTime } = fromN8n('cron');
const next = new CronTime(process.argv[2], process.argv[3])
  .getNextDateFrom(new Date('2026-12-06T05:29:00Z'), process.argv[3]);
assert.equal(next.toUTC().toISO(), '2026-12-06T05:30:00.000Z');
"""
        subprocess.run(
            ["node", "-e", script, str(Path(self.binary).parents[1] / "package.json"),
             schedule["expression"], timezone],
            check=True, timeout=10,
        )

    @contextmanager
    def scheduled_run(self):
        """Publish a temporary workflow copy and fire a near-term synthetic schedule."""
        self.verify_schedule()
        target = datetime.now(ZoneInfo(self.workflow["settings"]["timezone"])) + timedelta(seconds=35)
        schedule = self.nodes["Daily at 09:00 Tehran"]["parameters"]["rule"]["interval"][0]
        schedule["expression"] = f"{target.second} {target.minute} {target.hour} * * *"
        self.nodes["Wait Before Poll"]["parameters"]["amount"] = self.stock_wait
        self.install()
        self._invoke("publish:workflow", f"--id={self.workflow['id']}").check_returncode()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.env.update(N8N_HOST="127.0.0.1", N8N_LISTEN_ADDRESS="127.0.0.1", N8N_PORT=str(port))
        log = self.root / "server.log"
        with log.open("w", encoding="utf-8") as stream:
            server = subprocess.Popen([self.binary, "start"], env=self.env,
                                      stdout=stream, stderr=subprocess.STDOUT)
            try:
                while datetime.now(target.tzinfo) < target:
                    if server.poll() is not None:
                        break
                    try:
                        with urlopen(f"http://127.0.0.1:{port}/healthz/readiness", timeout=1):
                            break
                    except URLError:
                        time.sleep(0.25)
                else:
                    raise RuntimeError("The local n8n server missed the synthetic schedule.")
                if server.poll() is not None:
                    raise RuntimeError("The local n8n server exited before the scheduled run.")
                yield target
            except Exception:
                print(log.read_text(encoding="utf-8", errors="replace")[-4000:])
                raise
            finally:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=5)

    def configure_smtp(self, port: int) -> None:
        credential = {"id": "releaseAuditSmtp", "name": "Synthetic loopback SMTP"}
        self.credentials.append(credential | {"type": "smtp", "data": {
            "host": "127.0.0.1", "port": port, "secure": False, "disableStartTls": True,
        }})
        node = self.nodes["Notify HR via SMTP"]
        node["disabled"] = False
        node["credentials"] = {"smtp": credential}
        node["parameters"].update(fromEmail="robot@example.test", toEmail="hr@example.test")


@contextmanager
def smtp_sink():
    """Accept test messages on loopback and retain them in memory."""
    messages = []

    class Sink(StreamRequestHandler):
        def handle(self):
            self.wfile.write(b"220 loopback ready\r\n")
            while line := self.rfile.readline():
                command = line.split()[0].upper()
                if command == b"DATA":
                    self.wfile.write(b"354 end with dot\r\n")
                    lines = []
                    while (body := self.rfile.readline()) not in (b".\r\n", b""):
                        lines.append(body)
                    messages.append(BytesParser(policy=policy.default).parsebytes(b"".join(lines)))
                elif command == b"QUIT":
                    self.wfile.write(b"221 bye\r\n")
                    return
                self.wfile.write(b"250 OK\r\n")

    with TCPServer(("127.0.0.1", 0), Sink) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server.server_address[1], messages
        finally:
            server.shutdown()
            thread.join()
