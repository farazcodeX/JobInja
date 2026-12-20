from jobinja.evaluation import (
    Criterion, CriterionResult, EvaluationResult, JobRubric, RubricApproval,
)
from jobinja.evaluation_access import saved_evaluation_block_reason
from jobinja.storage import Application, ApplicationRecord, Checkpoint


def fixture_record(*, provider="openai", model="approved-model", application_key=None):
    rubric = JobRubric(
        job_id="job-1", version="rubric-1", description="Synthetic role",
        criteria=(Criterion(id="python", requirement="Python experience", weight=100),),
    )
    application = Application(
        source="jobinja", employer_id="employer-1", job_id="job-1",
        application_id="application-1", candidate_name="Synthetic Candidate",
        job_title="Synthetic role", job_description="Synthetic role",
    )
    evaluation = EvaluationResult(
        job_id="job-1", rubric_version="rubric-1",
        rubric_fingerprint=rubric.fingerprint,
        application_key=application.key if application_key is None else application_key,
        provider=provider, model=model,
        summary_fa="خلاصه ساختگی رزومه است. این متن فقط برای آزمون است.",
        score_reason_fa="شواهد ساختگی با معیار شغلی مطابقت دارد.",
        score=100, evidence_coverage=100, missing_criterion_ids=(),
        criteria=(CriterionResult(
            criterion_id="python", status="met", evidence="Python experience",
            requirement="Python experience", points=100,
        ),),
    )
    record = ApplicationRecord(
        application=application, checkpoint=Checkpoint.EVALUATED,
        resume_path="synthetic.pdf", extracted_text="Python experience",
        evaluation=evaluation, evaluation_blocked_reason="A previous temporary block",
    )
    approval = RubricApproval(
        employer_id="employer-1", job_id="job-1", version="rubric-1", fingerprint=rubric.fingerprint,
        provider=provider, model=model, approved_by="Synthetic HR",
        approved_at="2026-01-01T10:00:00Z",
    )
    key=(approval.employer_id,approval.job_id,approval.version,approval.fingerprint,approval.provider,approval.model)
    return record,rubric,{key:approval}


def reason(record,rubric,approvals,*,provider="openai",model="approved-model",registry_error=False):
    return saved_evaluation_block_reason(
        record,rubrics={rubric.job_id:rubric},approvals=approvals,
        active_provider=provider,active_model=model,active_employer_id="employer-1",
        approval_registry_error=registry_error,
    )


def test_current_exact_approval_allows_saved_evaluation_and_clears_old_block():
    record,rubric,approvals=fixture_record()
    assert reason(record,rubric,approvals) is None


def test_expired_and_revoked_approvals_block_saved_evaluation():
    record,rubric,approvals=fixture_record()
    key=next(iter(approvals))
    expired=RubricApproval.model_validate(
        approvals[key].model_dump(mode="json") | {"expires_at":"2026-01-02T10:00:00Z"}
    )
    assert "expired" in reason(record,rubric,{key:expired}).lower()
    revoked=RubricApproval.model_validate(
        approvals[key].model_dump(mode="json") | {"revoked_at":"2026-12-01T10:00:00Z"}
    )
    assert "revoked" in reason(record,rubric,{key:revoked}).lower()


def test_missing_or_invalid_registry_blocks_saved_evaluation():
    record,rubric,_=fixture_record()
    assert "approval" in reason(record,rubric,{}).lower()
    assert "registry" in reason(record,rubric,{},registry_error=True).lower()


def test_provider_and_model_changes_block_saved_evaluation():
    record,rubric,approvals=fixture_record()
    assert "provider/model" in reason(record,rubric,approvals,provider="gemini").lower()
    assert "provider/model" in reason(record,rubric,approvals,model="different-model").lower()


def test_rubric_fingerprint_change_blocks_saved_evaluation():
    record,rubric,approvals=fixture_record()
    changed=rubric.model_copy(update={"description":"Changed synthetic role"})
    assert "fingerprint" in reason(record,changed,approvals).lower()


def test_legacy_evaluation_without_application_key_is_not_authorized():
    record,rubric,approvals=fixture_record(application_key=None)
    # Pydantic fixture defaults to the current key; replace with a legacy record value.
    evaluation=record.evaluation.model_copy(update={"application_key":None})
    legacy=record.model_copy(update={"evaluation":evaluation})
    assert "application identity" in reason(legacy,rubric,approvals).lower()


def test_employer_scope_mismatch_blocks_saved_evaluation():
    record,rubric,approvals=fixture_record()
    result=saved_evaluation_block_reason(
        record,rubrics={rubric.job_id:rubric},approvals=approvals,
        active_provider="openai",active_model="approved-model",
        active_employer_id="another-employer",
    )
    assert "different employer" in result.lower()


def test_missing_active_employer_identity_blocks_saved_evaluation():
    record, rubric, approvals = fixture_record()
    result = saved_evaluation_block_reason(
        record, rubrics={rubric.job_id: rubric}, approvals=approvals,
        active_provider="openai", active_model="approved-model", active_employer_id=None,
    )
    assert "employer identity" in result.lower()


def test_approval_registry_from_another_employer_cannot_authorize_saved_evaluation():
    record, rubric, approvals = fixture_record()
    approval = next(iter(approvals.values())).model_copy(update={"employer_id": "another-employer"})
    wrong_key = (
        approval.employer_id, approval.job_id, approval.version, approval.fingerprint,
        approval.provider, approval.model,
    )
    result = reason(record, rubric, {wrong_key: approval})
    assert "approval" in result.lower()
