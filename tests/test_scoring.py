"""Scoring uses the training features and stores one decision per event."""

import json
from pathlib import Path

import joblib
from ingest_fakes import MemoryTenants

from fraud_risk.auth import hash_api_key
from fraud_risk.generate import event_id_for_source_row
from fraud_risk.ingest.schema import IngestRequest
from fraud_risk.model.train import train_from_csv
from fraud_risk.schema import COMPONENT_COLUMNS
from fraud_risk.scoring.decision import TenantSettings, score_event
from fraud_risk.scoring.store import MemoryDecisionStore, MemorySettingsStore
from fraud_risk.scoring.worker import read_decision, score_queue_message


def _train_artifact(tmp_path: Path) -> dict:
    rows = []
    header = ["Time", *COMPONENT_COLUMNS, "Amount", "Class"]
    lines = [",".join(header)]
    for index in range(80):
        fraud = index % 11 == 0
        components = ["6" if fraud else "0"] + ["0"] * 27
        amount = "90" if fraud else "8"
        label = "1" if fraud else "0"
        lines.append(",".join([str(index), *components, amount, label]))
        rows.append(index)
    data_path = tmp_path / "synthetic.csv"
    data_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    artifact_dir = tmp_path / "artifacts"
    train_from_csv(data_path, artifact_dir)
    artifact = joblib.load(artifact_dir / "model.joblib")
    assert isinstance(artifact, dict)
    return artifact


def _event(**overrides: object) -> IngestRequest:
    payload = {
        "event_id": event_id_for_source_row(3),
        "tenant_id": "tenant-north",
        "time_seconds": 70,
        "components": [6.0] + [0.0] * 27,
        "amount": 90.0,
        "class_label": 0,
    }
    payload.update(overrides)
    return IngestRequest.model_validate(payload)


def test_score_ignores_the_label_and_records_latency(tmp_path: Path) -> None:
    artifact = _train_artifact(tmp_path)
    labeled_fraud = score_event(_event(class_label=1), artifact)
    labeled_ok = score_event(_event(class_label=0), artifact)
    assert labeled_fraud.score == labeled_ok.score
    assert labeled_fraud.decision == labeled_ok.decision
    assert labeled_fraud.latency_ms >= 0
    assert labeled_fraud.reasons


def test_tenant_amount_rule_can_force_review(tmp_path: Path) -> None:
    artifact = _train_artifact(tmp_path)
    decision = score_event(
        _event(amount=5, components=[0.0] * 28, time_seconds=1),
        artifact,
        TenantSettings(threshold=1.1, amount_review_at=5),
    )
    assert decision.decision == "review"
    assert any("tenant review amount" in reason for reason in decision.reasons)


def test_queue_retry_stores_one_decision(tmp_path: Path) -> None:
    artifact = _train_artifact(tmp_path)
    decisions = MemoryDecisionStore()
    settings = MemorySettingsStore()
    body = _event().model_dump_json()
    first = score_queue_message(body, artifact=artifact, decisions=decisions, settings=settings)
    second = score_queue_message(body, artifact=artifact, decisions=decisions, settings=settings)
    assert first == "stored"
    assert second == "duplicate"
    assert len(decisions.items) == 1


def test_read_returns_only_the_authenticated_tenant(tmp_path: Path) -> None:
    artifact = _train_artifact(tmp_path)
    decisions = MemoryDecisionStore()
    score_queue_message(
        _event().model_dump_json(),
        artifact=artifact,
        decisions=decisions,
        settings=MemorySettingsStore(),
    )
    tenants = MemoryTenants(
        {
            "tenant-north": hash_api_key("north-key"),
            "tenant-south": hash_api_key("south-key"),
        }
    )
    status, body = read_decision(
        tenant_id="tenant-north",
        event_id=_event().event_id,
        api_key="north-key",
        tenants=tenants,
        decisions=decisions,
    )
    assert status == 200
    assert body["event_id"] == _event().event_id
    assert "class_label" not in body

    other_status, _other = read_decision(
        tenant_id="tenant-south",
        event_id=_event().event_id,
        api_key="south-key",
        tenants=tenants,
        decisions=decisions,
    )
    assert other_status == 404

    bad_status, _bad = read_decision(
        tenant_id="tenant-north",
        event_id=_event().event_id,
        api_key="south-key",
        tenants=tenants,
        decisions=decisions,
    )
    assert bad_status == 401
    assert json.loads(_event().model_dump_json())["class_label"] == 0
