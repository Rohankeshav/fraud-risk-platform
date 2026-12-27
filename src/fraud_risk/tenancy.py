"""Tenant settings updates. A tenant can change only its own row."""

from fraud_risk.auth import api_key_matches
from fraud_risk.ingest.service import TenantDirectory
from fraud_risk.scoring.decision import TenantSettings


def update_settings(
    *,
    tenant_id: str,
    api_key: str | None,
    settings: TenantSettings,
    tenants: TenantDirectory,
    store: dict[str, TenantSettings],
) -> tuple[int, dict[str, str]]:
    """Replace one tenant's settings after checking that tenant's API key."""
    if not api_key:
        return 401, {"error": "missing API key"}
    stored_hash = tenants.key_hash_for(tenant_id)
    if stored_hash is None or not api_key_matches(api_key, stored_hash):
        return 401, {"error": "invalid API key"}
    if settings.threshold is not None and not 0 <= settings.threshold <= 1:
        return 400, {"error": "threshold must be between 0 and 1"}
    if settings.amount_review_at is not None and settings.amount_review_at < 0:
        return 400, {"error": "amount_review_at must be >= 0"}
    store[tenant_id] = settings
    return 200, {"tenant_id": tenant_id}
