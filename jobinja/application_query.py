"""Deterministic application filtering/sort helpers shared by API and tests."""

from datetime import UTC, datetime
from collections.abc import Sequence

from jobinja.storage import ApplicationRecord


SORT_ORDERS = frozenset({"date_asc", "date_desc", "score_asc", "score_desc"})


def sort_application_records(
    records: Sequence[ApplicationRecord], order: str
) -> tuple[ApplicationRecord, ...]:
    """Sort records stably, keeping missing dates/scores after populated values."""
    if order not in SORT_ORDERS:
        raise ValueError("Unsupported application sort order.")

    if order in {"score_asc", "score_desc"}:
        scored = [record for record in records if record.current_evaluation is not None]
        unscored = [record for record in records if record.current_evaluation is None]
        scored.sort(
            key=lambda record: record.current_evaluation.score,
            reverse=order == "score_desc",
        )
        return tuple(scored + unscored)

    dated = [record for record in records if record.application.applied_at is not None]
    undated = [record for record in records if record.application.applied_at is None]

    def normalized_applied_at(record: ApplicationRecord) -> datetime:
        value = record.application.applied_at
        assert value is not None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    dated.sort(key=normalized_applied_at, reverse=order == "date_desc")
    return tuple(dated + undated)
