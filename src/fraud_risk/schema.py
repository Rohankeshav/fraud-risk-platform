"""Typed dataset rows and replayed stream events.

The ULB credit-card file has 31 columns:

- ``Time``: seconds since the first transaction in the file.
- ``V1``..``V28``: principal components. The original card features were not
  published. Nothing in this project claims to know what a component means.
- ``Amount``: transaction amount.
- ``Class``: ``0`` legitimate, ``1`` fraud. This is a historical label. The
  online scorer built in a later milestone must not use it as a model input.

A ``StreamEvent`` is one replayed transaction plus fields the file does not
have: a synthetic tenant id, a stable event id, and flags for an injected
retry or an injected feature shift.
"""

from pydantic import BaseModel, ConfigDict, Field, field_validator

PCA_COMPONENT_COUNT = 28
COMPONENT_COLUMNS: tuple[str, ...] = tuple(
    f"V{index}" for index in range(1, PCA_COMPONENT_COUNT + 1)
)
TIME_COLUMN = "Time"
AMOUNT_COLUMN = "Amount"
LABEL_COLUMN = "Class"
DATASET_COLUMNS: tuple[str, ...] = (
    TIME_COLUMN,
    *COMPONENT_COLUMNS,
    AMOUNT_COLUMN,
    LABEL_COLUMN,
)

# The drift injection moves this component. Index 0 is V1, which is not more
# meaningful than V2..V28. It is a fixed, documented choice so a later drift
# check has one PCA column to compare, alongside Amount.
DRIFT_COMPONENT_INDEX = 0


class TransactionRow(BaseModel):
    """One data row of creditcard.csv, in file order."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_row: int = Field(ge=0)
    time_seconds: float = Field(ge=0)
    components: tuple[float, ...]
    amount: float = Field(ge=0)
    class_label: int

    @field_validator("components")
    @classmethod
    def _component_count(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if len(value) != PCA_COMPONENT_COUNT:
            raise ValueError(f"expected {PCA_COMPONENT_COUNT} PCA components, got {len(value)}")
        return value

    @field_validator("class_label")
    @classmethod
    def _binary_label(cls, value: int) -> int:
        if value not in (0, 1):
            raise ValueError("class_label must be 0 (legitimate) or 1 (fraud)")
        return value


class FeatureRange(BaseModel):
    """Min, max, mean and sample standard deviation of one numeric column.

    ``std`` uses the sample definition (divisor n - 1). It is null when the
    column has fewer than two non-null values, because that divisor would be
    zero. ``count`` is the number of non-null values. ``missing`` is the rest.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    count: int = Field(ge=0)
    missing: int = Field(ge=0)
    minimum: float
    maximum: float
    mean: float
    std: float | None


class ClassBalance(BaseModel):
    """How many rows are fraud, and how rare that class is.

    ``legitimate_per_fraud`` is null when the file contains no fraud rows,
    because the ratio would divide by zero. A null ratio is a property of the
    file, not a zero.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    row_count: int = Field(gt=0)
    legitimate_count: int = Field(ge=0)
    fraud_count: int = Field(ge=0)
    fraud_rate: float = Field(ge=0, le=1)
    legitimate_per_fraud: float | None


class DatasetProfile(BaseModel):
    """Exploratory summary of one creditcard.csv file."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str
    balance: ClassBalance
    feature_ranges: tuple[FeatureRange, ...]


class StreamEvent(BaseModel):
    """One event in the replayed stream.

    ``event_id`` is the idempotency key a later ingestion API will use. A
    retry (``is_duplicate``) keeps the original id and payload. ``class_label``
    is carried so offline evaluation can join a decision back to the truth.
    It is not a feature.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: str
    tenant_id: str
    source_row: int = Field(ge=0)
    time_seconds: float = Field(ge=0)
    components: tuple[float, ...]
    amount: float
    class_label: int
    is_duplicate: bool = False
    is_drifted: bool = False
    drift_note: str | None = None

    @field_validator("components")
    @classmethod
    def _component_count(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if len(value) != PCA_COMPONENT_COUNT:
            raise ValueError(f"expected {PCA_COMPONENT_COUNT} PCA components, got {len(value)}")
        return value

    @field_validator("class_label")
    @classmethod
    def _binary_label(cls, value: int) -> int:
        if value not in (0, 1):
            raise ValueError("class_label must be 0 (legitimate) or 1 (fraud)")
        return value
