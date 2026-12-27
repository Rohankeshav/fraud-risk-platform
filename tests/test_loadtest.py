"""Load-test helpers. No deployed endpoint is called."""

import pytest

from fraud_risk.loadtest import main, percentile, summarize


def test_percentiles_use_the_observed_samples() -> None:
    values = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert percentile(values, 0.5) == 30.0
    summary = summarize(values, elapsed_seconds=1.0)
    assert summary["throughput_per_second"] == 5.0
    assert summary["p50_ms"] == 30.0


def test_load_test_without_a_deployed_url_exits(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        main([])
    assert caught.value.code == 2
    assert "No throughput or latency percentile is available" in capsys.readouterr().err


def test_workflows_do_not_store_aws_keys() -> None:
    from pathlib import Path

    deploy = Path(".github/workflows/deploy.yml").read_text(encoding="utf-8")
    assert "role-to-assume" in deploy
    assert "aws-access-key-id" not in deploy
    assert "AWS_SECRET_ACCESS_KEY" not in deploy
