"""Lambda handlers for the SQS scorer and the decision read API."""

import json
import os
from functools import lru_cache
from typing import Any

import boto3
import joblib

from fraud_risk.ingest.aws_adapters import DynamoTenantDirectory
from fraud_risk.scoring.store import DynamoDecisionStore, DynamoSettingsStore
from fraud_risk.scoring.worker import read_decision, score_queue_message


@lru_cache(maxsize=1)
def load_artifact() -> dict[str, Any]:
    """Load the model once per Lambda container from S3."""
    bucket = os.environ["MODEL_BUCKET"]
    key = os.environ.get("MODEL_KEY", "models/model.joblib")
    path = "/tmp/model.joblib"
    boto3.client("s3").download_file(bucket, key, path)
    artifact = joblib.load(path)
    if not isinstance(artifact, dict):
        raise RuntimeError("model artifact is not the dictionary written by training")
    return artifact


def score_handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    """SQS event source. A failed record is reported so SQS can retry it."""
    del context
    artifact = load_artifact()
    decisions = DynamoDecisionStore(os.environ["DECISIONS_TABLE"])
    settings = DynamoSettingsStore(os.environ["TENANT_SETTINGS_TABLE"])
    failures: list[dict[str, str]] = []
    for record in event.get("Records", []):
        try:
            score_queue_message(
                record["body"],
                artifact=artifact,
                decisions=decisions,
                settings=settings,
            )
        except Exception:
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


def read_handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    """HTTP API ``GET /decisions/{event_id}``."""
    del context
    headers = {str(key).lower(): str(value) for key, value in (event.get("headers") or {}).items()}
    tenant_id = headers.get("x-tenant-id", "")
    event_id = (event.get("pathParameters") or {}).get("event_id", "")
    status, body = read_decision(
        tenant_id=tenant_id,
        event_id=event_id,
        api_key=headers.get("x-api-key"),
        tenants=DynamoTenantDirectory(os.environ["TENANTS_TABLE"]),
        decisions=DynamoDecisionStore(os.environ["DECISIONS_TABLE"]),
    )
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body),
    }
