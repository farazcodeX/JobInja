"""Read-time validation for persisted official evaluation results."""

from jobinja.evaluation import JobRubric, RubricApproval, rubric_approval_reason
from jobinja.storage import ApplicationRecord


def saved_evaluation_block_reason(
    record: ApplicationRecord,
    *,
    rubrics: dict[str, JobRubric],
    approvals: dict[tuple[str, str, str, str, str, str], RubricApproval],
    active_provider: str | None,
    active_model: str | None,
    active_employer_id: str | None = None,
    approval_registry_error: bool = False,
) -> str | None:
    """Return a blocking reason unless the saved result matches current HR authorization."""
    evaluation = record.evaluation
    if evaluation is None:
        return record.evaluation_blocked_reason
    if record.migration_conflict:
        return "The application has a migration conflict; its evaluation requires manual review."

    if not active_employer_id:
        return "The active employer identity is unavailable; the saved evaluation is blocked."
    if record.application.employer_id != active_employer_id:
        return "The saved evaluation belongs to a different employer account."
    rubric = rubrics.get(record.application.job_id)
    if rubric is None:
        return "The current posting rubric is unavailable; the saved evaluation is not currently approved."
    if (
        evaluation.job_id != record.application.job_id
        or evaluation.rubric_version != rubric.version
        or evaluation.rubric_fingerprint != rubric.fingerprint
        or evaluation.application_key != record.application.key
    ):
        return "The saved evaluation does not match the current posting, rubric fingerprint, or application identity."
    if evaluation.provider != active_provider or evaluation.model != active_model:
        return "The saved evaluation provider/model is no longer the active approved configuration."
    if approval_registry_error:
        return "The HR approval registry is unavailable or invalid; the saved evaluation is blocked."
    return rubric_approval_reason(
        (rubric,), employer_id=active_employer_id,
        provider=evaluation.provider, model=evaluation.model, approvals=approvals,
    )
