"""Lambda entry point for API Gateway HTTP API payload format 2.0."""

import base64
import json
from typing import Any

from fraud_risk.ingest.aws_adapters import adapters_from_environment
from fraud_risk.ingest.service import (
    EventQueue,
    IdempotencyStore,
    ObjectStore,
    TenantDirectory,
    ingest_event,
)


def lambda_handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    """API Gateway calls this. ``context`` is unused."""
    del context
    tenants, idempotency, objects, queue = adapters_from_environment()
    return handle_api_event(
        event,
        tenants=tenants,
        idempotency=idempotency,
        objects=objects,
        queue=queue,
    )


def handle_api_event(
    event: dict[str, Any],
    *,
    tenants: TenantDirectory,
    idempotency: IdempotencyStore,
    objects: ObjectStore,
    queue: EventQueue,
) -> dict[str, Any]:
    """Turn an HTTP API event into an ingest call and an HTTP response."""
    headers = {str(key).lower(): str(value) for key, value in (event.get("headers") or {}).items()}
    api_key = headers.get("x-api-key")
    try:
        payload = _parse_body(event)
    except ValueError as exc:
        return _response(400, {"error": str(exc)})
    result = ingest_event(
        payload,
        api_key,
        tenants=tenants,
        idempotency=idempotency,
        objects=objects,
        queue=queue,
    )
    body: dict[str, Any] = {}
    if result.error:
        body["error"] = result.error
    if result.event_id:
        body["event_id"] = result.event_id
        body["tenant_id"] = result.tenant_id
        body["duplicate"] = result.duplicate
    return _response(result.status_code, body)


def _parse_body(event: dict[str, Any]) -> object:
    raw = event.get("body")
    if raw is None or raw == "":
        raise ValueError("body: JSON body is required")
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("body: invalid JSON") from exc


def _response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body),
    }
