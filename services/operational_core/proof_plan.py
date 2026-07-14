from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

try:
    from .core_refs import core_ref, s3_storage_ref
    from .idempotency import source_native_key
except ImportError:  # Lambda loads this module from the deployed asset root.
    from core_refs import core_ref, s3_storage_ref
    from idempotency import source_native_key


EVENT_ID_PATTERN = re.compile(r"^[0-9A-Z]{26}$")
RETENTION_WRITE_BUFFER_DAYS = 1


FLOW_CONFIG = {
    "inbox_drop": {
        "source": "operational-core-inbox",
        "route": "POST /v1/inbox/drop",
        "event_type": "inbox_item_received",
        "original_prefix": "originals/inbox",
        "detail_slug": "operational-core-proof",
        "dash_card_type": "operational_core_proof",
        "rule_id": "operational_core_phase0_normal_inbox_drop",
        "classification": "normal_operational_proof_inbox_drop",
        "default_title": "Operational Core proof item",
    },
    "work_completed": {
        "source": "operational-core-work-completed",
        "route": "POST /v1/updates/work-completed",
        "event_type": "work_completed",
        "original_prefix": "originals/updates/work-completed",
        "detail_slug": "operational-core-work-completed-proof",
        "dash_card_type": "operational_core_work_completed_proof",
        "rule_id": "operational_core_phase0_normal_work_completed",
        "classification": "normal_operational_proof_work_completed",
        "default_title": "Operational Core work.completed proof item",
    },
}


@dataclass(frozen=True)
class ObjectWrite:
    zone: str
    key: str
    body: bytes
    content_type: str
    protected: bool
    kms_key_env: str


@dataclass(frozen=True)
class PointerRow:
    pk: str
    sk: str
    item: dict[str, Any]


@dataclass(frozen=True)
class OperationalProofPlan:
    event_id: str
    idempotency_key: str
    occurred_time: str
    original_key: str
    event_key: str
    detail_key: str
    dash_card_key: str
    manifest_key: str
    writes: list[ObjectWrite]
    pointer_rows: list[PointerRow]
    response_body: dict[str, Any]


