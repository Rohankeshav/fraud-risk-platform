"""Train the rules baseline, logistic regression, and a tree model.

The split is by time. The threshold for each learned model is chosen on the
validation slice. Test metrics are computed after that choice and are not
used to pick the threshold. The saved artifact is the logistic model or the
tree, whichever has the higher validation PR-AUC. The rules baseline is
reported beside them and is not the saved scorer unless both learned models
fail to beat it on that same validation PR-AUC.
"""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from fraud_risk.dataset import DEFAULT_DATASET_PATH, read_creditcard_csv, transactions_from_frame
from fraud_risk.features import FEATURE_NAMES, feature_vector
from fraud_risk.model.metrics import SplitMetrics, choose_threshold, evaluate_scores
from fraud_risk.model.rules import fit_rules
from fraud_risk.model.split import time_ordered_split
from fraud_risk.schema import TransactionRow

DEFAULT_ARTIFACT_DIR = Path("artifacts")


def rows_to_matrix(rows: list[TransactionRow]) -> tuple[np.ndarray, np.ndarray]:
    features = [
        feature_vector(
            time_seconds=row.time_seconds,
            components=row.components,
            amount=row.amount,
        )
        for row in rows
    ]
    labels = [row.class_label for row in rows]
    return np.asarray(features, dtype=float), np.asarray(labels, dtype=int)


def train_models(rows: list[TransactionRow]) -> dict[str, object]:
    """Fit all three approaches and return metrics plus the chosen artifact."""
    train_rows, validation_rows, test_rows = time_ordered_split(rows)
    train_x, train_y = rows_to_matrix(train_rows)
    validation_x, validation_y = rows_to_matrix(validation_rows)
    test_x, test_y = rows_to_matrix(test_rows)

    rules = fit_rules(train_x)
    rules_validation = evaluate_scores(validation_y, rules.score_many(validation_x), 0.5)
    rules_test = evaluate_scores(test_y, rules.score_many(test_x), 0.5)

    logistic = Pipeline(
        [
            ("scale", StandardScaler()),
            (
                "model",
                LogisticRegression(
                    class_weight="balanced",
                    max_iter=500,
                    solver="lbfgs",
                ),
            ),
        ]
    )
    logistic.fit(train_x, train_y)
    tree = HistGradientBoostingClassifier(
        max_depth=3,
        learning_rate=0.1,
        max_iter=100,
        random_state=42,
    )
    tree.fit(train_x, train_y)

    candidates = {
        "logistic_regression": logistic,
        "hist_gradient_boosting": tree,
    }
    learned: dict[str, dict[str, object]] = {}
    for name, model in candidates.items():
        validation_scores = model.predict_proba(validation_x)[:, 1]
        threshold = choose_threshold(validation_y, validation_scores)
        test_scores = model.predict_proba(test_x)[:, 1]
        learned[name] = {
            "threshold": threshold,
            "validation": evaluate_scores(validation_y, validation_scores, threshold),
            "test": evaluate_scores(test_y, test_scores, threshold),
            "model": model,
        }

    chosen_name = max(
        learned,
        key=lambda name: learned[name]["validation"].pr_auc,  # type: ignore[union-attr]
    )
    chosen = learned[chosen_name]
    chosen_validation_pr_auc = chosen["validation"].pr_auc  # type: ignore[union-attr]
    if rules_validation.pr_auc > chosen_validation_pr_auc:
        chosen_name = "rules"
        chosen_model: object = rules
        chosen_threshold = 0.5
    else:
        chosen_model = chosen["model"]
        chosen_threshold = float(chosen["threshold"])  # type: ignore[arg-type]

    return {
        "feature_names": list(FEATURE_NAMES),
        "split": {
            "train_rows": len(train_rows),
            "validation_rows": len(validation_rows),
            "test_rows": len(test_rows),
            "train_time_max": train_rows[-1].time_seconds,
            "validation_time_min": validation_rows[0].time_seconds,
            "test_time_min": test_rows[0].time_seconds,
        },
        "rules": {"validation": rules_validation, "test": rules_test, "model": rules},
        "learned": learned,
        "chosen_name": chosen_name,
        "chosen_model": chosen_model,
        "chosen_threshold": chosen_threshold,
    }


