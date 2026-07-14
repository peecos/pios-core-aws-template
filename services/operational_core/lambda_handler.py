from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import boto3

from proof_plan import ObjectWrite, build_operational_proof_plan


IF_NONE_MATCH_HEADER = "*"


def _json_response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body, separators=(",", ":"), sort_keys=True),
    }


def _payload_from_event(event: dict[str, Any]) -> dict[str, Any]:
    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raise ValueError("base64-encoded bodies are not supported for the proof route")
    parsed = json.loads(body)
    if not isinstance(parsed, dict):
        raise ValueError("request body must be a JSON object")
    return parsed


def _flow_from_event(event: dict[str, Any]) -> str:
    path = str(event.get("path") or event.get("rawPath") or "")
    resource = str(event.get("resource") or "")
    combined = f"{path} {resource}"
    if "/updates/work-completed" in combined:
        return "work_completed"
    return "inbox_drop"


def _is_capability_discovery_request(event: dict[str, Any]) -> bool:
    path = str(event.get("path") or event.get("rawPath") or "")
    resource = str(event.get("resource") or "")
    return "/.well-known/core" in f"{path} {resource}"


def _capability_document() -> dict[str, Any]:
    return {
        "core_version": os.environ.get("CORE_VERSION", "0.1.0"),
        "api_versions": ["v1"],
        "export_format_version": "1.0",
        "owner_id": os.environ["OWNER_ID"],
        "capabilities": {
            "capture": False,
            "events": True,
            "knowledge": False,
            "search": False,
            "export_import": False,
            "operational_proof_write": True,
        },
        "endpoints": {
            "capabilities": "/.well-known/core",
            "inbox_drop": "/v1/inbox/drop",
            "work_completed": "/v1/updates/work-completed",
        },
        "authorization": {
            "method": "aws_sigv4",
            "scopes": ["core:operational-proof:write"],
        },
        "status": "proof_only",
    }


def _put_object_kwargs(write: ObjectWrite, *, bucket: str, kms_key_id: str, retention_days: int) -> dict[str, Any]:
    kwargs = {
        "Bucket": bucket,
        "Key": write.key,
        "Body": write.body,
        "ContentType": write.content_type,
        "IfNoneMatch": IF_NONE_MATCH_HEADER,
        "ServerSideEncryption": "aws:kms",
        "SSEKMSKeyId": kms_key_id,
        "ChecksumAlgorithm": "SHA256",
    }
    if write.protected:
        kwargs["ObjectLockMode"] = "GOVERNANCE"
        kwargs["ObjectLockRetainUntilDate"] = datetime.now(timezone.utc) + timedelta(
            days=retention_days + 1
        )
    return kwargs


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    try:
        if _is_capability_discovery_request(event):
            return _json_response(200, _capability_document())
        payload = _payload_from_event(event)
        retention_days = int(os.environ["RETENTION_DAYS"])
        plan = build_operational_proof_plan(
            payload=payload,
            bucket_name=os.environ["OWNER_BUCKET_NAME"],
            owner_id=os.environ["OWNER_ID"],
            retention_days=retention_days,
            flow=_flow_from_event(event),
        )

        s3_client = boto3.client("s3")
        dynamodb = boto3.resource("dynamodb")
        table = dynamodb.Table(os.environ["INDEX_TABLE_NAME"])

        key_env = {
            "ORIGINALS_KMS_KEY_ID": os.environ["ORIGINALS_KMS_KEY_ID"],
            "EVENTS_KMS_KEY_ID": os.environ["EVENTS_KMS_KEY_ID"],
            "DERIVED_KMS_KEY_ID": os.environ["DERIVED_KMS_KEY_ID"],
            "SYSTEM_KMS_KEY_ID": os.environ["SYSTEM_KMS_KEY_ID"],
        }
        for write in plan.writes:
            s3_client.put_object(
                **_put_object_kwargs(
                    write,
                    bucket=os.environ["OWNER_BUCKET_NAME"],
                    kms_key_id=key_env[write.kms_key_env],
                    retention_days=retention_days,
                )
            )

        for row in plan.pointer_rows:
            table.put_item(
                Item=row.item,
                ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)",
            )

        return _json_response(202, plan.response_body)
    except ValueError as exc:
        return _json_response(400, {"status": "rejected", "reason": str(exc)})
    except Exception as exc:
        error_code = getattr(exc, "response", {}).get("Error", {}).get("Code")
        if error_code in {"PreconditionFailed", "ConditionalCheckFailedException"}:
            return _json_response(
                409,
                {
                    "status": "duplicate_or_replay_rejected",
                    "reason": error_code,
                },
            )
        raise
