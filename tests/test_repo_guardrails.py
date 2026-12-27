"""Checks that the milestone 1 tree keeps data, secrets, and costly resources out."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TERRAFORM = ROOT / "infra" / "terraform"

# These are the resource types the cost rules forbid. The test looks for a
# resource block, so a comment that names the type does not fail the test.
FORBIDDEN_RESOURCES = (
    'resource "aws_nat_gateway"',
    'resource "aws_lb"',
    'resource "aws_instance"',
    'resource "aws_kinesis_stream"',
    'resource "aws_kinesis_firehose_delivery_stream"',
    'resource "aws_msk_cluster"',
    'resource "aws_redshift_cluster"',
    'resource "aws_sagemaker_endpoint"',
)


def test_gitignore_covers_data_secrets_and_terraform_state() -> None:
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for required in ("data/", ".env", ".terraform/", "*.tfstate"):
        assert required in text


def test_budget_configuration_matches_the_milestone_rules() -> None:
    budget = (TERRAFORM / "budget.tf").read_text(encoding="utf-8")
    locals_text = (TERRAFORM / "locals.tf").read_text(encoding="utf-8")
    assert 'resource "aws_budgets_budget" "account"' in budget
    assert "include_credit = false" in budget
    assert 'notification_type          = "ACTUAL"' in budget
    assert 'threshold_type             = "ABSOLUTE_VALUE"' in budget
    assert 'project     = "p9"' in locals_text
    assert "low_alert_usd  = 5" in locals_text
    assert "high_alert_usd = 20" in locals_text


def test_ingest_tables_use_provisioned_capacity() -> None:
    ingest = (TERRAFORM / "ingest.tf").read_text(encoding="utf-8")
    assert ingest.count('billing_mode = "PROVISIONED"') == 2
    assert "PAY_PER_REQUEST" not in ingest
    assert 'route_key = "POST /events"' in ingest
    assert "aws_sqs_queue" in ingest


def test_terraform_does_not_declare_forbidden_resources() -> None:
    combined = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(TERRAFORM.glob("*.tf"))
    )
    for forbidden in FORBIDDEN_RESOURCES:
        assert forbidden not in combined
