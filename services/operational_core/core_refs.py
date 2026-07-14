from __future__ import annotations

CORE_ZONES = frozenset({"originals", "events", "knowledge", "derived", "system"})


def core_ref(key: str) -> str:
    normalized = key.lstrip("/")
    zone = normalized.split("/", 1)[0]
    if zone not in CORE_ZONES:
        raise ValueError(f"Core key must start with a recognized zone, got: {key}")
    return f"core://{normalized}"


def s3_storage_ref(bucket: str, key: str) -> str:
    return f"s3://{bucket}/{key}"
