"""Local comparison layouts. These sizes are not Athena measurements."""

import json
from pathlib import Path

import pytest

from fraud_risk.generate import event_id_for_source_row
from fraud_risk.ingest.schema import IngestRequest
from fraud_risk.offline.compare import main
from fraud_risk.offline.layout import write_comparison_layouts


def _event(source_row: int) -> IngestRequest:
    return IngestRequest(
        event_id=event_id_for_source_row(source_row),
        tenant_id="tenant-north",
        time_seconds=float(source_row),
        components=tuple(0.0 for _ in range(28)),
        amount=10,
        class_label=0,
    )


def test_comparison_layouts_write_json_and_partitioned_parquet(tmp_path: Path) -> None:
    sizes = write_comparison_layouts(
        [(_event(1), "2013-09-01"), (_event(2), "2013-09-02")],
        tmp_path,
    )
    assert sizes["before_json_bytes"] > 0
    assert sizes["after_parquet_bytes"] > 0
    assert sizes["after_file_count"] == 2
    lines = (tmp_path / "before" / "events.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["dt"] == "2013-09-01"
    parquet_files = list((tmp_path / "after").rglob("*.parquet"))
    assert len(parquet_files) == 2
    assert any("dt=2013-09-01" in str(path) for path in parquet_files)


def test_compare_command_does_not_invent_a_scan_measurement(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main([])
    output = capsys.readouterr().out
    assert "not run" in output
    assert "No bytes-scanned number is available" in output


def test_sql_files_keep_the_label_out_of_the_feature_story() -> None:
    training = Path("sql/training_features.sql").read_text(encoding="utf-8")
    assert "class_label" in training
    assert "must not use it as a feature" in training
    workgroup = Path("infra/terraform/offline.tf").read_text(encoding="utf-8")
    assert "bytes_scanned_cutoff_per_query" in workgroup
    assert 'state               = "DISABLED"' in workgroup
