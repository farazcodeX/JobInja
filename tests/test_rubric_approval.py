import json
import os
from pathlib import Path

import pytest
from jobinja.evaluation import (
    Criterion, EvaluationError, JobRubric, NO_PROVIDER_EVALUATION_BLOCK, RubricApproval,
    load_rubric_approvals, rubric_approval_reason,
)


def _rubric(version="2026-12-01"):
    return JobRubric(
        job_id="synthetic-posting",
        version=version,
        description="Build synthetic Python reporting tools.",
        criteria=(Criterion(id="python", requirement="Python reporting", weight=100),),
    )


def _approval(rubric, *, provider="gemini", model="fixture-model"):
    return {
        "employer_id": "synthetic-employer",
        "job_id": rubric.job_id,
        "version": rubric.version,
        "fingerprint": rubric.fingerprint,
        "provider": provider,
        "model": model,
        "approved_by": "Synthetic HR approver",
        "approved_at": "2026-12-01T10:00:00Z",
    }


def test_exact_rubric_fingerprint_provider_and_model_are_required(tmp_path):
    rubric = _rubric()
    registry_path = tmp_path / "approvals.json"
    registry_path.write_text(json.dumps({"schema_version": 2, "approvals": [_approval(rubric)]}),
                             encoding="utf-8")
    if os.name == "posix":
        registry_path.chmod(0o600)
    approvals = load_rubric_approvals(registry_path)
    assert rubric_approval_reason([rubric], employer_id="synthetic-employer", provider="gemini", model="fixture-model",
                                  approvals=approvals) is None
    assert rubric_approval_reason([_rubric("2026-12-02")], employer_id="synthetic-employer", provider="gemini",
                                  model="fixture-model", approvals=approvals)
    assert rubric_approval_reason([rubric], employer_id="synthetic-employer", provider="openai", model="fixture-model",
                                  approvals=approvals)
    assert rubric_approval_reason([rubric], employer_id="synthetic-employer", provider="gemini", model="different-model",
                                  approvals=approvals)
    assert rubric_approval_reason([], employer_id="synthetic-employer", provider="gemini", model="fixture-model",
                                  approvals=approvals)


def test_registry_requires_private_permissions_and_timezone(tmp_path):
    rubric = _rubric()
    path = tmp_path / "approvals.json"
    path.write_text(json.dumps({"schema_version": 2, "approvals": [_approval(rubric)]}), encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o644)
        with pytest.raises(EvaluationError, match="private file permissions"):
            load_rubric_approvals(path)
        path.chmod(0o600)
    row = _approval(rubric)
    row["approved_at"] = "2026-12-01T10:00:00"
    path.write_text(json.dumps({"schema_version": 2, "approvals": [row]}), encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o600)
    with pytest.raises(EvaluationError, match="invalid"):
        load_rubric_approvals(path)


def test_registry_rejects_duplicate_and_missing_approvals(tmp_path):
    rubric = _rubric()
    path = tmp_path / "approvals.json"
    row = _approval(rubric)
    path.write_text(json.dumps({"schema_version": 2, "approvals": [row, row]}), encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o600)
    with pytest.raises(EvaluationError, match="invalid"):
        load_rubric_approvals(path)
    assert load_rubric_approvals(None) == {}
    with pytest.raises(EvaluationError, match="missing"):
        load_rubric_approvals(tmp_path / "missing.json")


def test_manifest_processing_requires_exact_openai_approval(tmp_path):
    from types import SimpleNamespace
    from jobinja.jobinja_export import manifest_evaluation_block

    rubric = _rubric()
    items = (SimpleNamespace(rubric=rubric),)
    assert manifest_evaluation_block(items, "fixture-model", None, employer_id="synthetic-employer")

    registry = tmp_path / "approvals.json"
    registry.write_text(json.dumps({
        "schema_version": 2,
        "approvals": [_approval(rubric, provider="openai", model="fixture-model")],
    }), encoding="utf-8")
    if os.name == "posix":
        registry.chmod(0o600)
    assert manifest_evaluation_block(
        items, "fixture-model", str(registry), employer_id="synthetic-employer",
    ) is None
    assert manifest_evaluation_block(
        items, "changed-model", str(registry), employer_id="synthetic-employer",
    )


def test_approval_is_invalidated_by_job_id_and_rubric_content_changes(tmp_path):
    rubric = _rubric()
    path = tmp_path / "approvals.json"
    path.write_text(json.dumps({"schema_version": 2, "approvals": [_approval(rubric)]}),
                    encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o600)
    approvals = load_rubric_approvals(path)

    changed_job = rubric.model_copy(update={"job_id": "different-posting"})
    changed_description = rubric.model_copy(update={"description": "Different job requirements."})
    changed_criterion = rubric.model_copy(update={
        "criteria": (Criterion(id="python", requirement="Different requirement", weight=100),)
    })
    for changed in (changed_job, changed_description, changed_criterion):
        assert rubric_approval_reason([changed], employer_id="synthetic-employer", provider="gemini", model="fixture-model",
                                      approvals=approvals)


