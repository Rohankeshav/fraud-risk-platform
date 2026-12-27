"""The local dashboard stays a local page and does not embed a key."""

from pathlib import Path


def test_dashboard_does_not_embed_a_secret_or_claim_hosting() -> None:
    html = Path("dashboard/index.html").read_text(encoding="utf-8")
    assert "not hosted on CloudFront" in html
    assert "x-api-key" in html
    assert "tenant-north" in html
    assert "AKIA" not in html
