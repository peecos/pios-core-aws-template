import pytest

from services.event_writer.ulid import generate_ulid


def test_generate_ulid_is_26_chars_and_uses_crockford_base32() -> None:
    ulid = generate_ulid(
        timestamp_ms=0,
        randomness=b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x01",
    )

    assert ulid == "00000000000000000000000001"
    assert len(ulid) == 26


def test_generate_ulid_encodes_timestamp_prefix() -> None:
    ulid = generate_ulid(
        timestamp_ms=1,
        randomness=b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
    )

    assert ulid.startswith("0000000001")


def test_generate_ulid_rejects_wrong_randomness_length() -> None:
    with pytest.raises(ValueError):
        generate_ulid(timestamp_ms=0, randomness=b"short")
