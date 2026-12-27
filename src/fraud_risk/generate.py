"""Replay credit-card rows as a deterministic event stream.

The stream is the dataset, in time order, plus three synthetic additions the
file does not contain:

- ``tenant_id``: which client business the event is assigned to. The
  assignment is ``source_row % len(tenants)``. It does not use the seed.
- ``event_id``: a UUID5 of the source row. The same row always produces the
  same id, and an injected retry reuses it. That is the idempotency key the
  ingestion milestone will dedupe on.
- Optional retries and an optional feature shift, controlled by arguments.
  Both are off by default. Tenant ids are synthetic even when both are off.

The seed controls only which rows are retried. Event ids, tenant ids and the
drift cutoff do not change when the seed changes.
"""

import argparse
import math
import random
import sys
import uuid
from collections.abc import Iterator, Sequence
from pathlib import Path

from fraud_risk.dataset import (
    DEFAULT_DATASET_PATH,
    read_creditcard_csv,
    transactions_from_frame,
)
from fraud_risk.schema import DRIFT_COMPONENT_INDEX, StreamEvent, TransactionRow

# uuid5 needs a namespace. This one is itself a uuid5 of a stable URL, so the
# event ids do not depend on the machine that generates them.
EVENT_ID_NAMESPACE = uuid.uuid5(
    uuid.NAMESPACE_URL,
    "https://github.com/Rohankeshav/fraud-risk-platform/event",
)

DEFAULT_TENANTS: tuple[str, ...] = ("tenant-north", "tenant-south", "tenant-east")
DEFAULT_SEED = 42
DEFAULT_DRIFT_SHIFT = 5.0


def event_id_for_source_row(source_row: int) -> str:
    """Stable id for one dataset row. Retries must call this, not ``uuid4``."""
    if source_row < 0:
        raise ValueError("source_row must be >= 0")
    return str(uuid.uuid5(EVENT_ID_NAMESPACE, str(source_row)))


def iter_events(
    rows: Sequence[TransactionRow],
    *,
    seed: int = DEFAULT_SEED,
    tenant_ids: Sequence[str] = DEFAULT_TENANTS,
    duplicate_rate: float = 0.0,
    drift_after_fraction: float = 1.0,
    drift_shift: float = DEFAULT_DRIFT_SHIFT,
    limit: int | None = None,
) -> Iterator[StreamEvent]:
    """Yield events in time order.

    ``limit`` caps how many unique source rows are replayed, after the time
    sort. Injected retries are extra events, so the output can be longer than
    ``limit``.

    A row is drifted when ``index / n >= drift_after_fraction``, where
    ``index`` is its 0-based position in the time-ordered unique stream and
    ``n`` is the number of unique rows being replayed. The default fraction
    ``1`` drifts nothing, because ``index / n`` is always below 1. Fraction
    ``0`` drifts every row.

    Drift adds ``drift_shift`` to V1 (``components[0]``) and to ``Amount``.
    The label is not changed: this is a feature shift, not a relabeling.
    A retry of a drifted event repeats the shifted payload and the same
    ``event_id``.
    """
    tenants = _validate(
        seed=seed,
        tenant_ids=tenant_ids,
        duplicate_rate=duplicate_rate,
        drift_after_fraction=drift_after_fraction,
        drift_shift=drift_shift,
        limit=limit,
    )
    ordered = sorted(rows, key=lambda row: (row.time_seconds, row.source_row))
    if limit is not None:
        ordered = ordered[:limit]
    total = len(ordered)
    # One draw per unique row, including when the rate is 0, so the call
    # pattern does not change with the rate. The seed fully determines the draws.
    rng = random.Random(seed)
    for index, row in enumerate(ordered):
        event = _build_event(
            row,
            tenants=tenants,
            index=index,
            total=total,
            drift_after_fraction=drift_after_fraction,
            drift_shift=drift_shift,
        )
        yield event
        if rng.random() < duplicate_rate:
            yield event.model_copy(update={"is_duplicate": True})


