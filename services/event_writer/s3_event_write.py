from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


IF_NONE_MATCH_HEADER = "*"


@dataclass(frozen=True)
class EventPutObjectRequest:
    bucket: str
    key: str
    body: bytes
    content_type: str
    if_none_match: str
    metadata: dict[str, str]

    def as_boto3_kwargs(self) -> dict[str, Any]:
        return {
            "Bucket": self.bucket,
            "Key": self.key,
            "Body": self.body,
            "ContentType": self.content_type,
            "IfNoneMatch": self.if_none_match,
            "Metadata": self.metadata,
        }


def event_object_key(event: dict[str, Any]) -> str:
    event_id = event["event_id"]
    source = event["source"]
    occurred_date = event["occurred_time"][:10]
    year, month, day = occurred_date.split("-")
    return f"events/year={year}/month={month}/day={day}/source={source}/{event_id}.json"


def build_event_put_request(bucket: str, event: dict[str, Any]) -> EventPutObjectRequest:
    key = event.get("event_object_key") or event_object_key(event)
    body = json.dumps(event, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return EventPutObjectRequest(
        bucket=bucket,
        key=key,
        body=body,
        content_type="application/json",
        if_none_match=IF_NONE_MATCH_HEADER,
        metadata={
            "owner-id": event["owner_id"],
            "event-id": event["event_id"],
            "event-type": event["event_type"],
            "idempotency-key": event["idempotency_key"],
        },
    )
