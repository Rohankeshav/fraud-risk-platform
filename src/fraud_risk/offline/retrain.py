"""Retrain from a feature CSV produced by the offline query.

The handler refuses to train when the feature file is missing. It does not
download Athena results by itself; the operator, or a later deployed run,
places that CSV where ``FEATURES_PATH`` points.
"""

import os
from pathlib import Path

from fraud_risk.model.train import train_from_csv


def retrain_handler(event: dict[str, object], context: object) -> dict[str, str]:
    del event, context
    features = Path(os.environ.get("FEATURES_PATH", "/tmp/training_features.csv"))
    artifacts = Path(os.environ.get("ARTIFACT_DIR", "/tmp/artifacts"))
    if not features.is_file():
        raise FileNotFoundError(
            f"feature file not found: {features}. "
            "Export the Athena training query before retraining."
        )
    result = train_from_csv(features, artifacts)
    return {
        "chosen_model": str(result["chosen_name"]),
        "threshold": str(result["chosen_threshold"]),
    }
