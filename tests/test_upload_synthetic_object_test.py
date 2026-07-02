from datetime import datetime, timezone
from pathlib import Path

from scripts.upload_synthetic_object_test import (
    build_aws_cli_put_object_command,
    build_synthetic_upload_requests,
)


def test_upload_requests_match_protected_write_shape() -> None:
    original_request, event_request, event = build_synthetic_upload_requests(
        bucket="pios-core-pilot-example-abc12345",
        originals_kms_key_id="arn:aws:kms:us-east-1:123456789012:key/originals",
        events_kms_key_id="arn:aws:kms:us-east-1:123456789012:key/events",
        retention_days=90,
        owner_id="owner_example",
        event_id="01JY0000000000000000000000",
        source="synthetic-object-test",
        occurred_time=datetime(2026, 6, 20, 16, 30, tzinfo=timezone.utc),
        recorded_time=datetime(2026, 6, 20, 16, 30, tzinfo=timezone.utc),
    )

    assert original_request.key == "originals/synthetic/2026/06/20/synthetic-original.txt"
    assert event_request.key == (
        "events/year=2026/month=06/day=20/source=synthetic-object-test/"
        "01JY0000000000000000000000.json"
    )
    assert original_request.retain_until.isoformat() == "2026-09-19T16:30:00+00:00"
    assert event["original_ref"] == (
        "s3://pios-core-pilot-example-abc12345/"
        "originals/synthetic/2026/06/20/synthetic-original.txt"
    )


def test_aws_cli_put_object_command_contains_required_guards() -> None:
    original_request, _, _ = build_synthetic_upload_requests(
        bucket="pios-core-pilot-example-abc12345",
        originals_kms_key_id="arn:aws:kms:us-east-1:123456789012:key/originals",
        events_kms_key_id="arn:aws:kms:us-east-1:123456789012:key/events",
        retention_days=90,
        owner_id="owner_example",
        event_id="01JY0000000000000000000000",
        source="synthetic-object-test",
        occurred_time=datetime(2026, 6, 20, 16, 30, tzinfo=timezone.utc),
        recorded_time=datetime(2026, 6, 20, 16, 30, tzinfo=timezone.utc),
    )

    command = build_aws_cli_put_object_command(
        request=original_request,
        body_path=Path("/tmp/body"),
        profile="example-profile",
        region="us-east-1",
    )

    assert command[:6] == ["aws", "--profile", "example-profile", "--region", "us-east-1", "s3api"]
    assert "--if-none-match" in command
    assert "*" in command
    assert "--server-side-encryption" in command
    assert "aws:kms" in command
    assert "--ssekms-key-id" in command
    assert "arn:aws:kms:us-east-1:123456789012:key/originals" in command
    assert "--object-lock-mode" in command
    assert "GOVERNANCE" in command
    assert "--object-lock-retain-until-date" in command
    assert "2026-09-19T16:30:00+00:00" in command
    assert "--checksum-algorithm" in command
    assert "SHA256" in command
