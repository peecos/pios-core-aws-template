from datetime import datetime, timezone

import pytest

from services.operational_core.proof_plan import build_operational_proof_plan


def _payload() -> dict:
    return {
        "client_event_id": "01KWS6MB2GE71MFH95VZB4413C",
        "idempotency_key": "operational-core-proof-001",
        "title": "Operational Core proof item",
        "summary": "Short proof summary.",
        "body": "Normal proof content.",
        "sensitivity": "normal",
        "occurred_time": "2026-07-05T18:00:00Z",
        "source": "codex-primary-mac",
        "actor": "agent",
        "confirm_standing_rule_scope": True,
    }


def test_build_operational_proof_plan_creates_expected_writes_and_rows() -> None:
    plan = build_operational_proof_plan(
        payload=_payload(),
        bucket_name="pios-core-pilot-example-test1234",
        owner_id="owner_example",
        retention_days=30,
        now=datetime(2026, 7, 5, 18, 1, tzinfo=timezone.utc),
    )

    assert plan.event_id == "01KWS6MB2GE71MFH95VZB4413C"
    assert [write.zone for write in plan.writes] == [
        "originals",
        "events",
        "derived",
        "derived",
        "system",
    ]
    assert [write.protected for write in plan.writes] == [
        True,
        True,
        False,
        False,
        False,
    ]
    assert plan.original_key.startswith("originals/inbox/")
    assert plan.event_key.startswith("events/year=2026/month=07/day=05/")
    assert plan.detail_key.endswith("/01KWS6MB2GE71MFH95VZB4413C/index.html")
    assert plan.dash_card_key.endswith("/01KWS6MB2GE71MFH95VZB4413C.json")
    assert len(plan.pointer_rows) == 2
    assert plan.response_body["authorization"]["broad_migration"] is False
    assert plan.response_body["authorization"]["connector_sync"] is False


def test_build_work_completed_proof_plan_creates_expected_shape() -> None:
    payload = _payload()
    payload["client_event_id"] = "01KWS6MB2GE71MFH95VZB4413E"
    payload["idempotency_key"] = "operational-core-work-completed-proof-001"
    payload["title"] = "Operational Core work completed proof"

    plan = build_operational_proof_plan(
        payload=payload,
        bucket_name="pios-core-pilot-example-test1234",
        owner_id="owner_example",
        retention_days=30,
        flow="work_completed",
        now=datetime(2026, 7, 5, 18, 1, tzinfo=timezone.utc),
    )

    assert plan.event_id == "01KWS6MB2GE71MFH95VZB4413E"
    assert plan.original_key.startswith("originals/updates/work-completed/")
    assert "/source=operational-core-work-completed/" in plan.event_key
    assert "/operational-core-work-completed-proof/" in plan.detail_key
    assert plan.writes[1].body.decode("utf-8").find('"event_type":"work_completed"') != -1
    assert plan.pointer_rows[0].item["event_type"] == "work_completed"
    event = next(write for write in plan.writes if write.zone == "events")
    event_body = event.body.decode("utf-8")
    assert '"ref":"core://originals/' in event_body
    assert '"event_ref":"core://events/' in event_body
    assert '"storage_ref":"s3://pios-core-pilot-example-test1234/originals/' in event_body


def test_operational_proof_plan_rejects_unknown_flow() -> None:
    with pytest.raises(ValueError, match="unsupported operational proof flow"):
        build_operational_proof_plan(
            payload=_payload(),
            bucket_name="bucket",
            owner_id="owner_example",
            retention_days=30,
            flow="unknown",
        )


def test_operational_proof_plan_rejects_non_normal_sensitivity() -> None:
    payload = _payload()
    payload["sensitivity"] = "sensitive"

    with pytest.raises(ValueError, match="sensitivity=normal"):
        build_operational_proof_plan(
            payload=payload,
            bucket_name="bucket",
            owner_id="owner_example",
            retention_days=30,
        )


def test_operational_proof_plan_rejects_secret_markers() -> None:
    payload = _payload()
    payload["body"] = "This mentions an API key."

    with pytest.raises(ValueError, match="forbidden marker"):
        build_operational_proof_plan(
            payload=payload,
            bucket_name="bucket",
            owner_id="owner_example",
            retention_days=30,
        )


def test_operational_proof_plan_requires_standing_rule_confirmation() -> None:
    payload = _payload()
    payload["confirm_standing_rule_scope"] = False

    with pytest.raises(ValueError, match="confirm_standing_rule_scope"):
        build_operational_proof_plan(
            payload=payload,
            bucket_name="bucket",
            owner_id="owner_example",
            retention_days=30,
        )
