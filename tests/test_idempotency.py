from datetime import datetime, timezone

import pytest

from services.idempotency import content_key, source_native_key, source_record_key


def test_source_native_key_is_provider_independent() -> None:
    assert source_native_key(source="gmail", source_record_id="message-123") == (
        "source-native:gmail:message-123"
    )


def test_source_record_key_normalizes_time_to_utc() -> None:
    value = source_record_key(
        source="calendar",
        source_record_id="event-123",
        source_original_time=datetime(2026, 7, 12, 12, tzinfo=timezone.utc),
    )

    assert value == "source-record:calendar:event-123:2026-07-12T12:00:00Z"


def test_content_key_uses_logical_reference_not_provider_storage() -> None:
    value = content_key(
        source="manual-import",
        sha256="abc123",
        source_original_time=datetime(2026, 7, 12, tzinfo=timezone.utc),
        original_ref="core://originals/manual-imports/example.md",
    )

    assert "s3://" not in value
    assert value.endswith("original:core://originals/manual-imports/example.md")


def test_content_key_requires_a_logical_reference() -> None:
    with pytest.raises(ValueError, match="core://"):
        content_key(
            source="manual-import",
            sha256="abc123",
            source_original_time=datetime(2026, 7, 12, tzinfo=timezone.utc),
            original_ref="s3://bucket/originals/example.md",
        )