def test_expired_revoked_and_not_yet_effective_approvals_are_blocked():
    from datetime import datetime, timezone

    rubric = _rubric()
    now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    key = ("synthetic-employer", rubric.job_id, rubric.version, rubric.fingerprint, "gemini", "fixture-model")
    base = _approval(rubric)

    expired = RubricApproval.model_validate({
        **base, "expires_at": "2026-12-19T11:59:59Z",
    })
    assert "expired" in rubric_approval_reason(
        [rubric], employer_id="synthetic-employer", provider="gemini", model="fixture-model",
        approvals={key: expired}, now=now,
    )

    revoked = RubricApproval.model_validate({
        **base, "revoked_at": "2026-12-19T11:00:00Z",
    })
    assert "revoked" in rubric_approval_reason(
        [rubric], employer_id="synthetic-employer", provider="gemini", model="fixture-model",
        approvals={key: revoked}, now=now,
    )

    future = RubricApproval.model_validate({
        **base, "approved_at": "2026-12-19T12:00:01Z",
    })
    assert "not yet effective" in rubric_approval_reason(
        [rubric], employer_id="synthetic-employer", provider="gemini", model="fixture-model",
        approvals={key: future}, now=now,
    )


def test_approval_expiry_and_revocation_timestamps_must_be_ordered_and_timezone_aware():
    from pydantic import ValidationError

    base = _approval(_rubric())
    with pytest.raises(ValidationError):
        RubricApproval.model_validate({**base, "expires_at": "2026-12-01T09:00:00Z"})
    with pytest.raises(ValidationError):
        RubricApproval.model_validate({**base, "revoked_at": "2026-11-30T09:00:00Z"})
    with pytest.raises(ValidationError):
        RubricApproval.model_validate({**base, "expires_at": "2026-12-02T09:00:00"})


def test_manifest_import_without_selected_model_blocks_official_evaluation():
    from types import SimpleNamespace
    from jobinja.jobinja_export import manifest_evaluation_block

    rubric = _rubric()
    items = (SimpleNamespace(rubric=rubric),)
    assert manifest_evaluation_block(items, None, None) == NO_PROVIDER_EVALUATION_BLOCK
    assert manifest_evaluation_block(items, "", None) == NO_PROVIDER_EVALUATION_BLOCK


def test_approval_is_scoped_to_the_exact_employer(tmp_path):
    rubric = _rubric()
    registry = tmp_path / "approvals.json"
    registry.write_text(json.dumps({
        "schema_version": 2, "approvals": [_approval(rubric)],
    }), encoding="utf-8")
    if os.name == "posix":
        registry.chmod(0o600)
    approvals = load_rubric_approvals(registry)
    assert rubric_approval_reason(
        [rubric], employer_id="synthetic-employer", provider="gemini",
        model="fixture-model", approvals=approvals,
    ) is None
    assert rubric_approval_reason(
        [rubric], employer_id="another-employer", provider="gemini",
        model="fixture-model", approvals=approvals,
    )
    assert rubric_approval_reason(
        [rubric], employer_id=None, provider="gemini",
        model="fixture-model", approvals=approvals,
    )


def test_legacy_registry_without_employer_scope_is_rejected(tmp_path):
    rubric = _rubric()
    path = tmp_path / "legacy-approvals.json"
    path.write_text(json.dumps({
        "schema_version": 1, "approvals": [_approval(rubric)],
    }), encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o600)
    with pytest.raises(EvaluationError, match="invalid"):
        load_rubric_approvals(path)


def test_registry_rejects_redirected_parent_and_file_paths(tmp_path):
    rubric = _rubric()
    outside = tmp_path / "outside"
    outside.mkdir()
    registry = outside / "approvals.json"
    registry.write_text(json.dumps({
        "schema_version": 2, "approvals": [_approval(rubric)],
    }), encoding="utf-8")
    if os.name == "posix":
        registry.chmod(0o600)
    parent_link = tmp_path / "registry-link"
    file_link = tmp_path / "approvals-link.json"
    try:
        parent_link.symlink_to(outside, target_is_directory=True)
        file_link.symlink_to(registry)
    except OSError:
        pytest.skip("Symlink creation is unavailable on this platform.")
    with pytest.raises(EvaluationError, match="redirected"):
        load_rubric_approvals(parent_link / "approvals.json")
    with pytest.raises(EvaluationError, match="redirected"):
        load_rubric_approvals(file_link)
