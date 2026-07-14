from __future__ import annotations

from datetime import datetime, timezone


def _utc_timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def source_native_key(*, source: str, source_record_id: str) -> str:
    if not source or not source_record_id:
        raise ValueError("source and source_record_id are required")
    return f"source-native:{source}:{source_record_id}"


def source_record_key(
    *, source: str, source_record_id: str, source_original_time: datetime
) -> str:
    if not source or not source_record_id:
        raise ValueError("source and source_record_id are required")
    return f"source-record:{source}:{source_record_id}:{_utc_timestamp(source_original_time)}"


def content_key(
    *, source: str, sha256: str, source_original_time: datetime, original_ref: str
) -> str:
    if not source or not sha256 or not original_ref.startswith("core://"):
        raise ValueError("source, sha256, and a core:// original_ref are required")
    return (
        f"content:{source}:sha256:{sha256}:"
        f"occurred:{_utc_timestamp(source_original_time)}:original:{original_ref}"
    )
