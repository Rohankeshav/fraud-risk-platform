"""Compare recent feature values with the training reference.

The check uses Amount and V1. V1 is the first PCA component, not a field with
a known meaning. The generator's drift injection shifts those two columns, so
the check has a documented place to look. A shift is reported when the recent
mean differs from the training mean by more than ``std_threshold`` training
standard deviations.

This is a mean-shift check, not a proof that the model is wrong.
"""

from dataclasses import dataclass
from statistics import fmean, stdev


@dataclass(frozen=True)
class ColumnReference:
    name: str
    mean: float
    std: float


@dataclass(frozen=True)
class DriftResult:
    drifted: bool
    findings: tuple[str, ...]


def column_reference(name: str, values: list[float]) -> ColumnReference:
    if len(values) < 2:
        raise ValueError(f"{name} needs at least two training values")
    return ColumnReference(name=name, mean=fmean(values), std=stdev(values))


def check_drift(
    reference: list[ColumnReference],
    recent: dict[str, list[float]],
    *,
    std_threshold: float = 1.0,
) -> DriftResult:
    """Return whether any monitored column moved by more than the threshold."""
    if std_threshold <= 0:
        raise ValueError("std_threshold must be positive")
    findings: list[str] = []
    for column in reference:
        values = recent.get(column.name)
        if not values:
            raise ValueError(f"no recent values for {column.name}")
        recent_mean = fmean(values)
        scale = column.std if column.std > 0 else 1.0
        shift = abs(recent_mean - column.mean) / scale
        if shift > std_threshold:
            findings.append(
                f"{column.name} mean moved from {column.mean:.4f} to {recent_mean:.4f} "
                f"({shift:.2f} training standard deviations)"
            )
    return DriftResult(drifted=bool(findings), findings=tuple(findings))