def _parse_time(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _isoformat(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _event_id_from_request(payload: dict[str, Any], occurred_time: str) -> str:
    requested = payload.get("event_id")
    if requested:
        event_id = str(requested)
        if not EVENT_ID_PATTERN.fullmatch(event_id):
            raise ValueError("event_id must be a 26-character Crockford-style ULID")
        return event_id

    client_event_id = payload.get("client_event_id")
    if client_event_id and EVENT_ID_PATTERN.fullmatch(str(client_event_id)):
        return str(client_event_id)

    digest = hashlib.sha256(
        (
            f"{payload.get('client_event_id', '')}|"
            f"{payload.get('idempotency_key', '')}|"
            f"{occurred_time}"
        ).encode("utf-8")
    ).hexdigest()
    return ("01" + digest[:24]).upper()


def _json_bytes(value: dict[str, Any]) -> bytes:
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _require_normal_sensitivity(payload: dict[str, Any]) -> None:
    if payload.get("sensitivity") != "normal":
        raise ValueError("operational proof accepts only sensitivity=normal")
    if payload.get("confirm_standing_rule_scope") is not True:
        raise ValueError("confirm_standing_rule_scope must be true")
    forbidden = [
        "guarded",
        "secret",
        "token",
        "password",
        "credential",
        "private key",
        "api key",
    ]
    combined = f"{payload.get('title', '')}\n{payload.get('body', '')}".lower()
    for marker in forbidden:
        if marker in combined:
            raise ValueError(f"proof payload contains forbidden marker: {marker}")


def build_operational_proof_plan(
    *,
    payload: dict[str, Any],
    bucket_name: str,
    owner_id: str,
    retention_days: int,
    flow: str = "inbox_drop",
    now: datetime | None = None,
) -> OperationalProofPlan:
    if flow not in FLOW_CONFIG:
        raise ValueError(f"unsupported operational proof flow: {flow}")
    _require_normal_sensitivity(payload)
    if retention_days < 1:
        raise ValueError("retention_days must be positive")

    config = FLOW_CONFIG[flow]
    occurred = _parse_time(payload.get("occurred_time"))
    recorded = now or datetime.now(timezone.utc)
    occurred_time = _isoformat(occurred)
    recorded_time = _isoformat(recorded)
    event_id = _event_id_from_request(payload, occurred_time)
    idempotency_key = str(
        payload.get("idempotency_key")
        or source_native_key(source=config["source"], source_record_id=event_id)
    )
    title = str(payload.get("title") or config["default_title"])
    body = str(payload.get("body") or "")
    actor = str(payload.get("actor") or "agent")
    source = str(payload.get("source") or "codex-primary-mac")
    year, month, day = occurred_time[:10].split("-")

    original_key = (
        f"{config['original_prefix']}/year={year}/month={month}/day={day}/"
        f"source={config['source']}/{event_id}.md"
    )
    event_key = (
        f"events/year={year}/month={month}/day={day}/"
        f"source={config['source']}/{event_id}.json"
    )
    detail_key = (
        f"derived/update-details/{year}/{month}/{day}/"
        f"{config['detail_slug']}/{event_id}/index.html"
    )
    dash_card_key = f"derived/dash/cards/{year}/{month}/{day}/{event_id}.json"
    manifest_key = (
        f"system/processing-manifests/{year}/{month}/{day}/"
        f"{config['detail_slug']}-{event_id}.json"
    )

    original_text = (
        "---\n"
        f"type: {flow}\n"
        f"event_id: {event_id}\n"
        "sensitivity: normal\n"
        "source_of_truth_status: canonical\n"
        "---\n\n"
        f"# {title}\n\n{body}\n"
    )
    original_body = original_text.encode("utf-8")

    standing_rule_fire = payload.get("standing_rule_fire")
    if not isinstance(standing_rule_fire, dict):
        standing_rule_fire = {
            "rule_id": config["rule_id"],
            "scope": "minimal_operational_proof",
            "sensitivity": "normal",
        }

    event = {
        "schema_version": "1.0",
        "event_id": event_id,
        "client_event_id": payload.get("client_event_id"),
        "event_type": config["event_type"],
        "owner_id": owner_id,
        "actor": actor,
        "source": config["source"],
        "source_agent": source,
        "occurred_time": occurred_time,
        "source_original_time": occurred_time,
        "recorded_time": recorded_time,
        "primary_created_time": recorded_time,
        "idempotency_key": idempotency_key,
        "event_ref": core_ref(event_key),
        "event_object_key": event_key,
        "s3_write_condition": "If-None-Match:*",
        "standing_rule_fire": standing_rule_fire,
        "provenance": {
            "storage_refs": {"event": s3_storage_ref(bucket_name, event_key)}
        },
        "original_refs": [
            {
                "ref": core_ref(original_key),
                "storage_ref": s3_storage_ref(bucket_name, original_key),
                "sha256": _hash_bytes(original_body),
                "source_of_truth_status": "canonical",
            }
        ],
        "derived_refs": [
            {
                "ref": core_ref(detail_key),
                "storage_ref": s3_storage_ref(bucket_name, detail_key),
                "source_of_truth_status": "derived_projection",
            },
            {
                "ref": core_ref(dash_card_key),
                "storage_ref": s3_storage_ref(bucket_name, dash_card_key),
                "source_of_truth_status": "derived_projection",
            },
        ],
        "system_refs": [
            {
                "ref": core_ref(manifest_key),
                "storage_ref": s3_storage_ref(bucket_name, manifest_key),
                "source_of_truth_status": "processing_manifest",
            }
        ],
        "authorization": {
            "standing_rule_intake": True,
            "broad_migration": False,
            "connector_sync": False,
            "source_decommission": False,
            "guarded_data": False,
            "production_cutover": False,
        },
        "payload": {
            "title": title,
            "summary": str(payload.get("summary") or title),
            "classification": config["classification"],
            "metadata": (
                payload.get("metadata")
                if isinstance(payload.get("metadata"), dict)
                else {}
            ),
        },
    }
    event_body = _json_bytes(event)

    escaped_title = html.escape(title)
    escaped_body = html.escape(body).replace("\n", "<br>\n")
    detail_html = (
        "<!doctype html>\n"
        "<html><head><meta charset=\"utf-8\"><title>"
        f"{escaped_title}</title></head><body>"
        f"<h1>{escaped_title}</h1><p>{escaped_body}</p>"
        f"<p>Event: {event_id}</p>"
        "</body></html>\n"
    ).encode("utf-8")

    dash_card = {
        "type": "dash_card",
        "card_type": config["dash_card_type"],
        "event_id": event_id,
        "title": title,
        "summary": str(payload.get("summary") or title),
        "detail_key": detail_key,
        "event_key": event_key,
        "created_time": recorded_time,
        "source_of_truth_status": "derived_projection",
    }
    dash_body = _json_bytes(dash_card)

    manifest = {
        "manifest_id": f"manifest_operational_core_proof_{event_id}",
        "type": "processing_manifest",
        "status": "completed",
        "owner_id": owner_id,
        "recorded_time": recorded_time,
        "source_event_id": event_id,
        "authorization": {
            "standing_rule_intake": True,
            "broad_migration": False,
            "connector_sync": False,
            "source_decommission": False,
            "guarded_data": False,
            "production_cutover": False,
        },
        "inputs": [
            {
                "kind": "api_request",
                "route": config["route"],
                "idempotency_key": idempotency_key,
            }
        ],
        "outputs": [
            {"ref": core_ref(original_key), "storage_ref": s3_storage_ref(bucket_name, original_key), "sha256": _hash_bytes(original_body)},
            {"ref": core_ref(event_key), "storage_ref": s3_storage_ref(bucket_name, event_key), "sha256": _hash_bytes(event_body)},
            {"ref": core_ref(detail_key), "storage_ref": s3_storage_ref(bucket_name, detail_key), "sha256": _hash_bytes(detail_html)},
            {"ref": core_ref(dash_card_key), "storage_ref": s3_storage_ref(bucket_name, dash_card_key), "sha256": _hash_bytes(dash_body)},
            {"ref": core_ref(manifest_key), "storage_ref": s3_storage_ref(bucket_name, manifest_key)},
        ],
    }
    manifest_body = _json_bytes(manifest)
    manifest["outputs"][-1]["sha256"] = _hash_bytes(manifest_body)
    manifest_body = _json_bytes(manifest)

    writes = [
        ObjectWrite("originals", original_key, original_body, "text/markdown", True, "ORIGINALS_KMS_KEY_ID"),
        ObjectWrite("events", event_key, event_body, "application/json", True, "EVENTS_KMS_KEY_ID"),
        ObjectWrite("derived", detail_key, detail_html, "text/html", False, "DERIVED_KMS_KEY_ID"),
        ObjectWrite("derived", dash_card_key, dash_body, "application/json", False, "DERIVED_KMS_KEY_ID"),
        ObjectWrite("system", manifest_key, manifest_body, "application/json", False, "SYSTEM_KMS_KEY_ID"),
    ]

    pointer_rows = [
        PointerRow(
            pk=f"OWNER#{owner_id}",
            sk=f"EVENT#{event_id}",
            item={
                "PK": f"OWNER#{owner_id}",
                "SK": f"EVENT#{event_id}",
                "event_id": event_id,
                "event_type": config["event_type"],
                "event_key": event_key,
                "original_key": original_key,
                "detail_key": detail_key,
                "dash_card_key": dash_card_key,
                "recorded_time": recorded_time,
                "rebuildable_projection": True,
            },
        ),
        PointerRow(
            pk="DASH#operational-proof",
            sk=f"OCCURRED#{occurred_time}#EVENT#{event_id}",
            item={
                "PK": "DASH#operational-proof",
                "SK": f"OCCURRED#{occurred_time}#EVENT#{event_id}",
                "event_id": event_id,
                "event_type": config["event_type"],
                "title": title,
                "dash_card_key": dash_card_key,
                "detail_key": detail_key,
                "rebuildable_projection": True,
            },
        ),
    ]

    return OperationalProofPlan(
        event_id=event_id,
        idempotency_key=idempotency_key,
        occurred_time=occurred_time,
        original_key=original_key,
        event_key=event_key,
        detail_key=detail_key,
        dash_card_key=dash_card_key,
        manifest_key=manifest_key,
        writes=writes,
        pointer_rows=pointer_rows,
        response_body={
            "status": "accepted",
            "proof_scope": "minimal_operational_core_phase1",
            "event_id": event_id,
            "event_key": event_key,
            "original_key": original_key,
            "detail_key": detail_key,
            "dash_card_key": dash_card_key,
            "manifest_key": manifest_key,
            "pointer_rows": len(pointer_rows),
            "authorization": {
                "broad_migration": False,
                "connector_sync": False,
                "source_decommission": False,
                "guarded_data": False,
                "production_cutover": False,
            },
        },
    )
