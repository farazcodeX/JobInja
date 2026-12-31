"""Optional genuine loopback n8n acceptance; never connects to Cloud or Railway.

Run with verification dependencies and an independently audited test-only n8n binary:
    PYTHONPATH=. python tests/n8n_portable_runtime.py --n8n /path/to/n8n
The temporary workspace, credentials and all applicants are synthetic.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import sqlite3
import ssl
import subprocess
import tempfile
from threading import Event, Thread
import time

# The synthetic Gemini helper patches time.sleep globally to accelerate retries.
# Preserve the real sleep for process readiness and worker polling.
real_sleep = time.sleep
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, HTTPSHandler, ProxyHandler, Request

from pytest import MonkeyPatch
from flask import jsonify, request
from jobinja import api
from werkzeug.serving import make_server

from jobinja.api import create_app
from jobinja.storage import JsonApplicationStore
from test_download_pipeline import HEADERS, manifest_settings, fake_gemini
from test_n8n_intake import WORKFLOW, payload


def unused_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n8n", required=True, help="Local n8n executable (synthetic-only runtime)")
    args = parser.parse_args()
    binary = str(Path(args.n8n).absolute())
    with tempfile.TemporaryDirectory(prefix="jobinja-n8n-synthetic-") as directory, MonkeyPatch.context() as monkey:
        root = Path(directory)
        state = root / "state"
        state.mkdir()
        # Do not inherit application credentials, proxies, or production settings.
        env = {key: os.environ[key] for key in ("PATH", "SystemRoot", "COMSPEC") if key in os.environ}
        port = unused_port()
        env.update(HOME=str(state), N8N_USER_FOLDER=str(state),
                   N8N_DIAGNOSTICS_ENABLED="false", N8N_VERSION_NOTIFICATIONS_ENABLED="false",
                   N8N_PERSONALIZATION_ENABLED="false", N8N_COMMUNITY_PACKAGES_ENABLED="false",
                   N8N_LISTEN_ADDRESS="127.0.0.1", N8N_HOST="127.0.0.1", N8N_PORT=str(port),
                   N8N_RUNNERS_BROKER_LISTEN_ADDRESS="127.0.0.1",
                   N8N_RUNNERS_BROKER_PORT=str(unused_port()), N8N_SECURE_COOKIE="false",
                   NODE_EXTRA_CA_CERTS=str(root / "tls.crt"))
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                        "-keyout", str(root/"tls.key"), "-out", str(root/"tls.crt")],
                       check=True, capture_output=True, timeout=30)
        logs = root / "cli.log"
        def cli(*command):
            with logs.open("ab") as log:
                subprocess.run([binary, *command], env=env, cwd=root, stdout=log,
                               stderr=subprocess.STDOUT, check=True, timeout=120)
        print("n8n", subprocess.check_output([binary, "--version"], env=env, text=True).strip(), flush=True)
        cli("import:workflow", "--input="+str(WORKFLOW))
        roundtrip = root/"roundtrip.json"
        cli("export:workflow", "--all", "--output="+str(roundtrip))
        original = json.loads(WORKFLOW.read_text(encoding="utf-8"))
        workflow, = json.loads(roundtrip.read_text(encoding="utf-8"))
        for key in ("nodes", "connections", "settings", "active"):
            assert original[key] == workflow[key], key
        print("Import/export: four governed structures identical and inactive", flush=True)

        # The test app can only use synthetic credentials and fixtures, including fake model transport.
        for key in tuple(os.environ):
            if key.startswith("JOBINJA_") or key in ("GEMINI_API_KEY", "OPENAI_API_KEY"):
                monkey.delenv(key, raising=False)
        cfg = manifest_settings(root)
        calls = fake_gemini(monkey)
        app = create_app(cfg)
        fault = {"timeout": False, "worker": False}
        @app.before_request
        def synthetic_timeout():
            if fault["timeout"] and request.method == "POST" and request.path == "/api/employer/intake":
                real_sleep(12)
                return jsonify(error="Synthetic timeout"), 503
        entered, release = Event(), Event()
        collect = api.collect_received_resume
        def held(*args, **kwargs):
            entered.set()
            assert release.wait(30), "Fixture collection hold timed out"
            if fault["worker"]:
                raise RuntimeError("Synthetic worker interruption")
            return collect(*args, **kwargs)
        monkey.setattr(api, "collect_received_resume", held)
        http = make_server("127.0.0.1", 0, app, threaded=True,
                           ssl_context=(str(root/"tls.crt"), str(root/"tls.key")))
        backend = "https://127.0.0.1:"+str(http.server_port)
        for node in workflow["nodes"]:
            if node["name"] == "Authenticated Intake":
                node["credentials"] = {"httpHeaderAuth":{"id":"syntheticIngress","name":"Synthetic incoming"}}
            elif node["name"] in ("Submit Intake", "Read Intake Status"):
                node["credentials"] = {"httpHeaderAuth":{"id":"syntheticBackend","name":"Synthetic backend"}}
            elif node["name"] == "Validate Intake":
                node["parameters"]["jsCode"] = node["parameters"]["jsCode"].replace(
                    'const apiBaseUrl = "";', f'const apiBaseUrl = "{backend}";')
        configured = root/"configured.json"
        configured.write_text(json.dumps(workflow), encoding="utf-8")
        credentials = root/"credentials.json"
        credentials.write_text(json.dumps([
            {"id":"syntheticIngress","name":"Synthetic incoming","type":"httpHeaderAuth",
             "data":{"name":"X-JobInja-Webhook-Token","value":"synthetic-webhook-test-only"}},
            {"id":"syntheticBackend","name":"Synthetic backend","type":"httpHeaderAuth",
             "data":{"name":"Authorization","value":HEADERS["Authorization"]}},
        ]), encoding="utf-8")
        cli("import:credentials", "--input="+str(credentials))
        credentials.unlink()
        cli("import:workflow", "--input="+str(configured))
        cli("publish:workflow", "--id="+workflow["id"])  # disposable local instance only

        opener = build_opener(ProxyHandler({}), HTTPSHandler(
            context=ssl.create_default_context(cafile=str(root/"tls.crt"))))
        def req(url, data=None, headers=None):
            request = Request(url, data=(data if isinstance(data, bytes) else json.dumps(data).encode()) if data is not None else None,
                              headers={"Content-Type":"application/json", **(headers or {})})
            try:
                with opener.open(request, timeout=20) as response:
                    return response.status, json.loads(response.read())
            except HTTPError as error:
                try:
                    return error.code, json.loads(error.read())
                except ValueError:
                    return error.code, {}
        url = f"http://127.0.0.1:{port}/webhook/jobinja-intake-v1"
        auth = {"X-JobInja-Webhook-Token":"synthetic-webhook-test-only"}
        data = payload()
        def expect(label, status, expected):
            assert status in expected, (label, status)
            print(label, status, flush=True)
        def terminal(result):
            assert result["status"] == "accepted"
            rid = result["runId"]
            for _ in range(150):
                status, body = req(backend+"/api/scan/status?run_id="+rid, headers=HEADERS)
                assert status == 200 and body["run_id"] == rid
                if body["status"] != "running":
                    return body
                real_sleep(.15)
            raise AssertionError("Backend terminal state not reached")

        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        with (root/"runtime.log").open("wb") as log:
            process = subprocess.Popen([binary, "start"], cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                last_status = None
                for _ in range(90):
                    assert process.poll() is None, "Runtime exited"
                    try:
                        last_status = req(url, data)[0]
                        if last_status in (401, 403):
                            break
                    except (URLError, TimeoutError) as error:
                        last_status = type(error).__name__
                    real_sleep(1)
                else:
                    diagnostic = (root/"runtime.log").read_text(errors="replace")
                    # No headers, payloads, or errors are printed: only readiness markers.
                    markers = {key: key in diagnostic for key in ("n8n ready on", "Registered runner", "Editor is now accessible", "Error fetching", "Activated workflow")}
                    raise AssertionError(f"Local webhook readiness: {last_status}; {markers}")
                expect("missing auth", req(url, data)[0], (401,403))
                expect("wrong auth", req(url, data, {"X-JobInja-Webhook-Token":"wrong"})[0], (401,403))
                expect("invalid encoding", req(url, data|{"resume_base64":"!!!"}, auth)[0], (400,))
                expect("missing field", req(url, {k:v for k,v in data.items() if k!="job_id"}, auth)[0], (400,))
                expect("posting mismatch", req(url, data|{"job_id":"other"}, auth)[0], (403,))
                expect("malformed JSON (n8n parser)", req(url, b"{", auth)[0], (422,))
                expect("oversized original", req(url, payload(b"x" * (8 * 1024 * 1024 + 1)), auth)[0], (413,))
                expect("malformed original", req(url, payload(b"not a PDF"), auth)[0], (400,))
                status, outcome = req(url, data, auth)
                expect("authorized intake", status, (202,))
                try:
                    assert entered.wait(10)
                    duplicate_status, duplicate = req(url, data, auth)
                    expect("concurrent delivery", duplicate_status, (409,))
                    assert duplicate["status"] == "retry_required" and "runId" not in duplicate
                finally:
                    release.set()
                assert terminal(outcome)["status"] == "completed"
                status, outcome = req(url, data, auth)
                expect("identical redelivery", status, (202,))
                assert terminal(outcome)["status"] == "completed"
                store = JsonApplicationStore(cfg["DATA_DIR"]/"applications.json")
                assert len(store.records()) == len(calls) == 1
                # Exercise a worker failure and retry the same identity without a duplicate call.
                fault["worker"] = True
                status, outcome = req(url, data, auth)
                expect("worker failure receipt", status, (202,))
                assert terminal(outcome)["status"] == "failed"
                fault["worker"] = False
                status, outcome = req(url, data, auth)
                expect("worker recovery receipt", status, (202,))
                assert terminal(outcome)["status"] == "completed"
                assert len(store.records()) == len(calls) == 1
                # Actual HTTP Request node timeout, then a confirmed retry.
                fault["timeout"] = True
                status, timed = req(url, data, auth)
                expect("downstream timeout", status, (503,))
                assert timed["reasonCode"] == "submission_unconfirmed"
                fault["timeout"] = False
                status, outcome = req(url, data, auth)
                expect("transient recovery", status, (202,))
                assert terminal(outcome)["status"] == "completed"
                assert len(store.records()) == len(calls) == 1
                registry = cfg["RUBRIC_APPROVALS"]
                approved = json.loads(registry.read_text())
                for i, (field, invalid) in enumerate((
                    ("fingerprint", "0"*64),
                    ("expires_at", "2026-01-02T10:00:00Z"),
                    ("revoked_at", "2026-01-02T10:00:00Z"),
                ), start=2):
                    obj = json.loads(json.dumps(approved))
                    obj["approvals"][0][field] = invalid
                    registry.write_text(json.dumps(obj))
                    status, outcome = req(url, data|{"application_id":f"a{i}"}, auth)
                    expect(f"blocked approval ({field})", status, (202,))
                    assert terminal(outcome)["reason_code"] == "evaluation_blocked"
                    assert len(store.records()) == i and len(calls) == 1
                # Wait until n8n itself completes the bounded exact-run polling.
                db = state/".n8n"/"database.sqlite"
                for _ in range(90):
                    with sqlite3.connect(db) as connection:
                        counts = dict(connection.execute("select status,count(*) from execution_entity group by status"))
                    if counts == {"error":4,"success":11}:
                        break
                    real_sleep(1)
                else:
                    raise AssertionError(f"Unexpected n8n execution statuses: {counts}")
                http.shutdown()
                http.server_close()
                thread.join(timeout=5)
                status, unavailable = req(url, data, auth)
                expect("downstream unavailable", status, (503,))
                assert unavailable["reasonCode"] == "submission_unconfirmed"
                for _ in range(10):
                    with sqlite3.connect(db) as connection:
                        counts = dict(connection.execute("select status,count(*) from execution_entity group by status"))
                    if counts == {"error":4,"success":12}:
                        break
                    real_sleep(1)
                else:
                    raise AssertionError(f"Unexpected n8n execution statuses: {counts}")
                print("Runtime terminal execution metadata:", counts, flush=True)
                print("Four synthetic records; one synthetic provider call; no real data.", flush=True)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                http.shutdown()
                http.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    main()
