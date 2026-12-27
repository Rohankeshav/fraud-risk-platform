"""Rules-only baseline, fit on the training slice.

Two rules, both numeric. They do not interpret V1..V28:

- Amount is at least the training 99th percentile.
- The largest absolute z-score across V1..V28, using training mean and
  standard deviation, is at least 4.

The rules score is 1 when either rule fires and 0 otherwise. Reasons name the
rule that fired. Thresholds are computed on training rows only.
"""

from dataclasses import dataclass

import numpy as np

from fraud_risk.features import FEATURE_NAMES


@dataclass(frozen=True)
class RulesModel:
    amount_threshold: float
    component_mean: tuple[float, ...]
    component_std: tuple[float, ...]
    z_threshold: float = 4.0

    def score_one(self, features: list[float]) -> tuple[float, list[str]]:
        amount = features[-1]
        components = features[1:-1]
        reasons: list[str] = []
        if amount >= self.amount_threshold:
            reasons.append(
                f"amount {amount:.2f} is at least the training 99th percentile "
                f"{self.amount_threshold:.2f}"
            )
        z_scores = []
        for value, mean, std in zip(
            components, self.component_mean, self.component_std, strict=True
        ):
            scale = std if std > 0 else 1.0
            z_scores.append(abs((value - mean) / scale))
        worst = max(z_scores) if z_scores else 0.0
        if worst >= self.z_threshold:
            reasons.append(
                f"largest absolute component z-score {worst:.2f} is at least {self.z_threshold:.1f}"
            )
        return (1.0 if reasons else 0.0), reasons

    def score_many(self, matrix: np.ndarray) -> np.ndarray:
        scores = [self.score_one(list(row))[0] for row in matrix]
        return np.asarray(scores, dtype=float)


def fit_rules(train_matrix: np.ndarray) -> RulesModel:
    """Fit amount and z-score cutoffs on the training matrix."""
    if train_matrix.ndim != 2 or train_matrix.shape[1] != len(FEATURE_NAMES):
        raise ValueError("training matrix does not match FEATURE_NAMES")
    amounts = train_matrix[:, -1]
    components = train_matrix[:, 1:-1]
    std = components.std(axis=0, ddof=1)
    return RulesModel(
        amount_threshold=float(np.quantile(amounts, 0.99)),
        component_mean=tuple(float(value) for value in components.mean(axis=0)),
        component_std=tuple(float(value) for value in std),
    )
