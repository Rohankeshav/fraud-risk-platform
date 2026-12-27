"""Decision storage and the read used by the decisions API."""

from typing import Any, Protocol

import boto3
from botocore.exceptions import ClientError

from fraud_risk.scoring.decision import Decision, TenantSettings


class DecisionStore(Protocol):
    def put_if_absent(self, decision: Decision) -> bool:
        """Store the decision. Return False when this event was already scored."""

    def get(self, tenant_id: str, event_id: str) -> dict[str, Any] | None:
        """Return one decision, or None."""


class SettingsStore(Protocol):
    def get(self, tenant_id: str) -> TenantSettings:
        """Return tenant settings, or defaults when the tenant has no row."""


class MemoryDecisionStore:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict[str, Any]] = {}

    def put_if_absent(self, decision: Decision) -> bool:
        key = (decision.tenant_id, decision.event_id)
        if key in self.items:
            return False
        self.items[key] = decision_to_item(decision)
        return True

    def get(self, tenant_id: str, event_id: str) -> dict[str, Any] | None:
        return self.items.get((tenant_id, event_id))


class MemorySettingsStore:
    def __init__(self, settings: dict[str, TenantSettings] | None = None) -> None:
        self.settings = settings or {}

    def get(self, tenant_id: str) -> TenantSettings:
        return self.settings.get(tenant_id, TenantSettings())


class DynamoDecisionStore:
    def __init__(self, table_name: str, dynamodb: Any | None = None) -> None:
        resource = dynamodb if dynamodb is not None else boto3.resource("dynamodb")
        self._table = resource.Table(table_name)

    def put_if_absent(self, decision: Decision) -> bool:
        try:
            self._table.put_item(
                Item=decision_to_item(decision),
                ConditionExpression="attribute_not_exists(event_id)",
            )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def get(self, tenant_id: str, event_id: str) -> dict[str, Any] | None:
        response = self._table.get_item(Key={"tenant_id": tenant_id, "event_id": event_id})
        item = response.get("Item")
        return dict(item) if item else None


class DynamoSettingsStore:
    def __init__(self, table_name: str, dynamodb: Any | None = None) -> None:
        resource = dynamodb if dynamodb is not None else boto3.resource("dynamodb")
        self._table = resource.Table(table_name)

    def get(self, tenant_id: str) -> TenantSettings:
        response = self._table.get_item(Key={"tenant_id": tenant_id})
        item = response.get("Item")
        if not item:
            return TenantSettings()
        threshold = item.get("threshold")
        amount = item.get("amount_review_at")
        return TenantSettings(
            threshold=float(threshold) if threshold is not None else None,
            amount_review_at=float(amount) if amount is not None else None,
        )


def decision_to_item(decision: Decision) -> dict[str, Any]:
    """DynamoDB item. Floats are stored as strings' decimal-safe numbers via boto3."""
    return {
        "tenant_id": decision.tenant_id,
        "event_id": decision.event_id,
        "score": _decimal(decision.score),
        "threshold": _decimal(decision.threshold),
        "decision": decision.decision,
        "reasons": list(decision.reasons),
        "model_name": decision.model_name,
        "latency_ms": _decimal(decision.latency_ms),
    }


def _decimal(value: float) -> Any:
    from decimal import Decimal

    return Decimal(str(value))
