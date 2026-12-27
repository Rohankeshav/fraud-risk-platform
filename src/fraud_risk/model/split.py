"""Time-ordered split. Later rows are never moved into the training period."""

from fraud_risk.schema import TransactionRow


def time_ordered_split(
    rows: list[TransactionRow],
    *,
    train_fraction: float = 0.6,
    validation_fraction: float = 0.2,
) -> tuple[list[TransactionRow], list[TransactionRow], list[TransactionRow]]:
    """Split rows into train, validation, and test by time.

    Rows are sorted by ``time_seconds``, then ``source_row``. The first
    ``train_fraction`` of that order is training, the next
    ``validation_fraction`` is validation, and the rest is test. The
    validation slice is where the decision threshold is chosen. The test
    slice is not used until the threshold is fixed.
    """
    if not 0 < train_fraction < 1:
        raise ValueError("train_fraction must be between 0 and 1")
    if not 0 < validation_fraction < 1:
        raise ValueError("validation_fraction must be between 0 and 1")
    if train_fraction + validation_fraction >= 1:
        raise ValueError("train and validation fractions must leave a test slice")
    if len(rows) < 3:
        raise ValueError("need at least 3 rows to split by time")

    ordered = sorted(rows, key=lambda row: (row.time_seconds, row.source_row))
    train_end = int(len(ordered) * train_fraction)
    validation_end = train_end + int(len(ordered) * validation_fraction)
    if train_end < 1 or validation_end <= train_end or validation_end >= len(ordered):
        raise ValueError("split fractions leave an empty slice for this row count")
    return ordered[:train_end], ordered[train_end:validation_end], ordered[validation_end:]
