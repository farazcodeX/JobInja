import json
from pathlib import Path
from uuid import UUID


WORKFLOW = Path(__file__).resolve().parents[1] / "workflows" / "jobinja-daily-scan.json"


def test_workflow_import_defaults_and_credentials():
    workflow = json.loads(WORKFLOW.read_text(encoding="utf-8"))
    nodes = {node["name"]: node for node in workflow["nodes"]}

    assert workflow["active"] is False
    assert workflow["settings"]["timezone"] == "Asia/Tehran"
    assert "executionTimeout" not in workflow["settings"]
    assert nodes["Settings"]["parameters"]["assignments"]["assignments"][0]["value"] == ""
    assert nodes["Wait Before Poll"]["parameters"]["amount"] >= 65
    assert nodes["Daily at 09:00 Tehran"]["parameters"]["rule"]["interval"] == [
        {"field": "cronExpression", "expression": "0 9 * * *"}
    ]
    node_ids = {UUID(node["id"]) for node in nodes.values()}
    assert len(node_ids) == len(workflow["nodes"])
    assert all(node_id.version == 4 for node_id in node_ids)
    assert all("credentials" not in node for node in nodes.values())
    assert nodes["Notify HR via SMTP"]["disabled"] is True

    for name in ("Start Scan", "Read Scan Status"):
        params = nodes[name]["parameters"]
        assert params["genericAuthType"] == "httpHeaderAuth"
        assert not params["options"]["redirect"]["redirect"]["followRedirects"]


def test_workflow_wires_run_tracking_and_terminal_outcomes():
    workflow = json.loads(WORKFLOW.read_text(encoding="utf-8"))
    nodes = {node["name"]: node for node in workflow["nodes"]}
    connections = workflow["connections"]

    def targets(name):
        return [[edge["node"] for edge in output] for output in connections[name]["main"]]

    assert targets("Daily at 09:00 Tehran") == targets("Manual Test") == [["Settings"]]
    assert targets("Has Run ID") == [["Wait Before Poll"], ["Outcome"]]
    assert targets("Keep Polling") == [["Wait Before Poll"], ["Outcome"]]
    assert targets("Outcome") == [["Notify HR via SMTP"]]
    assert targets("Notify HR via SMTP") == [["Completed"]]
    assert targets("Completed") == [[], ["Flag Scan Outcome"]]
    condition = nodes["Keep Polling"]["parameters"]["conditions"]["conditions"][0]["leftValue"]
    assert "$runIndex < 59" in condition and "429" in condition
    assert "$json.body?.run_id" in condition
    params = nodes["Read Scan Status"]["parameters"]["queryParameters"]["parameters"]
    assert params == [{"name": "run_id", "value": "={{ $('Start Scan').first().json.body.run_id }}"}]


def test_outcome_has_execution_evidence_without_returning_scan_payload():
    workflow = json.loads(WORKFLOW.read_text(encoding="utf-8"))
    outcome = next(node for node in workflow["nodes"] if node["name"] == "Outcome")
    fields = {a["name"]: a["value"] for a in outcome["parameters"]["assignments"]["assignments"]}
    assert "$execution.id" in fields["executionId"]
    assert "started_at" in fields["startedAt"]
    assert "finished_at" in fields["finishedAt"]
    assert set(fields) == {"runId", "executionId", "startedAt", "finishedAt",
                           "status", "httpStatus", "applicationsWithIssues", "reasonCode", "action"}
    assert all(state in fields["status"] for state in
               ("partial", "verification_required", "failed", "poll_timeout", "status_unconfirmed"))
    assert "authorized browser" in fields["action"]
