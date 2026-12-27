"""Write the same events in the two layouts the Athena comparison uses.

``before`` is one unpartitioned JSON-lines object. ``after`` is partitioned
Parquet, which is what ingestion writes. A local byte count of these files is
not an Athena scan measurement. Athena bytes scanned are recorded only after
the queries in ``sql/`` have run in the workgroup.
"""

import json
from datetime import datetime
from pathlib import Path

from fraud_risk.ingest.parquet_event import event_object_key, event_to_parquet_bytes
from fraud_risk.ingest.schema import IngestRequest


def write_comparison_layouts(
    events: list[tuple[IngestRequest, str]],
    output_dir: Path,
) -> dict[str, int]:
    """Write both layouts and return local file sizes in bytes.

    Each item is an event and the UTC date string ``YYYY-MM-DD`` used as the
    partition. The returned sizes are local file sizes.
    """
    before_dir = output_dir / "before"
    after_dir = output_dir / "after"
    before_dir.mkdir(parents=True, exist_ok=True)
    json_path = before_dir / "events.jsonl"
    with json_path.open("w", encoding="utf-8") as handle:
        for event, day in events:
            record = event.model_dump()
            record["dt"] = day
            handle.write(json.dumps(record) + "\n")

    parquet_bytes = 0
    for event, day in events:
        ingested_at = datetime.fromisoformat(f"{day}T00:00:00+00:00")
        key = event_object_key(event.tenant_id, ingested_at, event.event_id)
        path = after_dir / key
        path.parent.mkdir(parents=True, exist_ok=True)
        body = event_to_parquet_bytes(event, ingested_at)
        path.write_bytes(body)
        parquet_bytes += len(body)

    return {
        "before_json_bytes": json_path.stat().st_size,
        "after_parquet_bytes": parquet_bytes,
        "after_file_count": len(events),
    }
