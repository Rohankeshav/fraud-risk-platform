"""Load creditcard.csv and describe its class balance and feature ranges.

The loader checks the column set and refuses incomplete rows. The profile
describes the file, including how many values are missing in each feature.
Those are separate steps: a profile of a dirty file is still useful, but the
event stream will not silently drop a broken transaction.
"""

import argparse
import math
import sys
from pathlib import Path

import pandas as pd
from pydantic import ValidationError

from fraud_risk.schema import (
    AMOUNT_COLUMN,
    COMPONENT_COLUMNS,
    DATASET_COLUMNS,
    LABEL_COLUMN,
    TIME_COLUMN,
    ClassBalance,
    DatasetProfile,
    FeatureRange,
    TransactionRow,
)

DEFAULT_DATASET_PATH = Path("data/creditcard.csv")

# Profile these columns. Class is the label, so it is reported as a balance
# rather than as another feature range.
FEATURE_COLUMNS: tuple[str, ...] = (TIME_COLUMN, *COMPONENT_COLUMNS, AMOUNT_COLUMN)


def missing_dataset_message(path: Path) -> str:
    return (
        f"Dataset file not found: {path}\n\n"
        "Download it with `uv run fraud-risk-download` "
        "(needs KAGGLE_API_TOKEN, or KAGGLE_USERNAME and KAGGLE_KEY), "
        "or download creditcard.csv from "
        "https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud "
        f"and place it at {DEFAULT_DATASET_PATH.as_posix()}.\n"
        "The file is git-ignored. Do not commit it."
    )


