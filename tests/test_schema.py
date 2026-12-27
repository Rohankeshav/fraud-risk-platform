"""Schema rules that later milestones will rely on."""

import pytest
from pydantic import ValidationError

from fraud_risk.schema import PCA_COMPONENT_COUNT, StreamEvent, TransactionRow


def _components(first: float = 0.0) -> tuple[float, ...]:
    return (first, *([0.0] * (PCA_COMPONENT_COUNT - 1)))


def test_transaction_row_accepts_a_complete_record() -> None:
    row = TransactionRow(
        source_row=0,
        time_seconds=0,
        components=_components(1.5),
        amount=0,
        class_label=1,
    )
    assert row.components[0] == 1.5
    assert len(row.components) == PCA_COMPONENT_COUNT


def test_transaction_row_rejects_the_wrong_component_count() -> None:
    with pytest.raises(ValidationError, match="28"):
        TransactionRow(
            source_row=0,
            time_seconds=1,
            components=(0.0,) * (PCA_COMPONENT_COUNT - 1),
            amount=1,
            class_label=0,
        )


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("amount", -0.01),
        ("time_seconds", -1),
        ("source_row", -1),
        ("class_label", 2),
    ],
)
def test_transaction_row_rejects_out_of_range_fields(field_name: str, value: float) -> None:
    payload = {
        "source_row": 0,
        "time_seconds": 0,
        "components": _components(),
        "amount": 1,
        "class_label": 0,
        field_name: value,
    }
    with pytest.raises(ValidationError):
        TransactionRow(**payload)


def test_transaction_row_rejects_unknown_fields_and_is_frozen() -> None:
    with pytest.raises(ValidationError, match="merchant"):
        TransactionRow(
            source_row=0,
            time_seconds=0,
            components=_components(),
            amount=1,
            class_label=0,
            merchant="should-not-exist",  # type: ignore[call-arg]
        )
    row = TransactionRow(
        source_row=0,
        time_seconds=0,
        components=_components(),
        amount=1,
        class_label=0,
    )
    with pytest.raises(ValidationError):
        row.amount = 2  # type: ignore[misc]


def test_stream_event_round_trip_keeps_the_label_separate_from_features() -> None:
    event = StreamEvent(
        event_id="evt-1",
        tenant_id="tenant-north",
        source_row=3,
        time_seconds=10,
        components=_components(4),
        amount=12.5,
        class_label=1,
        is_duplicate=True,
        is_drifted=True,
        drift_note="V1+5; Amount+5",
    )
    restored = StreamEvent.model_validate_json(event.model_dump_json())
    assert restored == event
    assert "class_label" in event.model_dump()
    assert "Class" not in event.model_dump()
