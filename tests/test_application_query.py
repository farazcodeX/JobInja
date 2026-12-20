from datetime import datetime

import pytest

from jobinja.application_query import sort_application_records
from jobinja.storage import Application, ApplicationRecord


def _record(application_id, candidate_name, applied_at):
    return ApplicationRecord(application=Application(
        source="fixture",
        job_id="synthetic-job",
        application_id=application_id,
        candidate_name=candidate_name,
        job_title="Synthetic role",
        job_description="Synthetic description",
        applied_at=datetime.fromisoformat(applied_at) if applied_at else None,
    ))


def test_date_sort_orders_newest_and_oldest_with_undated_last():
    records = (
        _record("older", "Older", "2026-01-01T10:00:00+00:00"),
        _record("undated", "Undated", None),
        _record("newer", "Newer", "2026-02-01T10:00:00+03:30"),
    )
    newest = sort_application_records(records, "date_desc")
    oldest = sort_application_records(records, "date_asc")
    assert [row.application.candidate_name for row in newest] == ["Newer", "Older", "Undated"]
    assert [row.application.candidate_name for row in oldest] == ["Older", "Newer", "Undated"]


def test_date_sort_normalizes_naive_datetimes_as_utc():
    records = (
        _record("aware", "Aware", "2026-01-01T09:00:00+00:00"),
        _record("naive", "Naive", "2026-01-01T10:00:00"),
    )
    result = sort_application_records(records, "date_desc")
    assert [row.application.candidate_name for row in result] == ["Naive", "Aware"]


def test_application_sort_rejects_unknown_order():
    with pytest.raises(ValueError, match="Unsupported"):
        sort_application_records((), "candidate_name")
