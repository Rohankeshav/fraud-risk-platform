"""Ingestion rules, checked without AWS."""

import io
import json
from datetime import UTC, datetime

import pyarrow.parquet as pq
import pytest
from ingest_fakes import MemoryIdempotency, MemoryObjects, MemoryQueue, MemoryTenants

from fraud_risk.auth import api_key_matches, hash_api_key
from fraud_risk.generate import event_id_for_source_row
from fraud_risk.ingest.handler import handle_api_event
from fraud_risk.ingest.parquet_event import event_object_key
from fraud_risk.ingest.schema import IngestRequest
from fraud_risk.ingest.service import ingest_event

API_KEY = "test-tenant-key"
TENANT = "tenant-north"
NOW = datetime(2013, 9, 1, 12, 0, tzinfo=UTC)


def _payload(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "event_id": event_id_for_source_row(7),
        "tenant_id": TENANT,
        "time_seconds": 10,
        "components": [0.0] * 28,
        "amount": 12.5,
        "class_label": 1,
        "source_row": 7,
    }
    body.update(overrides)
    return body


def _stores() -> tuple[MemoryTenants, MemoryIdempotency, MemoryObjects, MemoryQueue]:
    return (
        MemoryTenants({TENANT: hash_api_key(API_KEY)}),
        MemoryIdempotency(),
        MemoryObjects(),
        MemoryQueue(),
    )


def test_hash_matches_only_the_original_key() -> None:
    stored = hash_api_key(API_KEY)
    assert api_key_matches(API_KEY, stored)
    assert not api_key_matches("other-key", stored)
    assert API_KEY not in stored


def test_first_event_is_written_once_as_parquet() -> None:
    tenants, idempotency, objects, queue = _stores()
    result = ingest_event(
        _payload(),
        API_KEY,
        tenants=tenants,
        idempotency=idempotency,
        objects=objects,
        queue=queue,
        now=NOW,
    )
    assert result.status_code == 202
    assert result.duplicate is False
    assert len(queue.messages) == 1
    key = event_object_key(TENANT, NOW, str(_payload()["event_id"]))
    assert key == f"raw/tenant_id={TENANT}/dt=2013-09-01/{_payload()['event_id']}.parquet"
    table = pq.read_table(io.BytesIO(objects.objects[key]))
    row = table.to_pylist()[0]
    assert row["amount"] == 12.5
    assert row["class_label"] == 1
    assert row["V1"] == 0.0
    assert row["tenant_id"] == TENANT


def test_retry_with_the_same_event_id_is_accepted_once() -> None:
    tenants, idempotency, objects, queue = _stores()
    kwargs = {
        "tenants": tenants,
        "idempotency": idempotency,
        "objects": objects,
        "queue": queue,
        "now": NOW,
    }
    first = ingest_event(_payload(), API_KEY, **kwargs)
    second = ingest_event(_payload(is_duplicate=True), API_KEY, **kwargs)
    assert first.status_code == 202
    assert second.status_code == 200
    assert second.duplicate is True
    assert len(queue.messages) == 1
    assert len(objects.objects) == 1


def test_same_event_id_is_independent_across_tenants() -> None:
    tenants = MemoryTenants(
        {
            "tenant-north": hash_api_key("north-key"),
            "tenant-south": hash_api_key("south-key"),
        }
    )
    idempotency = MemoryIdempotency()
    objects = MemoryObjects()
    queue = MemoryQueue()
    kwargs = {
        "tenants": tenants,
        "idempotency": idempotency,
        "objects": objects,
        "queue": queue,
        "now": NOW,
    }
    north = ingest_event(_payload(tenant_id="tenant-north"), "north-key", **kwargs)
    south = ingest_event(_payload(tenant_id="tenant-south"), "south-key", **kwargs)
    assert north.status_code == 202
    assert south.status_code == 202
    assert len(queue.messages) == 2


def test_wrong_key_and_unknown_tenant_both_return_401() -> None:
    tenants, idempotency, objects, queue = _stores()
    kwargs = {
        "tenants": tenants,
        "idempotency": idempotency,
        "objects": objects,
        "queue": queue,
    }
    wrong = ingest_event(_payload(), "wrong-key", **kwargs)
    unknown = ingest_event(_payload(tenant_id="tenant-missing"), API_KEY, **kwargs)
    missing = ingest_event(_payload(), None, **kwargs)
    assert wrong.status_code == 401
    assert unknown.status_code == 401
    assert missing.status_code == 401
    assert queue.messages == []


def test_a_tenant_key_cannot_submit_another_tenants_event() -> None:
    tenants = MemoryTenants(
        {
            "tenant-north": hash_api_key("north-key"),
            "tenant-south": hash_api_key("south-key"),
        }
    )
    queue = MemoryQueue()
    result = ingest_event(
        _payload(tenant_id="tenant-south"),
        "north-key",
        tenants=tenants,
        idempotency=MemoryIdempotency(),
        objects=MemoryObjects(),
        queue=queue,
    )
    assert result.status_code == 401
    assert queue.messages == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"amount": -1},
        {"components": [0.0] * 27},
        {"class_label": 2},
        {"event_id": "bad id"},
        {"time_seconds": float("nan")},
    ],
)
def test_invalid_events_are_rejected(overrides: dict[str, object]) -> None:
    tenants, idempotency, objects, queue = _stores()
    result = ingest_event(
        _payload(**overrides),
        API_KEY,
        tenants=tenants,
        idempotency=idempotency,
        objects=objects,
        queue=queue,
    )
    assert result.status_code == 400
    assert queue.messages == []


def test_generator_fields_are_accepted() -> None:
    event = IngestRequest.model_validate(
        _payload(is_drifted=True, drift_note="V1+5; Amount+5", class_label=0)
    )
    assert event.is_drifted is True
    assert event.drift_note == "V1+5; Amount+5"


def test_http_handler_reads_the_api_key_header() -> None:
    tenants, idempotency, objects, queue = _stores()
    response = handle_api_event(
        {
            "headers": {"X-Api-Key": API_KEY},
            "body": json.dumps(_payload()),
            "isBase64Encoded": False,
        },
        tenants=tenants,
        idempotency=idempotency,
        objects=objects,
        queue=queue,
    )
    assert response["statusCode"] == 202
    body = json.loads(response["body"])
    assert body["duplicate"] is False

    retry = handle_api_event(
        {
            "headers": {"x-api-key": API_KEY},
            "body": json.dumps(_payload()),
        },
        tenants=tenants,
        idempotency=idempotency,
        objects=objects,
        queue=queue,
    )
    assert retry["statusCode"] == 200
    assert json.loads(retry["body"])["duplicate"] is True


def test_http_handler_rejects_invalid_json() -> None:
    tenants, idempotency, objects, queue = _stores()
    response = handle_api_event(
        {"headers": {"x-api-key": API_KEY}, "body": "{", "isBase64Encoded": False},
        tenants=tenants,
        idempotency=idempotency,
        objects=objects,
        queue=queue,
    )
    assert response["statusCode"] == 400
