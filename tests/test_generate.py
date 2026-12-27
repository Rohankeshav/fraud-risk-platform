"""Seeded replay: order, tenant ids, event ids, retries, and drift."""

import json
from pathlib import Path

import pytest

from fraud_risk.dataset import read_creditcard_csv, transactions_from_frame
from fraud_risk.generate import (
    DEFAULT_TENANTS,
    event_id_for_source_row,
    iter_events,
    main,
)
from fraud_risk.schema import StreamEvent

FIXTURE_CSV = Path(__file__).parent / "fixtures" / "creditcard_tiny.csv"


def _rows():
    return transactions_from_frame(read_creditcard_csv(FIXTURE_CSV))


def _events(**kwargs) -> list[StreamEvent]:
    return list(iter_events(_rows(), **kwargs))


def test_stream_is_sorted_by_time_then_source_row() -> None:
    events = _events()
    assert [event.source_row for event in events] == [1, 2, 3, 0]
    assert [event.time_seconds for event in events] == [0, 5, 5, 10]
    assert all(not event.is_duplicate for event in events)
    assert all(not event.is_drifted for event in events)


def test_tenant_and_event_id_depend_on_the_source_row_not_the_seed() -> None:
    first = _events(seed=1)
    second = _events(seed=2, tenant_ids=("alpha", "beta"))
    assert [event.tenant_id for event in first] == [
        "tenant-south",
        "tenant-east",
        "tenant-north",
        "tenant-north",
    ]
    # source_row 1 -> beta (1 % 2), 2 -> alpha, 3 -> beta, 0 -> alpha
    assert [event.tenant_id for event in second] == ["beta", "alpha", "beta", "alpha"]
    for event in first:
        assert event.event_id == event_id_for_source_row(event.source_row)
    assert first[0].event_id == second[0].event_id
    assert event_id_for_source_row(1) != event_id_for_source_row(2)


def _duplicate_mask(seed: int) -> tuple[bool, ...]:
    return tuple(event.is_duplicate for event in _events(seed=seed, duplicate_rate=0.5))


def test_same_seed_repeats_the_same_retries_and_another_seed_can_differ() -> None:
    assert [event.model_dump() for event in _events(seed=42, duplicate_rate=0.5)] == [
        event.model_dump() for event in _events(seed=42, duplicate_rate=0.5)
    ]
    assert _duplicate_mask(42) != _duplicate_mask(7)


def test_every_row_can_be_retried_with_the_same_id_and_payload() -> None:
    events = _events(duplicate_rate=1, seed=99)
    assert len(events) == 8
    for original, retry in zip(events[0::2], events[1::2], strict=True):
        assert original.is_duplicate is False
        assert retry.is_duplicate is True
        assert retry.event_id == original.event_id
        assert retry.model_dump(exclude={"is_duplicate"}) == original.model_dump(
            exclude={"is_duplicate"}
        )


def test_drift_starts_at_the_fraction_and_does_not_change_the_label_or_id() -> None:
    plain = _events(drift_after_fraction=1)
    drifted = _events(drift_after_fraction=0.5, drift_shift=5)
    assert [event.is_drifted for event in plain] == [False, False, False, False]
    assert [event.is_drifted for event in drifted] == [False, False, True, True]
    assert [event.source_row for event in drifted if event.is_drifted] == [3, 0]
    for before, after in zip(plain, drifted, strict=True):
        assert after.event_id == before.event_id
        assert after.class_label == before.class_label
        assert after.tenant_id == before.tenant_id
        if after.is_drifted:
            assert after.components[0] == pytest.approx(before.components[0] + 5)
            assert after.amount == pytest.approx(before.amount + 5)
            assert after.components[1:] == before.components[1:]
            assert after.drift_note == "V1+5; Amount+5"
        else:
            assert after.components == before.components
            assert after.amount == before.amount
            assert after.drift_note is None


def test_drift_fraction_zero_shifts_every_row_and_retries_repeat_the_shift() -> None:
    plain = {event.source_row: event for event in _events()}
    events = _events(drift_after_fraction=0, duplicate_rate=1, drift_shift=2)
    assert all(event.is_drifted and event.drift_note == "V1+2; Amount+2" for event in events)
    for event in events:
        original = plain[event.source_row]
        assert event.components[0] == pytest.approx(original.components[0] + 2)
        assert event.amount == pytest.approx(original.amount + 2)
        assert event.class_label == original.class_label
    assert events[1].is_duplicate
    assert events[1].event_id == events[0].event_id
    assert events[1].amount == events[0].amount


def test_limit_keeps_the_earliest_rows_after_the_time_sort() -> None:
    events = _events(limit=2)
    assert [event.source_row for event in events] == [1, 2]
    assert _events(limit=0) == []


@pytest.mark.parametrize(
    "kwargs",
    [
        {"duplicate_rate": 1.1},
        {"duplicate_rate": -0.1},
        {"drift_after_fraction": 1.1},
        {"drift_shift": -1},
        {"limit": -1},
        {"tenant_ids": ()},
        {"tenant_ids": ("same", "same")},
        {"tenant_ids": ("has space",)},
        {"seed": True},
    ],
)
def test_invalid_generator_arguments_raise(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        _events(**kwargs)


def test_default_tenants_are_the_documented_synthetic_ids() -> None:
    assert DEFAULT_TENANTS == ("tenant-north", "tenant-south", "tenant-east")


def test_generate_cli_writes_ndjson_and_a_stderr_count(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "events.ndjson"
    main(
        [
            "--data",
            str(FIXTURE_CSV),
            "--limit",
            "2",
            "--duplicate-rate",
            "1",
            "--output",
            str(output),
        ]
    )
    lines = output.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4
    first = json.loads(lines[0])
    second = json.loads(lines[1])
    assert first["event_id"] == second["event_id"]
    assert second["is_duplicate"] is True
    assert "events=4 unique=2 duplicates=2 drifted=0 seed=42" in capsys.readouterr().err
