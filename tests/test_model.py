"""Time split, shared features, and a training run on synthetic rows."""

from pathlib import Path

import numpy as np
import pytest

from fraud_risk.features import FEATURE_NAMES, feature_vector
from fraud_risk.model.metrics import choose_threshold, evaluate_scores
from fraud_risk.model.split import time_ordered_split
from fraud_risk.model.train import main, rows_to_matrix, train_from_csv, train_models
from fraud_risk.schema import COMPONENT_COLUMNS, TransactionRow


def _row(
    source_row: int, time_seconds: float, amount: float, label: int, v1: float = 0.0
) -> TransactionRow:
    components = (v1, *([0.0] * (len(COMPONENT_COLUMNS) - 1)))
    return TransactionRow(
        source_row=source_row,
        time_seconds=time_seconds,
        components=components,
        amount=amount,
        class_label=label,
    )


def _synthetic_rows(count: int = 200) -> list[TransactionRow]:
    rows: list[TransactionRow] = []
    for index in range(count):
        fraud = index % 17 == 0
        rows.append(
            _row(
                source_row=index,
                time_seconds=float(index),
                amount=80.0 if fraud else 10.0,
                label=1 if fraud else 0,
                v1=6.0 if fraud else 0.0,
            )
        )
    return rows


def test_feature_vector_excludes_the_label_and_keeps_column_order() -> None:
    vector = feature_vector(time_seconds=3, components=[1.0] * 28, amount=9)
    assert len(vector) == len(FEATURE_NAMES) == 30
    assert vector[0] == 3
    assert vector[-1] == 9
    assert "class_label" not in FEATURE_NAMES


def test_split_keeps_later_times_out_of_training() -> None:
    rows = [_row(index, float(index), 1, 0) for index in range(10)]
    # Shuffle the input. The split must sort by time before cutting.
    shuffled = list(reversed(rows))
    train, validation, test = time_ordered_split(shuffled)
    assert [row.time_seconds for row in train] == [0, 1, 2, 3, 4, 5]
    assert [row.time_seconds for row in validation] == [6, 7]
    assert [row.time_seconds for row in test] == [8, 9]
    assert max(row.time_seconds for row in train) < min(row.time_seconds for row in test)


def test_threshold_is_chosen_from_validation_scores() -> None:
    labels = np.asarray([0, 0, 1, 1])
    scores = np.asarray([0.1, 0.2, 0.8, 0.9])
    threshold = choose_threshold(labels, scores)
    metrics = evaluate_scores(labels, scores, threshold)
    assert metrics.recall == 1
    assert metrics.precision == 1


def test_training_on_synthetic_rows_writes_a_model_card(tmp_path: Path) -> None:
    data_path = tmp_path / "synthetic.csv"
    _write_synthetic_csv(data_path, _synthetic_rows())
    artifact_dir = tmp_path / "artifacts"
    result = train_from_csv(data_path, artifact_dir)
    assert result["chosen_name"] in {"rules", "logistic_regression", "hist_gradient_boosting"}
    card = (artifact_dir / "model_card.md").read_text(encoding="utf-8")
    assert "anonymized" in card
    assert (artifact_dir / "model.joblib").is_file()
    split = result["split"]
    assert isinstance(split, dict)
    assert split["train_time_max"] <= split["test_time_min"]


def test_rules_and_models_see_the_same_feature_width() -> None:
    matrix, labels = rows_to_matrix(_synthetic_rows(30))
    assert matrix.shape == (30, len(FEATURE_NAMES))
    assert set(labels.tolist()) <= {0, 1}
    result = train_models(_synthetic_rows(50))
    assert result["feature_names"] == list(FEATURE_NAMES)


def test_train_cli_missing_file_exits_1(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        main(["--data", "data/does-not-exist.csv"])
    assert caught.value.code == 1
    assert "fraud-risk-download" in capsys.readouterr().err


def _write_synthetic_csv(path: Path, rows: list[TransactionRow]) -> None:
    header = ["Time", *COMPONENT_COLUMNS, "Amount", "Class"]
    lines = [",".join(header)]
    for row in rows:
        values = [
            str(row.time_seconds),
            *[str(value) for value in row.components],
            str(row.amount),
            str(row.class_label),
        ]
        lines.append(",".join(values))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
