from __future__ import annotations

import os
import time


CROCKFORD_BASE32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _encode_crockford(value: int, length: int) -> str:
    chars: list[str] = []
    for _ in range(length):
        chars.append(CROCKFORD_BASE32[value & 31])
        value >>= 5
    return "".join(reversed(chars))


def generate_ulid(timestamp_ms: int | None = None, randomness: bytes | None = None) -> str:
    """Generate a ULID string without adding a runtime dependency."""

    if timestamp_ms is None:
        timestamp_ms = int(time.time() * 1000)
    if timestamp_ms < 0 or timestamp_ms >= 2**48:
        raise ValueError("timestamp_ms must fit in 48 bits")

    random_bytes = randomness if randomness is not None else os.urandom(10)
    if len(random_bytes) != 10:
        raise ValueError("ULID randomness must be exactly 10 bytes")

    random_value = int.from_bytes(random_bytes, "big")
    return _encode_crockford(timestamp_ms, 10) + _encode_crockford(random_value, 16)
