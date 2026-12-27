"""The JSON body accepted by the ingest API.

The generator's ``StreamEvent`` can be posted as-is. ``class_label`` is stored
with the raw event so a later offline job can join a decision back to the
historical label. It is not a model feature. ``is_duplicate`` on the body is
the generator's note that this POST is a retry; the API decides duplication
from the event id, not from that flag.
"""

import math
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fraud_risk.schema import PCA_COMPONENT_COUNT

_SAFE_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


class IngestRequest(BaseModel):
    """One transaction event submitted by a tenant."""

    model_config = ConfigDict(extra="forbid")

    event_id: str
    tenant_id: str
    time_seconds: float = Field(ge=0)
    components: tuple[float, ...]
    amount: float = Field(ge=0)
    class_label: int | None = None
    source_row: int | None = Field(default=None, ge=0)
    is_duplicate: bool = False
    is_drifted: bool = False
    drift_note: str | None = None

    @field_validator("event_id", "tenant_id")
    @classmethod
    def _safe_id(cls, value: str) -> str:
        if not _SAFE_ID.fullmatch(value):
            raise ValueError(
                "must be 1-128 characters of letters, digits, dot, underscore, colon, or hyphen"
            )
        return value

    @field_validator("time_seconds", "amount")
    @classmethod
    def _finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("must be a finite number")
        return value

    @field_validator("components")
    @classmethod
    def _components(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if len(value) != PCA_COMPONENT_COUNT:
            raise ValueError(f"expected {PCA_COMPONENT_COUNT} PCA components, got {len(value)}")
        if any(not math.isfinite(component) for component in value):
            raise ValueError("every PCA component must be a finite number")
        return value

    @field_validator("class_label")
    @classmethod
    def _label(cls, value: int | None) -> int | None:
        if value is not None and value not in (0, 1):
            raise ValueError("class_label must be 0, 1, or omitted")
        return value


class IngestResult(BaseModel):
    """What the ingest handler returns to the caller."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status_code: int
    event_id: str | None = None
    tenant_id: str | None = None
    duplicate: bool = False
    error: str | None = None
