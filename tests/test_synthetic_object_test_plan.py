from datetime import datetime, timezone

from scripts.build_synthetic_object_test import build_synthetic_object_test_plan


def test_synthetic_object_plan_builds_original_and_event_requests() -> None:
    plan = build_synthetic_object_test_plan(
        bucket="pios-core-pilot-example-abc12345",
        originals_kms_key_id="arn:aws:kms:eu-north-1:123456789012:key/originals",
        events_kms_key_id="arn:aws:kms:eu-north-1:123456789012:key/events",
        occurred_time=datetime(2026, 6, 18, 12, 0, tzinfo=timezone.utc),
        recorded_time=datetime(2026, 6, 18, 12, 5, tzinfo=timezone.utc),
    )

    assert plan["status"] == "dry_run_only"
    assert plan["aws_calls"] == 0
    assert len(plan["writes"]) == 2

    original_write, event_write = plan["writes"]
    assert original_write["name"] == "synthetic_original"
    assert original_write["key"] == "originals/synthetic/2026/06/18/synthetic-original.txt"
    assert original_write["kms_key_id"].endswith(":key/originals")
    assert original_write["if_none_match"] == "*"
    assert original_write["object_lock_mode"] == "GOVERNANCE"
    assert original_write["checksum_algorithm"] == "SHA256"
    assert original_write["object_lock_retain_until"] == "2026-09-17T12:05:00+00:00"

    assert event_write["name"] == "synthetic_event"
    assert event_write["key"] == (
        "events/year=2026/month=06/day=18/source=synthetic-object-test/"
        "01JY0000000000000000000000.json"
    )
    assert event_write["kms_key_id"].endswith(":key/events")
    assert event_write["if_none_match"] == "*"
    assert event_write["object_lock_mode"] == "GOVERNANCE"
    assert event_write["checksum_algorithm"] == "SHA256"


def test_synthetic_event_preview_links_to_original_ref() -> None:
    plan = build_synthetic_object_test_plan(
        bucket="pios-core-pilot-example-abc12345",
        originals_kms_key_id="arn:aws:kms:eu-north-1:123456789012:key/originals",
        events_kms_key_id="arn:aws:kms:eu-north-1:123456789012:key/events",
        occurred_time=datetime(2026, 6, 18, 12, 0, tzinfo=timezone.utc),
    )

    event = plan["event_preview"]
    assert event["schema_version"] == "event_envelope_v1"
    assert event["event_type"] == "file_uploaded"
    assert event["actor"] == "system:synthetic-object-test"
    assert event["synthetic"] is True
    assert event["original_ref"] == (
        "s3://pios-core-pilot-example-abc12345/"
        "originals/synthetic/2026/06/18/synthetic-original.txt"
    )
    assert event["source_original_time"] == "2026-06-18T12:00:00Z"
    assert event["occurred_time"] == "2026-06-18T12:00:00Z"
    assert event["recorded_time"] == "2026-06-18T12:00:00Z"
