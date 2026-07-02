from datetime import datetime, timezone

import pytest

from services.event_writer.protected_s3_write import (
    CHECKSUM_ALGORITHM,
    OBJECT_LOCK_MODE,
    SSE_ALGORITHM,
    build_protected_put_request,
)
from services.event_writer.s3_event_write import IF_NONE_MATCH_HEADER


def test_protected_put_request_includes_lock_checksum_and_kms_headers() -> None:
    now = datetime(2026, 6, 18, 12, 0, tzinfo=timezone.utc)

    request = build_protected_put_request(
        bucket="pios-core-pilot-example-abc12345",
        key="events/year=2026/month=06/day=18/source=test/01JY.json",
        body=b"{}",
        content_type="application/json",
        kms_key_id="arn:aws:kms:eu-north-1:123456789012:key/events",
        retention_days=90,
        now=now,
        metadata={"event-id": "01JY"},
    )
    kwargs = request.as_boto3_kwargs()

    assert kwargs["IfNoneMatch"] == IF_NONE_MATCH_HEADER
    assert kwargs["ServerSideEncryption"] == SSE_ALGORITHM
    assert kwargs["SSEKMSKeyId"] == "arn:aws:kms:eu-north-1:123456789012:key/events"
    assert kwargs["ObjectLockMode"] == OBJECT_LOCK_MODE
    assert kwargs["ObjectLockRetainUntilDate"].isoformat() == "2026-09-17T12:00:00+00:00"
    assert kwargs["ChecksumAlgorithm"] == CHECKSUM_ALGORITHM
    assert kwargs["Metadata"] == {"event-id": "01JY"}


def test_protected_put_request_allows_originals_prefix() -> None:
    request = build_protected_put_request(
        bucket="pios-core-pilot-example-abc12345",
        key="originals/inbox/file.txt",
        body=b"hello",
        content_type="text/plain",
        kms_key_id="arn:aws:kms:eu-north-1:123456789012:key/originals",
        retention_days=90,
        now=datetime(2026, 6, 18, tzinfo=timezone.utc),
    )

    assert request.key == "originals/inbox/file.txt"


def test_protected_put_request_rejects_unprotected_prefixes() -> None:
    with pytest.raises(ValueError, match="originals/ and events/"):
        build_protected_put_request(
            bucket="pios-core-pilot-example-abc12345",
            key="derived/history/index.html",
            body=b"html",
            content_type="text/html",
            kms_key_id="arn:aws:kms:eu-north-1:123456789012:key/derived",
            retention_days=90,
            now=datetime(2026, 6, 18, tzinfo=timezone.utc),
        )


def test_protected_put_request_rejects_non_positive_retention() -> None:
    with pytest.raises(ValueError, match="retention_days"):
        build_protected_put_request(
            bucket="pios-core-pilot-example-abc12345",
            key="events/year=2026/month=06/day=18/source=test/01JY.json",
            body=b"{}",
            content_type="application/json",
            kms_key_id="arn:aws:kms:eu-north-1:123456789012:key/events",
            retention_days=0,
            now=datetime(2026, 6, 18, tzinfo=timezone.utc),
        )
