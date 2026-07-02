from services.event_writer.s3_event_write import (
    IF_NONE_MATCH_HEADER,
    build_event_put_request,
    event_object_key,
)


def sample_event() -> dict[str, str]:
    return {
        "schema_version": "event_envelope_v1",
        "event_id": "01JY0000000000000000000000",
        "event_type": "work_completed",
        "actor": "agent:codex-primary-mac",
        "owner_id": "owner_example",
        "idempotency_key": "source:record:2026-06-18T00:00:00Z",
        "source": "codex-primary-mac",
        "source_original_time": "2026-06-18T00:00:00Z",
        "occurred_time": "2026-06-18T00:00:00Z",
        "recorded_time": "2026-06-18T00:01:00Z",
        "event_object_key": (
            "events/year=2026/month=06/day=18/source=codex-primary-mac/"
            "01JY0000000000000000000000.json"
        ),
        "s3_write_condition": "If-None-Match:*",
        "title": "Example",
        "summary": "Example summary.",
    }


def test_event_object_key_is_deterministic_from_event_fields() -> None:
    event = sample_event()
    event.pop("event_object_key")

    assert event_object_key(event) == (
        "events/year=2026/month=06/day=18/source=codex-primary-mac/"
        "01JY0000000000000000000000.json"
    )


def test_event_put_request_uses_if_none_match() -> None:
    request = build_event_put_request("pios-core-pilot-example-test1234", sample_event())
    kwargs = request.as_boto3_kwargs()

    assert kwargs["IfNoneMatch"] == IF_NONE_MATCH_HEADER
    assert kwargs["Bucket"] == "pios-core-pilot-example-test1234"
    assert kwargs["Key"].endswith("/01JY0000000000000000000000.json")
    assert kwargs["ContentType"] == "application/json"
    assert kwargs["Metadata"]["idempotency-key"] == "source:record:2026-06-18T00:00:00Z"