def read_creditcard_csv(path: Path) -> pd.DataFrame:
    """Read the CSV and require exactly the published column set."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(missing_dataset_message(path))
    frame = pd.read_csv(path)
    _require_columns(list(frame.columns))
    if frame.empty:
        raise ValueError(f"{path} has a header but no data rows")
    return frame


def profile_frame(frame: pd.DataFrame, *, source: str) -> DatasetProfile:
    """Build the exploratory profile. Does not drop rows."""
    _require_columns(list(frame.columns))
    if frame.empty:
        raise ValueError("cannot profile a file with no data rows")
    ranges = tuple(_feature_range(frame, name) for name in FEATURE_COLUMNS)
    return DatasetProfile(
        source=source,
        balance=_class_balance(frame),
        feature_ranges=ranges,
    )


def profile_creditcard(path: Path) -> DatasetProfile:
    frame = read_creditcard_csv(path)
    return profile_frame(frame, source=str(path))


def transactions_from_frame(frame: pd.DataFrame) -> list[TransactionRow]:
    """Turn every row into a transaction. A missing value is an error.

    ``source_row`` is the 0-based position in the file, before any time sort.
    The generator uses it for the event id and the tenant assignment, so those
    stay put if the stream is later filtered or reordered.
    """
    _require_columns(list(frame.columns))
    rows: list[TransactionRow] = []
    # itertuples is used instead of iterrows because iterrows boxes every row
    # as a Series. At 284,807 rows that cost dominates this otherwise simple loop.
    for source_row, record in enumerate(frame.itertuples(index=False, name="CreditCard")):
        try:
            row = TransactionRow(
                source_row=source_row,
                time_seconds=_required_float(getattr(record, TIME_COLUMN), TIME_COLUMN, source_row),
                components=tuple(
                    _required_float(getattr(record, column), column, source_row)
                    for column in COMPONENT_COLUMNS
                ),
                amount=_required_float(getattr(record, AMOUNT_COLUMN), AMOUNT_COLUMN, source_row),
                class_label=_required_label(getattr(record, LABEL_COLUMN), source_row),
            )
        except ValidationError as exc:
            raise ValueError(f"row {source_row} is not a valid transaction: {exc}") from exc
        rows.append(row)
    return rows


def format_profile(profile: DatasetProfile) -> str:
    """Plain-text report. ``--json`` prints the unrounded model instead."""
    balance = profile.balance
    if balance.legitimate_per_fraud is None:
        ratio = "undefined (no fraud rows)"
    else:
        ratio = f"{balance.legitimate_per_fraud:.2f}"
    lines = [
        f"source: {profile.source}",
        f"rows: {balance.row_count}",
        f"legitimate (Class=0): {balance.legitimate_count}",
        f"fraud (Class=1): {balance.fraud_count}",
        f"fraud rate: {balance.fraud_count}/{balance.row_count} = {balance.fraud_rate:.6f}",
        f"legitimate per fraud: {ratio}",
        "",
        "feature ranges (sample standard deviation, divisor n-1; "
        "std is null when a column has fewer than 2 values):",
        f"{'column':<8} {'missing':>8} {'min':>14} {'max':>14} {'mean':>14} {'std':>14}",
    ]
    for item in profile.feature_ranges:
        std_text = "null" if item.std is None else f"{item.std:.6f}"
        lines.append(
            f"{item.name:<8} {item.missing:8d} {item.minimum:14.6f} "
            f"{item.maximum:14.6f} {item.mean:14.6f} {std_text:>14}"
        )
    lines.append("")
    lines.append("V1..V28 are anonymized PCA components. This profile does not interpret them.")
    return "\n".join(lines)


def _require_columns(columns: list[str]) -> None:
    missing = [name for name in DATASET_COLUMNS if name not in columns]
    extra = [name for name in columns if name not in DATASET_COLUMNS]
    if missing or extra:
        parts: list[str] = []
        if missing:
            parts.append("missing " + ", ".join(missing))
        if extra:
            parts.append("unexpected " + ", ".join(extra))
        raise ValueError("creditcard.csv columns do not match the ULB file: " + "; ".join(parts))


def _feature_range(frame: pd.DataFrame, name: str) -> FeatureRange:
    numeric = pd.to_numeric(frame[name], errors="coerce")
    non_numeric = int((numeric.isna() & frame[name].notna()).sum())
    if non_numeric:
        raise ValueError(f"column {name} has {non_numeric} non-numeric values")
    missing = int(numeric.isna().sum())
    values = numeric.dropna()
    count = int(values.shape[0])
    if count == 0:
        raise ValueError(f"column {name} has no numeric values")
    std = float(values.std(ddof=1)) if count >= 2 else None
    return FeatureRange(
        name=name,
        count=count,
        missing=missing,
        minimum=float(values.min()),
        maximum=float(values.max()),
        mean=float(values.mean()),
        std=std,
    )


def _class_balance(frame: pd.DataFrame) -> ClassBalance:
    labels = pd.to_numeric(frame[LABEL_COLUMN], errors="coerce")
    if labels.isna().any():
        raise ValueError("Class contains missing or non-numeric values")
    if not labels.isin([0, 1]).all():
        raise ValueError("Class must be 0 (legitimate) or 1 (fraud) on every row")
    fraud_count = int((labels == 1).sum())
    legitimate_count = int((labels == 0).sum())
    row_count = fraud_count + legitimate_count
    ratio = (legitimate_count / fraud_count) if fraud_count else None
    return ClassBalance(
        row_count=row_count,
        legitimate_count=legitimate_count,
        fraud_count=fraud_count,
        fraud_rate=fraud_count / row_count,
        legitimate_per_fraud=ratio,
    )


def _required_float(value: object, column: str, source_row: int) -> float:
    if _is_missing(value):
        raise ValueError(f"row {source_row} column {column} is missing")
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"row {source_row} column {column} is not a number") from exc
    if not math.isfinite(number):
        raise ValueError(f"row {source_row} column {column} is not finite")
    return number


def _required_label(value: object, source_row: int) -> int:
    number = _required_float(value, LABEL_COLUMN, source_row)
    if number not in (0.0, 1.0):
        raise ValueError(f"row {source_row} Class must be 0 or 1, got {value!r}")
    return int(number)


def _is_missing(value: object) -> bool:
    """True for None and NaN. A list or other array is not treated as one missing cell."""
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        return False
    # pd.isna on a list returns an array. A single cell returns a scalar.
    if getattr(missing, "shape", None) not in (None, ()):
        return False
    return bool(missing)


def main(argv: list[str] | None = None) -> None:
    """Print the class balance and the feature ranges for a CSV file."""
    parser = argparse.ArgumentParser(
        description=(
            "Profile creditcard.csv: class imbalance and min/max/mean/std of "
            "Time, V1..V28 and Amount."
        )
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=DEFAULT_DATASET_PATH,
        help=f"Path to creditcard.csv (default: {DEFAULT_DATASET_PATH.as_posix()})",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the profile as JSON instead of a text table.",
    )
    args = parser.parse_args(argv)
    try:
        profile = profile_creditcard(args.data)
    except (FileNotFoundError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    if args.json:
        print(profile.model_dump_json(indent=2))
    else:
        print(format_profile(profile))


if __name__ == "__main__":
    main()
