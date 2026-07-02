from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from services.event_writer.protected_s3_write import (
    ProtectedPutObjectRequest,
    build_protected_put_request,
)
from services.event_writer.s3_event_write import build_event_put_request


DEFAULT_EVENT_ID = "01JY0000000000000000000000"
DEFAULT_OWNER_ID = "owner_example"
DEFAULT_SOURCE = "synthetic-object-test"
DEFAULT_ACTOR = "system:synthetic-object-test"
EVENT_SCHEMA_VERSION = "event_envelope_v1"
DEFAULT_ORIGINAL_BODY = b"PIOS Core synthetic original object\n"


def parse_utc_datetime(value: str) -> datetime:
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def build_synthetic_event(
    *,
    bucket: str,
    original_key: str,
    owner_id: str,
    event_id: str,
    source: str,
    occurred_time: datetime,
    recorded_time: datetime,
) -> dict[str, Any]:
    occurred = occurred_time.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    recorded = recorded_time.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return {
        "schema_version": EVENT_SCHEMA_VERSION,
        "event_id": event_id,
        "event_type": "file_uploaded",
        "actor": DEFAULT_ACTOR,
        "owner_id": owner_id,
        "idempotency_key": f"{source}:{original_key}:{occurred}",
        "source": source,
        "source_original_time": occurred,
        "occurred_time": occurred,
        "recorded_time": recorded,
        "s3_write_condition": "If-None-Match:*",
        "title": "Synthetic original object captured",
        "summary": "Synthetic post-deploy object-write test event.",
        "original_ref": f"s3://{bucket}/{original_key}",
        "synthetic": True,
    }


def summarize_request(name: str, request: ProtectedPutObjectRequest) -> dict[str, Any]:
    kwargs = request.as_boto3_kwargs()
    body = kwargs.pop("Body")
    retain_until = kwargs.pop("ObjectLockRetainUntilDate")
    return {
        "name": name,
        "bucket": kwargs["Bucket"],
        "key": kwargs["Key"],
        "content_type": kwargs["ContentType"],
        "body_size": len(body),
        "body_sha256": hashlib.sha256(body).hexdigest(),
        "if_none_match": kwargs["IfNoneMatch"],
        "server_side_encryption": kwargs["ServerSideEncryption"],
        "kms_key_id": kwargs["SSEKMSKeyId"],
        "object_lock_mode": kwargs["ObjectLockMode"],
        "object_lock_retain_until": retain_until.isoformat(),
        "checksum_algorithm": kwargs["ChecksumAlgorithm"],
        "metadata": kwargs["Metadata"],
    }


def build_synthetic_object_test_plan(
    *,
    bucket: str,
    originals_kms_key_id: str,
    events_kms_key_id: str,
    retention_days: int = 90,
    owner_id: str = DEFAULT_OWNER_ID,
    event_id: str = DEFAULT_EVENT_ID,
    source: str = DEFAULT_SOURCE,
    occurred_time: datetime | None = None,
    recorded_time: datetime | None = None,
) -> dict[str, Any]:
    occurred = occurred_time or datetime.now(timezone.utc)
    if occurred.tzinfo is None:
        occurred = occurred.replace(tzinfo=timezone.utc)
    occurred = occurred.astimezone(timezone.utc)

    recorded = recorded_time or occurred
    if recorded.tzinfo is None:
        recorded = recorded.replace(tzinfo=timezone.utc)
    recorded = recorded.astimezone(timezone.utc)

    date_path = occurred.strftime("%Y/%m/%d")
    original_key = f"originals/synthetic/{date_path}/synthetic-original.txt"

    original_request = build_protected_put_request(
        bucket=bucket,
        key=original_key,
        body=DEFAULT_ORIGINAL_BODY,
        content_type="text/plain",
        kms_key_id=originals_kms_key_id,
        retention_days=retention_days,
        now=recorded,
        metadata={
            "owner-id": owner_id,
            "source": source,
            "synthetic": "true",
        },
    )

    event = build_synthetic_event(
        bucket=bucket,
        original_key=original_key,
        owner_id=owner_id,
        event_id=event_id,
        source=source,
        occurred_time=occurred,
        recorded_time=recorded,
    )
    event_put = build_event_put_request(bucket, event)
    event_request = build_protected_put_request(
        bucket=bucket,
        key=event_put.key,
        body=event_put.body,
        content_type=event_put.content_type,
        kms_key_id=events_kms_key_id,
        retention_days=retention_days,
        now=recorded,
        metadata=event_put.metadata | {"synthetic": "true"},
    )

    return {
        "status": "dry_run_only",
        "aws_calls": 0,
        "retention_days": retention_days,
        "owner_id": owner_id,
        "source": source,
        "writes": [
            summarize_request("synthetic_original", original_request),
            summarize_request("synthetic_event", event_request),
        ],
        "event_preview": event,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build the planned synthetic originals/events object-write requests without calling AWS."
    )
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--originals-kms-key-id", required=True)
    parser.add_argument("--events-kms-key-id", required=True)
    parser.add_argument("--retention-days", type=int, default=90)
    parser.add_argument("--owner-id", default=DEFAULT_OWNER_ID)
    parser.add_argument("--event-id", default=DEFAULT_EVENT_ID)
    parser.add_argument("--source", default=DEFAULT_SOURCE)
    parser.add_argument("--occurred-time", help="ISO-8601 timestamp. Defaults to now.")
    parser.add_argument("--recorded-time", help="ISO-8601 timestamp. Defaults to occurred-time.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    occurred = parse_utc_datetime(args.occurred_time) if args.occurred_time else None
    recorded = parse_utc_datetime(args.recorded_time) if args.recorded_time else occurred
    plan = build_synthetic_object_test_plan(
        bucket=args.bucket,
        originals_kms_key_id=args.originals_kms_key_id,
        events_kms_key_id=args.events_kms_key_id,
        retention_days=args.retention_days,
        owner_id=args.owner_id,
        event_id=args.event_id,
        source=args.source,
        occurred_time=occurred,
        recorded_time=recorded,
    )
    print(json.dumps(plan, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
