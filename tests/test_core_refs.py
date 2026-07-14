import pytest

from services.core_refs import core_ref, s3_storage_ref


def test_core_ref_preserves_the_logical_zone_and_key() -> None:
    assert core_ref("events/year=2026/event.json") == "core://events/year=2026/event.json"


def test_core_ref_rejects_a_non_core_zone() -> None:
    with pytest.raises(ValueError, match="recognized zone"):
        core_ref("tmp/event.json")


def test_s3_storage_ref_is_explicitly_physical_provenance() -> None:
    assert s3_storage_ref("owner-bucket", "events/event.json") == "s3://owner-bucket/events/event.json"
