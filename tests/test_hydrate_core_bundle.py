import json
from datetime import datetime, timezone

import pytest

from scripts.build_core_export_manifest import build_core_export_manifest
from scripts.hydrate_core_bundle import (
    build_hydration_plan,
    build_put_object_command,
    hydrate_core_bundle,
    parse_zone_key,
)


ZONE_KEYS = {
    "originals": "arn:aws:kms:us-east-1:123456789012:key/originals",
    "events": "arn:aws:kms:us-east-1:123456789012:key/events",
    "derived": "arn:aws:kms:us-east-1:123456789012:key/derived",
}


def write_bundle(tmp_path):
    bundle_dir = tmp_path / "bundle_test"
    (bundle_dir / "objects" / "originals").mkdir(parents=True)
    (bundle_dir / "objects" / "events").mkdir(parents=True)
    (bundle_dir / "objects" / "derived").mkdir(parents=True)
    (bundle_dir / "objects" / "originals" / "source.md").write_text("# Source\n")
    (bundle_dir / "objects" / "events" / "event.json").write_text("{}\n")
    (bundle_dir / "objects" / "derived" / "detail.md").write_text("Detail\n")
    manifest = build_core_export_manifest(
        bundle_id="bundle_test",
        owner_id="owner_example",
        owner_slug="example",
        source_bucket="source-bucket",
        objects=[
            {
                "zone": "originals",
                "key": "originals/source.md",
                "version_id": "version-1",
                "sha256": "sha-original",
            },
            {
                "zone": "events",
                "key": "events/event.json",
                "version_id": "version-2",
                "sha256": "sha-event",
            },
            {
                "zone": "derived",
                "key": "derived/detail.md",
                "version_id": "version-3",
                "sha256": "sha-derived",
            },
        ],
        created_at=datetime(2026, 6, 21, tzinfo=timezone.utc),
    )
    (bundle_dir / "manifest.json").write_text(json.dumps(manifest))
    return bundle_dir


def test_parse_zone_key() -> None:
    assert parse_zone_key("events=key-id") == ("events", "key-id")
    with pytest.raises(ValueError, match="invalid zone"):
        parse_zone_key("bad=key-id")


def test_hydration_preview_makes_zero_aws_calls(tmp_path) -> None:
    plan = build_hydration_plan(
        bundle_dir=write_bundle(tmp_path),
        destination_bucket="destination-bucket",
        zone_kms_keys=ZONE_KEYS,
        retention_days=90,
        retention_buffer_days=1,
        profile="example-profile",
        region="us-east-1",
    )

    assert plan["status"] == "preview_only"
    assert plan["aws_calls"] == 0
    assert plan["object_count"] == 3
    assert plan["authorization_required"] == "confirm_destination_hydration"
    protected = [item for item in plan["planned_objects"] if item["protected"]]
    assert len(protected) == 2
    assert all(item["retain_until"] for item in protected)


def test_protected_put_command_uses_destination_key_lock_and_if_none_match(tmp_path) -> None:
    command = build_put_object_command(
        bucket="destination-bucket",
        key="originals/source.md",
        body_path=tmp_path / "source.md",
        zone="originals",
        kms_key_id=ZONE_KEYS["originals"],
        retain_until=datetime(2026, 9, 20, tzinfo=timezone.utc),
        metadata='{"source-bundle-id":"bundle_test"}',
        profile="example-profile",
        region="us-east-1",
    )

    assert "--ssekms-key-id" in command
    assert ZONE_KEYS["originals"] in command
    assert "--object-lock-mode" in command
    assert "GOVERNANCE" in command
    assert "--if-none-match" in command
    assert "*" in command


def test_confirmed_hydration_rejects_same_bucket_without_test_override(tmp_path) -> None:
    with pytest.raises(ValueError, match="destination bucket equals source bucket"):
        hydrate_core_bundle(
            bundle_dir=write_bundle(tmp_path),
            destination_bucket="source-bucket",
            zone_kms_keys=ZONE_KEYS,
            retention_days=90,
            retention_buffer_days=1,
            profile=None,
            region=None,
            allow_same_bucket_test=False,
        )
