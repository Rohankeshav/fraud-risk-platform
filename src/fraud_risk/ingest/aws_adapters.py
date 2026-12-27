"""boto3 adapters used by the Lambda handler.

Tests do not import this module's clients. They pass in-memory stores to
``ingest_event`` instead, so the acceptance rules can be checked without AWS.
"""

import os
from typing import Any

import boto3
from botocore.exceptions import ClientError


class DynamoTenantDirectory:
    """Reads ``api_key_hash`` from the tenants table. Partition key: tenant_id."""

    def __init__(self, table_name: str, dynamodb: Any | None = None) -> None:
        resource = dynamodb if dynamodb is not None else boto3.resource("dynamodb")
        self._table = resource.Table(table_name)

    def key_hash_for(self, tenant_id: str) -> str | None:
        response = self._table.get_item(Key={"tenant_id": tenant_id})
        item = response.get("Item")
        if not item:
            return None
        value = item.get("api_key_hash")
        return str(value) if value else None


class DynamoIdempotencyStore:
    """Conditional writes on ``idempotency_key`` = ``tenant_id#event_id``."""

    def __init__(self, table_name: str, dynamodb: Any | None = None) -> None:
        resource = dynamodb if dynamodb is not None else boto3.resource("dynamodb")
        self._table = resource.Table(table_name)

    def reserve(self, tenant_id: str, event_id: str) -> str:
        key = _idempotency_key(tenant_id, event_id)
        try:
            self._table.put_item(
                Item={"idempotency_key": key, "status": "pending"},
                ConditionExpression="attribute_not_exists(idempotency_key)",
            )
            return "new"
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
        response = self._table.get_item(Key={"idempotency_key": key})
        item = response.get("Item") or {}
        if item.get("status") == "accepted":
            return "accepted"
        return "pending"

    def mark_accepted(self, tenant_id: str, event_id: str) -> None:
        self._table.update_item(
            Key={"idempotency_key": _idempotency_key(tenant_id, event_id)},
            UpdateExpression="SET #status = :accepted",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={":accepted": "accepted"},
        )


class S3ObjectStore:
    def __init__(self, bucket: str, client: Any | None = None) -> None:
        self._bucket = bucket
        self._client = client if client is not None else boto3.client("s3")

    def put_bytes(self, key: str, body: bytes) -> None:
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=body,
            ContentType="application/vnd.apache.parquet",
        )


class SqsEventQueue:
    def __init__(self, queue_url: str, client: Any | None = None) -> None:
        self._queue_url = queue_url
        self._client = client if client is not None else boto3.client("sqs")

    def send(self, body: str) -> None:
        self._client.send_message(QueueUrl=self._queue_url, MessageBody=body)


def adapters_from_environment() -> tuple[
    DynamoTenantDirectory, DynamoIdempotencyStore, S3ObjectStore, SqsEventQueue
]:
    """Build the AWS adapters from the Lambda environment variables."""
    return (
        DynamoTenantDirectory(_required_env("TENANTS_TABLE")),
        DynamoIdempotencyStore(_required_env("IDEMPOTENCY_TABLE")),
        S3ObjectStore(_required_env("EVENTS_BUCKET")),
        SqsEventQueue(_required_env("EVENTS_QUEUE_URL")),
    )


def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"missing environment variable {name}")
    return value


def _idempotency_key(tenant_id: str, event_id: str) -> str:
    return f"{tenant_id}#{event_id}"