def save_training_result(
    result: dict[str, object], artifact_dir: Path, *, data_source: str
) -> None:
    """Write the model, the metrics, and a model card. Does not invent metrics."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "model_name": result["chosen_name"],
            "threshold": result["chosen_threshold"],
            "feature_names": result["feature_names"],
            "model": result["chosen_model"],
        },
        artifact_dir / "model.joblib",
    )
    card = _model_card(result, data_source=data_source)
    (artifact_dir / "model_card.json").write_text(
        json.dumps(card, indent=2) + "\n", encoding="utf-8"
    )
    (artifact_dir / "model_card.md").write_text(_model_card_markdown(card), encoding="utf-8")


def train_from_csv(data_path: Path, artifact_dir: Path) -> dict[str, object]:
    frame = read_creditcard_csv(data_path)
    rows = transactions_from_frame(frame)
    result = train_models(rows)
    save_training_result(result, artifact_dir, data_source=str(data_path))
    return result


def _metrics_dict(metrics: SplitMetrics) -> dict[str, float | int]:
    return asdict(metrics)


def _model_card(result: dict[str, object], *, data_source: str) -> dict[str, object]:
    learned = result["learned"]
    assert isinstance(learned, dict)
    rules = result["rules"]
    assert isinstance(rules, dict)
    return {
        "data_source": data_source,
        "feature_names": result["feature_names"],
        "label_used_as_feature": False,
        "split": result["split"],
        "chosen_model": result["chosen_name"],
        "chosen_threshold": result["chosen_threshold"],
        "rules": {
            "validation": _metrics_dict(rules["validation"]),  # type: ignore[arg-type]
            "test": _metrics_dict(rules["test"]),  # type: ignore[arg-type]
        },
        "logistic_regression": {
            "threshold": learned["logistic_regression"]["threshold"],
            "validation": _metrics_dict(learned["logistic_regression"]["validation"]),  # type: ignore[arg-type]
            "test": _metrics_dict(learned["logistic_regression"]["test"]),  # type: ignore[arg-type]
        },
        "hist_gradient_boosting": {
            "threshold": learned["hist_gradient_boosting"]["threshold"],
            "validation": _metrics_dict(learned["hist_gradient_boosting"]["validation"]),  # type: ignore[arg-type]
            "test": _metrics_dict(learned["hist_gradient_boosting"]["test"]),  # type: ignore[arg-type]
        },
        "notes": [
            "V1..V28 are anonymized PCA components and are not interpreted.",
            "The threshold was chosen on the validation slice, not on the test slice.",
            "These metrics describe the file named in data_source.",
        ],
    }


def _model_card_markdown(card: dict[str, object]) -> str:
    lines = [
        "# Model card",
        "",
        f"- Data: `{card['data_source']}`",
        f"- Chosen model: `{card['chosen_model']}`",
        f"- Decision threshold: {card['chosen_threshold']}",
        "- Label used as a feature: no",
        "",
        "| Model | Split | Precision | Recall | PR-AUC | Threshold |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for name in ("rules", "logistic_regression", "hist_gradient_boosting"):
        block = card[name]
        assert isinstance(block, dict)
        threshold = block.get("threshold", 0.5)
        for split_name in ("validation", "test"):
            metrics = block[split_name]
            assert isinstance(metrics, dict)
            lines.append(
                f"| {name} | {split_name} | {metrics['precision']:.4f} | "
                f"{metrics['recall']:.4f} | {metrics['pr_auc']:.4f} | {threshold} |"
            )
    lines.append("")
    lines.append("V1..V28 are anonymized and are not interpreted.")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Train the fraud models with a time-based split and write artifacts/."
    )
    parser.add_argument("--data", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--artifacts", type=Path, default=DEFAULT_ARTIFACT_DIR)
    args = parser.parse_args(argv)
    try:
        result = train_from_csv(args.data, args.artifacts)
    except (FileNotFoundError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"chosen_model={result['chosen_name']}")
    print(f"threshold={result['chosen_threshold']}")
    print(f"wrote {args.artifacts / 'model.joblib'} and model_card.md")


if __name__ == "__main__":
    main()
