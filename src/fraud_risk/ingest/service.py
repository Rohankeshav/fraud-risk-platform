"""Accept one event, or recognize a retry.

The order is:

1. Authenticate the API key against the tenant named in the body.
2. Reserve the idempotency key ``tenant_id#event_id``.
3. If that key was already accepted, return duplicate and write nothing.
4. Write the Parquet object, send the queue message, then mark the key accepted.

The reservation happens before the writes so two concurrent first attempts
cannot both enqueue. The object key includes the event id, so repeating the
write after a crash replaces the same object. The queue message can still be
delivered twice if the process stops after the send and before the status
update. The scorer in milestone 4 therefore treats the event id as its own
idempotency key.
"""

from datetime import UTC, datetime
from typing import Protocol

from pydantic import ValidationError

from fraud_risk.auth import api_key_matches
from fraud_risk.ingest.parquet_event import event_object_key, event_to_parquet_bytes
from fraud_risk.ingest.schema import IngestRequest, IngestResult


class TenantDirectory(Protocol):
    def key_hash_for(self, tenant_id: str) -> str | None:
        """Return the stored key hash, or None when the tenant is unknown."""


class IdempotencyStore(Protocol):
    def reserve(self, tenant_id: str, event_id: str) -> str:
        """Reserve the event.

        Returns ``"new"`` when this caller owns the first attempt, ``"pending"``
        when an earlier attempt reserved the key and did not finish, and
        ``"accepted"`` when the event was already recorded.
        """

    def mark_accepted(self, tenant_id: str, event_id: str) -> None:
        """Record that the object and the queue message were written."""


class ObjectStore(Protocol):
    def put_bytes(self, key: str, body: bytes) -> None:
        """Write ``body`` at ``key``, replacing any previous object."""


class EventQueue(Protocol):
    def send(self, body: str) -> None:
        """Enqueue one JSON message."""


def ingest_event(
    payload: object,
    api_key: str | None,
    *,
    tenants: TenantDirectory,
    idempotency: IdempotencyStore,
    objects: ObjectStore,
    queue: EventQueue,
    now: datetime | None = None,
) -> IngestResult:
    """Validate, authenticate, and record one event."""
    if not api_key:
        return IngestResult(status_code=401, error="missing API key")
    try:
        event = IngestRequest.model_validate(payload)
    except ValidationError as exc:
        return IngestResult(status_code=400, error=_validation_message(exc))

    stored_hash = tenants.key_hash_for(event.tenant_id)
    if stored_hash is None or not api_key_matches(api_key, stored_hash):
        # Same status for an unknown tenant and a wrong key, so a caller
        # cannot probe which tenant ids exist.
        return IngestResult(status_code=401, error="invalid API key")

    state = idempotency.reserve(event.tenant_id, event.event_id)
    if state == "accepted":
        return IngestResult(
            status_code=200,
            event_id=event.event_id,
            tenant_id=event.tenant_id,
            duplicate=True,
        )

    ingested_at = now if now is not None else datetime.now(UTC)
    key = event_object_key(event.tenant_id, ingested_at, event.event_id)
    objects.put_bytes(key, event_to_parquet_bytes(event, ingested_at))
    queue.send(event.model_dump_json())
    idempotency.mark_accepted(event.tenant_id, event.event_id)
    return IngestResult(
        status_code=202,
        event_id=event.event_id,
        tenant_id=event.tenant_id,
        duplicate=False,
    )


def _validation_message(exc: ValidationError) -> str:
    first = exc.errors()[0]
    location = ".".join(str(part) for part in first["loc"]) or "body"
    return f"{location}: {first['msg']}"
