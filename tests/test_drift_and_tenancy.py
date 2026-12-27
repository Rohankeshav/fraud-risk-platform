"""Drift detection and tenant isolation."""

import pytest
from ingest_fakes import MemoryTenants

from fraud_risk.auth import hash_api_key
from fraud_risk.drift import check_drift, column_reference
from fraud_risk.scoring.decision import TenantSettings
from fraud_risk.tenancy import update_settings


def test_shifted_amount_is_reported_as_drift() -> None:
    reference = [
        column_reference("amount", [10, 11, 9, 10, 12, 8]),
        column_reference("V1", [0, 0.1, -0.1, 0, 0.2, -0.2]),
    ]
    stable = check_drift(reference, {"amount": [10, 10, 11], "V1": [0, 0.1, -0.1]})
    shifted = check_drift(reference, {"amount": [40, 41, 39], "V1": [0, 0.1, -0.1]})
    assert stable.drifted is False
    assert shifted.drifted is True
    assert shifted.findings[0].startswith("amount ")


def test_one_tenant_cannot_change_another_tenants_settings() -> None:
    tenants = MemoryTenants(
        {
            "tenant-north": hash_api_key("north-key"),
            "tenant-south": hash_api_key("south-key"),
        }
    )
    store: dict[str, TenantSettings] = {}
    denied = update_settings(
        tenant_id="tenant-south",
        api_key="north-key",
        settings=TenantSettings(threshold=0.2),
        tenants=tenants,
        store=store,
    )
    allowed = update_settings(
        tenant_id="tenant-north",
        api_key="north-key",
        settings=TenantSettings(threshold=0.2, amount_review_at=100),
        tenants=tenants,
        store=store,
    )
    assert denied[0] == 401
    assert allowed[0] == 200
    assert "tenant-south" not in store
    assert store["tenant-north"].threshold == 0.2


def test_invalid_threshold_is_rejected() -> None:
    tenants = MemoryTenants({"tenant-north": hash_api_key("north-key")})
    status, body = update_settings(
        tenant_id="tenant-north",
        api_key="north-key",
        settings=TenantSettings(threshold=1.5),
        tenants=tenants,
        store={},
    )
    assert status == 400
    assert "threshold" in body["error"]


def test_drift_requires_recent_values() -> None:
    reference = [column_reference("amount", [1, 2, 3])]
    with pytest.raises(ValueError, match="no recent values"):
        check_drift(reference, {})
