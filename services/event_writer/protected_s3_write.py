from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from services.event_writer.s3_event_write import IF_NONE_MATCH_HEADER


PROTECTED_PREFIXES = ("originals/", "events/")
OBJECT_LOCK_MODE = "GOVERNANCE"
CHECKSUM_ALGORITHM = "SHA256"
SSE_ALGORITHM = "aws:kms"
RETENTION_WRITE_BUFFER_DAYS = 1


@dataclass(frozen=True)
class ProtectedPutObjectRequest:
    bucket: str
    key: str
    body: bytes
    content_type: str
    kms_key_id: str
    retain_until: datetime
    metadata: dict[str, str] = field(default_factory=dict)

    def as_boto3_kwargs(self) -> dict[str, Any]:
        return {
            "Bucket": self.bucket,
            "Key": self.key,
            "Body": self.body,
            "ContentType": self.content_type,
            "IfNoneMatch": IF_NONE_MATCH_HEADER,
            "ServerSideEncryption": SSE_ALGORITHM,
            "SSEKMSKeyId": self.kms_key_id,
            "ObjectLockMode": OBJECT_LOCK_MODE,
            "ObjectLockRetainUntilDate": self.retain_until,
            "ChecksumAlgorithm": CHECKSUM_ALGORITHM,
            "Metadata": self.metadata,
        }


def build_protected_put_request(
    *,
    bucket: str,
    key: str,
    body: bytes,
    content_type: str,
    kms_key_id: str,
    retention_days: int,
    now: datetime | None = None,
    metadata: dict[str, str] | None = None,
) -> ProtectedPutObjectRequest:
    if not key.startswith(PROTECTED_PREFIXES):
        raise ValueError("protected writes are only valid for originals/ and events/")
    if retention_days < 1:
        raise ValueError("retention_days must be positive")

    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    retain_until = current_time + timedelta(
        days=retention_days + RETENTION_WRITE_BUFFER_DAYS
    )
    return ProtectedPutObjectRequest(
        bucket=bucket,
        key=key,
        body=body,
        content_type=content_type,
        kms_key_id=kms_key_id,
        retain_until=retain_until,
        metadata=metadata or {},
    )
