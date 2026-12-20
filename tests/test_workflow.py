from __future__ import annotations

import json

import pytest

from jobinja.storage import InvalidStore, JsonWorkflowStore, ReviewStage


APPLICATION_ID = "a" * 64


def test_workflow_stage_is_persisted_independently_of_application_processing(tmp_path):
    path = tmp_path / "workflow.json"
    store = JsonWorkflowStore(path)

    initial = store.get(APPLICATION_ID)
    assert initial.stage is ReviewStage.NEW
    assert initial.updated_at is None

    updated = store.update(APPLICATION_ID, ReviewStage.SHORTLISTED, "برای مصاحبه فنی")
    assert updated.stage is ReviewStage.SHORTLISTED
    assert updated.updated_at is not None
    assert updated.note == "برای مصاحبه فنی"

    reopened = JsonWorkflowStore(path)
    assert reopened.get(APPLICATION_ID) == updated
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 1
    assert document["entries"][APPLICATION_ID]["stage"] == "shortlisted"


def test_workflow_updates_are_validated_and_do_not_accept_arbitrary_ids(tmp_path):
    store = JsonWorkflowStore(tmp_path / "workflow.json")
    with pytest.raises(ValueError, match="identifier"):
        store.update("../applications.json", "shortlisted")
    with pytest.raises(ValueError, match="stage"):
        store.update(APPLICATION_ID, "invented")
    with pytest.raises(ValueError, match="500"):
        store.update(APPLICATION_ID, "reviewing", "x" * 501)
    with pytest.raises(ValueError, match="text"):
        store.update(APPLICATION_ID, "reviewing", 123)
    assert store.entries() == {}


def test_workflow_store_rejects_redirected_files(tmp_path):
    target = tmp_path / "outside.json"
    target.write_text('{"version":1,"entries":{}}', encoding="utf-8")
    path = tmp_path / "workflow.json"
    try:
        path.symlink_to(target)
    except OSError:
        pytest.skip("Symlink creation is unavailable on this platform.")
    with pytest.raises(InvalidStore, match="redirected"):
        JsonWorkflowStore(path).entries()


def test_workflow_store_rejects_invalid_schema_and_noncanonical_keys(tmp_path):
    path = tmp_path / "workflow.json"
    path.write_text('{"version":1,"entries":{"../../outside":{"stage":"new"}}}', encoding="utf-8")
    with pytest.raises(InvalidStore, match="invalid schema"):
        JsonWorkflowStore(path).entries()
