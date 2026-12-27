"""Score SQS messages and answer a decision lookup."""

import json
from typing import Any

from fraud_risk.auth import api_key_matches
from fraud_risk.ingest.schema import IngestRequest
from fraud_risk.ingest.service import TenantDirectory
from fraud_risk.scoring.decision import score_event
from fraud_risk.scoring.store import DecisionStore, SettingsStore


def score_queue_message(
    body: str,
    *,
    artifact: dict[str, Any],
    decisions: DecisionStore,
    settings: SettingsStore,
) -> str:
    """Score one queue message. Returns ``stored`` or ``duplicate``."""
    event = IngestRequest.model_validate(json.loads(body))
    decision = score_event(event, artifact, settings.get(event.tenant_id))
    stored = decisions.put_if_absent(decision)
    return "stored" if stored else "duplicate"


def read_decision(
    *,
    tenant_id: str,
    event_id: str,
    api_key: str | None,
    tenants: TenantDirectory,
    decisions: DecisionStore,
) -> tuple[int, dict[str, Any]]:
    """Return a decision only to the tenant that owns it."""
    if not api_key:
        return 401, {"error": "missing API key"}
    stored_hash = tenants.key_hash_for(tenant_id)
    if stored_hash is None or not api_key_matches(api_key, stored_hash):
        return 401, {"error": "invalid API key"}
    item = decisions.get(tenant_id, event_id)
    if item is None:
        return 404, {"error": "decision not found"}
    return 200, _public_decision(item)


def _public_decision(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "tenant_id": item["tenant_id"],
        "event_id": item["event_id"],
        "score": float(item["score"]),
        "threshold": float(item["threshold"]),
        "decision": item["decision"],
        "reasons": list(item["reasons"]),
        "model_name": item["model_name"],
        "latency_ms": float(item["latency_ms"]),
    }
