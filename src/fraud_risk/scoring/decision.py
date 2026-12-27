"""Score one event with the trained model and the tenant's threshold.

The feature vector comes from ``fraud_risk.features``, the same function the
trainer uses. ``class_label`` is ignored even when the queue message contains
it. A decision is ``review`` or ``allow``. The reasons list is what a later
reader sees; it names the score, the threshold, and any tenant amount rule.
"""

import time
from dataclasses import dataclass
from typing import Any

from fraud_risk.features import feature_vector_from_mapping
from fraud_risk.ingest.schema import IngestRequest
from fraud_risk.model.rules import RulesModel


@dataclass(frozen=True)
class TenantSettings:
    """Per-tenant scoring settings. Missing settings use the model threshold."""

    threshold: float | None = None
    amount_review_at: float | None = None


@dataclass(frozen=True)
class Decision:
    tenant_id: str
    event_id: str
    score: float
    threshold: float
    decision: str
    reasons: tuple[str, ...]
    model_name: str
    latency_ms: float


def score_event(
    event: IngestRequest,
    artifact: dict[str, Any],
    settings: TenantSettings | None = None,
) -> Decision:
    """Return the decision for one validated event.

    ``latency_ms`` is the time spent building features and scoring this event
    in the current process. It is not an AWS measurement.
    """
    started = time.perf_counter()
    settings = settings or TenantSettings()
    features = feature_vector_from_mapping(event.model_dump())
    model = artifact["model"]
    model_name = str(artifact["model_name"])
    threshold = (
        settings.threshold if settings.threshold is not None else float(artifact["threshold"])
    )

    reasons: list[str] = []
    if isinstance(model, RulesModel):
        score, rule_reasons = model.score_one(features)
        reasons.extend(rule_reasons)
    else:
        score = float(model.predict_proba([features])[0][1])

    if score >= threshold:
        reasons.append(f"model score {score:.4f} is at least the threshold {threshold:.4f}")
    else:
        reasons.append(f"model score {score:.4f} is below the threshold {threshold:.4f}")

    decision = "review" if score >= threshold else "allow"
    if settings.amount_review_at is not None and event.amount >= settings.amount_review_at:
        decision = "review"
        reasons.append(
            f"amount {event.amount:.2f} is at least the tenant review amount "
            f"{settings.amount_review_at:.2f}"
        )

    latency_ms = (time.perf_counter() - started) * 1000
    return Decision(
        tenant_id=event.tenant_id,
        event_id=event.event_id,
        score=score,
        threshold=threshold,
        decision=decision,
        reasons=tuple(reasons),
        model_name=model_name,
        latency_ms=latency_ms,
    )
