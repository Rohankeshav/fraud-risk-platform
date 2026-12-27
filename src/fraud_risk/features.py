"""Feature vector shared by training and, later, online scoring.

The label is not a feature. ``class_label`` is accepted only so a caller can
pass a full event; this function never reads it. Column order is fixed:
``time_seconds``, ``V1``..``V28``, ``amount``. Training and scoring must call
this same function, or the model sees a different vector than it was fit on.
"""

from collections.abc import Mapping, Sequence

from fraud_risk.schema import COMPONENT_COLUMNS

FEATURE_NAMES: tuple[str, ...] = ("time_seconds", *COMPONENT_COLUMNS, "amount")


def feature_vector(
    *,
    time_seconds: float,
    components: Sequence[float],
    amount: float,
) -> list[float]:
    """Return the model input for one transaction."""
    if len(components) != len(COMPONENT_COLUMNS):
        raise ValueError(f"expected {len(COMPONENT_COLUMNS)} components, got {len(components)}")
    return [float(time_seconds), *[float(value) for value in components], float(amount)]


def feature_vector_from_mapping(event: Mapping[str, object]) -> list[float]:
    """Build the vector from an ingest or generator event.

    ``components`` is the generator's tuple. A flat ``V1``..``V28`` mapping is
    also accepted, which is the shape of one Parquet row.
    """
    if "components" in event:
        components = event["components"]
        if not isinstance(components, Sequence) or isinstance(components, (str, bytes)):
            raise ValueError("components must be a sequence of numbers")
        values = [float(value) for value in components]
    else:
        values = [float(event[name]) for name in COMPONENT_COLUMNS]
    return feature_vector(
        time_seconds=float(event["time_seconds"]),
        components=values,
        amount=float(event["amount"]),
    )
