"""Loading and profiling, using the synthetic fixture and temp files."""

import json
import statistics
from pathlib import Path

import pytest

from fraud_risk.dataset import (
    format_profile,
    main,
    profile_creditcard,
    read_creditcard_csv,
    transactions_from_frame,
)
from fraud_risk.schema import COMPONENT_COLUMNS

FIXTURE_CSV = Path(__file__).parent / "fixtures" / "creditcard_tiny.csv"


def _write_csv(path: Path, body_lines: list[str]) -> None:
    header = ["Time", *COMPONENT_COLUMNS, "Amount", "Class"]
    path.write_text(",".join(header) + "\n" + "\n".join(body_lines) + "\n", encoding="utf-8")


def _line(
    time: float,
    v1: float,
    amount: float,
    label: int,
    *,
    amount_text: str | None = None,
) -> str:
    amount_cell = f"{amount}" if amount_text is None else amount_text
    components = [str(v1)] + ["0"] * (len(COMPONENT_COLUMNS) - 1)
    return ",".join([str(time), *components, amount_cell, str(label)])


def test_fixture_profile_matches_an_independent_calculation() -> None:
    profile = profile_creditcard(FIXTURE_CSV)
    balance = profile.balance
    assert balance.row_count == 4
    assert balance.legitimate_count == 3
    assert balance.fraud_count == 1
    assert balance.fraud_rate == pytest.approx(0.25)
    assert balance.legitimate_per_fraud == pytest.approx(3)

    by_name = {item.name: item for item in profile.feature_ranges}
    assert list(by_name) == ["Time", *COMPONENT_COLUMNS, "Amount"]
    time_values = [10.0, 0.0, 5.0, 5.0]
    amount_values = [10.0, 30.0, 20.0, 0.0]
    v1_values = [1.0, 3.0, 2.0, 0.0]
    assert by_name["Time"].minimum == 0
    assert by_name["Time"].maximum == 10
    assert by_name["Time"].mean == pytest.approx(statistics.fmean(time_values))
    assert by_name["Time"].std == pytest.approx(statistics.stdev(time_values))
    assert by_name["Time"].missing == 0
    assert by_name["Amount"].std == pytest.approx(statistics.stdev(amount_values))
    assert by_name["V1"].std == pytest.approx(statistics.stdev(v1_values))
    assert by_name["V2"].minimum == by_name["V2"].maximum == by_name["V2"].mean == 0
    assert by_name["V2"].std == pytest.approx(0)
    assert "PCA" in format_profile(profile)


def test_transactions_keep_file_order_as_source_row() -> None:
    frame = read_creditcard_csv(FIXTURE_CSV)
    rows = transactions_from_frame(frame)
    assert [row.source_row for row in rows] == [0, 1, 2, 3]
    assert [row.time_seconds for row in rows] == [10, 0, 5, 5]
    assert [row.class_label for row in rows] == [0, 1, 0, 0]
    assert rows[1].amount == 30
    assert rows[1].components[0] == 3


def test_missing_file_explains_how_to_place_the_csv(tmp_path: Path) -> None:
    missing = tmp_path / "creditcard.csv"
    with pytest.raises(FileNotFoundError, match="fraud-risk-download") as caught:
        read_creditcard_csv(missing)
    message = str(caught.value)
    assert "data/creditcard.csv" in message
    assert "Do not commit" in message


def test_unexpected_and_missing_columns_are_named(tmp_path: Path) -> None:
    extra = tmp_path / "extra.csv"
    header = ["Time", *COMPONENT_COLUMNS, "Amount", "Class", "Merchant"]
    extra.write_text(",".join(header) + "\n" + _line(0, 0, 1, 0) + ",shop\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Merchant"):
        read_creditcard_csv(extra)

    missing = tmp_path / "missing.csv"
    header = ["Time", *COMPONENT_COLUMNS, "Amount"]
    missing.write_text(",".join(header) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Class"):
        read_creditcard_csv(missing)


def test_header_only_file_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "empty.csv"
    _write_csv(path, [])
    # _write_csv always writes a trailing newline after the header, and no body.
    # Drop the accidental empty line so pandas sees a header and zero rows.
    path.write_text(path.read_text(encoding="utf-8").strip() + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no data rows"):
        read_creditcard_csv(path)


def test_missing_amount_is_counted_in_the_profile_and_blocks_the_stream(tmp_path: Path) -> None:
    path = tmp_path / "gap.csv"
    _write_csv(path, [_line(0, 1, 0, 0, amount_text=""), _line(1, 2, 4, 1)])
    frame = read_creditcard_csv(path)
    profile = profile_creditcard(path)
    amount = next(item for item in profile.feature_ranges if item.name == "Amount")
    assert amount.missing == 1
    assert amount.count == 1
    assert amount.std is None
    with pytest.raises(ValueError, match="row 0 column Amount is missing"):
        transactions_from_frame(frame)


def test_a_single_complete_row_has_a_null_sample_std(tmp_path: Path) -> None:
    path = tmp_path / "one.csv"
    _write_csv(path, [_line(4, 1, 9, 0)])
    profile = profile_creditcard(path)
    assert profile.balance.fraud_count == 0
    assert profile.balance.legitimate_per_fraud is None
    assert all(item.std is None for item in profile.feature_ranges)


def test_non_binary_label_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "label.csv"
    _write_csv(path, [_line(0, 0, 1, 2)])
    with pytest.raises(ValueError, match="Class must be 0"):
        profile_creditcard(path)


def test_negative_amount_names_the_row(tmp_path: Path) -> None:
    path = tmp_path / "negative.csv"
    _write_csv(path, [_line(1, 0, -5, 0)])
    frame = read_creditcard_csv(path)
    with pytest.raises(ValueError, match="row 0"):
        transactions_from_frame(frame)


def test_profile_cli_json_and_missing_file(capsys: pytest.CaptureFixture[str]) -> None:
    main(["--data", str(FIXTURE_CSV), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["balance"]["fraud_count"] == 1
    assert payload["feature_ranges"][0]["name"] == "Time"

    with pytest.raises(SystemExit) as caught:
        main(["--data", "data/does-not-exist.csv"])
    assert caught.value.code == 1
    assert "fraud-risk-download" in capsys.readouterr().err