def _build_event(
    row: TransactionRow,
    *,
    tenants: tuple[str, ...],
    index: int,
    total: int,
    drift_after_fraction: float,
    drift_shift: float,
) -> StreamEvent:
    components = row.components
    amount = row.amount
    is_drifted = total > 0 and (index / total) >= drift_after_fraction
    drift_note: str | None = None
    if is_drifted:
        shifted = list(components)
        shifted[DRIFT_COMPONENT_INDEX] = shifted[DRIFT_COMPONENT_INDEX] + drift_shift
        components = tuple(shifted)
        amount = amount + drift_shift
        drift_note = f"V1+{drift_shift:g}; Amount+{drift_shift:g}"
    return StreamEvent(
        event_id=event_id_for_source_row(row.source_row),
        tenant_id=tenants[row.source_row % len(tenants)],
        source_row=row.source_row,
        time_seconds=row.time_seconds,
        components=components,
        amount=amount,
        class_label=row.class_label,
        is_duplicate=False,
        is_drifted=is_drifted,
        drift_note=drift_note,
    )


def _validate(
    *,
    seed: int,
    tenant_ids: Sequence[str],
    duplicate_rate: float,
    drift_after_fraction: float,
    drift_shift: float,
    limit: int | None,
) -> tuple[str, ...]:
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an int")
    if not math.isfinite(duplicate_rate) or not 0.0 <= duplicate_rate <= 1.0:
        raise ValueError("duplicate_rate must be between 0 and 1")
    if not math.isfinite(drift_after_fraction) or not 0.0 <= drift_after_fraction <= 1.0:
        raise ValueError("drift_after_fraction must be between 0 and 1")
    if not math.isfinite(drift_shift) or drift_shift < 0:
        raise ValueError("drift_shift must be a finite number >= 0")
    if limit is not None and limit < 0:
        raise ValueError("limit must be >= 0")
    tenants = tuple(tenant_ids)
    if not tenants:
        raise ValueError("tenant_ids must contain at least one tenant")
    if any(_bad_tenant(tenant) for tenant in tenants):
        raise ValueError("tenant ids must be non-empty and must not contain whitespace")
    if len(set(tenants)) != len(tenants):
        raise ValueError("tenant ids must be unique")
    return tenants


def _bad_tenant(tenant: str) -> bool:
    return (not tenant) or any(character.isspace() for character in tenant)


def main(argv: list[str] | None = None) -> None:
    """Write the event stream as newline-delimited JSON."""
    parser = argparse.ArgumentParser(
        description=(
            "Replay creditcard.csv in time order as NDJSON events with synthetic "
            "tenant ids and stable event ids. Duplicates and drift are off unless "
            "you set the flags."
        )
    )
    parser.add_argument("--data", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Replay only this many unique rows after sorting by time.",
    )
    parser.add_argument("--duplicate-rate", type=float, default=0.0)
    parser.add_argument(
        "--drift-after-fraction",
        type=float,
        default=1.0,
        help="Drift rows once their position/n reaches this fraction. 1 drifts nothing.",
    )
    parser.add_argument("--drift-shift", type=float, default=DEFAULT_DRIFT_SHIFT)
    parser.add_argument(
        "--tenant",
        action="append",
        dest="tenants",
        help="Tenant id. Repeat the flag to set the list. Default: three synthetic tenants.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="NDJSON path. Default: stdout. A one-line count is written to stderr.",
    )
    args = parser.parse_args(argv)
    tenants = tuple(args.tenants) if args.tenants else DEFAULT_TENANTS
    try:
        frame = read_creditcard_csv(args.data)
        rows = transactions_from_frame(frame)
        events = list(
            iter_events(
                rows,
                seed=args.seed,
                tenant_ids=tenants,
                duplicate_rate=args.duplicate_rate,
                drift_after_fraction=args.drift_after_fraction,
                drift_shift=args.drift_shift,
                limit=args.limit,
            )
        )
    except (FileNotFoundError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc

    unique = sum(1 for event in events if not event.is_duplicate)
    duplicates = sum(1 for event in events if event.is_duplicate)
    drifted = sum(1 for event in events if event.is_drifted)
    print(
        f"events={len(events)} unique={unique} duplicates={duplicates} "
        f"drifted={drifted} seed={args.seed}",
        file=sys.stderr,
    )
    lines = [event.model_dump_json() for event in events]
    text = "\n".join(lines) + ("\n" if lines else "")
    if args.output is None:
        sys.stdout.write(text)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
