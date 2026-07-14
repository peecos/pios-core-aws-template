from datetime import datetime, timezone

import pytest

from scripts.build_core_export_manifest import (
    build_core_export_manifest,
    parse_object_spec,
)


def test_parse_object_spec_requires_matching_zone_prefix() -> None:
    record = parse_object_spec(
        "events|events/year=2026/month=06/day=21/source=test/event.json|version-1|abc123"
    )

    assert record == {
        "zone": "events",
        "key": "events/year=2026/month=06/day=21/source=test/event.json",
        "version_id": "version-1",
        "sha256": "abc123",
    }


def test_parse_object_spec_rejects_wrong_prefix() -> None:
    with pytest.raises(ValueError, match="key must start"):
        parse_object_spec("events|originals/file.md|version-1")


def test_build_core_export_manifest_is_key_agnostic() -> None:
    manifest = build_core_export_manifest(
        bundle_id="bundle_2026_06_21_test",
        owner_id="owner_example",
        owner_slug="example",
        source_bucket="pios-core-pilot-example-abc12345",
        objects=[
            {
                "zone": "events",
                "key": "events/event.json",
                "version_id": "version-1",
            }
        ],
        created_at=datetime(2026, 6, 21, 0, 30, tzinfo=timezone.utc),
    )

    assert manifest["schema_version"] == "core_export_manifest_v1"
    assert manifest["bundle_type"] == "core_export_bundle"
    assert manifest["core_version"] == "0.1.0"
    assert manifest["api_versions"] == ["v1"]
    assert manifest["export_format_version"] == "1.0"
    assert manifest["created_at"] == "2026-06-21T00:30:00Z"
    assert manifest["key_posture"] == {
        "bundle_is_key_agnostic": True,
        "destination_reencrypt_required": True,
        "kms_keys_are_not_exported": True,
    }
    assert manifest["authorization"] == {
        "hydrate_destination": False,
        "decommission_source": False,
    }
    assert manifest["objects"][0]["ref"] == "core://events/event.json"
    assert manifest["objects"][0]["provenance"] == {
        "storage_ref": "s3://pios-core-pilot-example-abc12345/events/event.json",
        "source_version_id": "version-1",
    }
