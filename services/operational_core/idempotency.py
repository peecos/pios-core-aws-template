from __future__ import annotations


def source_native_key(*, source: str, source_record_id: str) -> str:
    if not source or not source_record_id:
        raise ValueError("source and source_record_id are required")
    return f"source-native:{source}:{source_record_id}"
