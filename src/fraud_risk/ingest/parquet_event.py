"""Serialize one accepted event as a Parquet file.

One event becomes one Parquet object. That is more files than a batch writer
would produce, and Athena prefers fewer, larger files. The trade is
deliberate for this milestone: the ingest path has no buffer, and a retry
must be able to rewrite the same object key without reading a shared file.
Milestone 5 measures what the partitioning and the Parquet encoding cost to
scan. A later compaction job could merge the small files; it is not part of
ingestion.
"""

import io
from datetime import datetime

import pyarrow as pa
import pyarrow.parquet as pq

from fraud_risk.ingest.schema import IngestRequest
from fraud_risk.schema import COMPONENT_COLUMNS


def event_object_key(tenant_id: str, ingested_at: datetime, event_id: str) -> str:
    """S3 key partitioned by tenant and the UTC date of ingestion.

    The dataset's ``Time`` column is seconds since the first transaction, not
    a calendar date, so the partition date is the ingest clock.
    """
    day = ingested_at.strftime("%Y-%m-%d")
    return f"raw/tenant_id={tenant_id}/dt={day}/{event_id}.parquet"


def event_to_parquet_bytes(event: IngestRequest, ingested_at: datetime) -> bytes:
    """Return a one-row Parquet file for ``event``."""
    columns: dict[str, list[object]] = {
        "event_id": [event.event_id],
        "tenant_id": [event.tenant_id],
        "time_seconds": [event.time_seconds],
        "amount": [event.amount],
        "class_label": [event.class_label],
        "source_row": [event.source_row],
        "is_drifted": [event.is_drifted],
        "drift_note": [event.drift_note],
        "ingested_at": [ingested_at.isoformat()],
    }
    for name, value in zip(COMPONENT_COLUMNS, event.components, strict=True):
        columns[name] = [value]
    table = pa.table(columns)
    buffer = io.BytesIO()
    pq.write_table(table, buffer, compression="snappy")
    return buffer.getvalue()
