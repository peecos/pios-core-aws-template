from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.build_synthetic_object_test import (
    DEFAULT_EVENT_ID,
    DEFAULT_OWNER_ID,
    DEFAULT_ORIGINAL_BODY,
    DEFAULT_SOURCE,
    build_synthetic_event,
    parse_utc_datetime,
    summarize_request,
)
from services.event_writer.protected_s3_write import (
    ProtectedPutObjectRequest,
    build_protected_put_request,
)
from services.event_writer.s3_event_write import build_event_put_request


def build_synthetic_upload_requests(
    *,
    bucket: str,
    originals_kms_key_id: str,
    events_kms_key_id: str,
    retention_days: int,
    owner_id: str,
    event_id: str,
    source: str,
    occurred_time: datetime,
    recorded_time: datetime,
) -> tuple[ProtectedPutObjectRequest, ProtectedPutObjectRequest, dict[str, Any]]:
    date_path = occurred_time.strftime("%Y/%m/%d")
    original_key = f"originals/synthetic/{date_path}/synthetic-original.txt"
    original_request = build_protected_put_request(
        bucket=bucket,
        key=original_key,
        body=DEFAULT_ORIGINAL_BODY,
        content_type="text/plain",
        kms_key_id=originals_kms_key_id,
        retention_days=retention_days,
        now=recorded_time,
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
        occurred_time=occurred_time,
        recorded_time=recorded_time,
    )
    event_put = build_event_put_request(bucket, event)
    event_request = build_protected_put_request(
        bucket=bucket,
        key=event_put.key,
        body=event_put.body,
        content_type=event_put.content_type,
        kms_key_id=events_kms_key_id,
        retention_days=retention_days,
        now=recorded_time,
        metadata=event_put.metadata | {"synthetic": "true"},
    )
    return original_request, event_request, event


def build_aws_cli_put_object_command(
    *,
    request: ProtectedPutObjectRequest,
    body_path: Path,
    profile: str | None,
    region: str | None,
) -> list[str]:
    kwargs = request.as_boto3_kwargs()
    command = ["aws"]
    if profile:
        command += ["--profile", profile]
    if region:
        command += ["--region", region]
    command += [
        "s3api",
        "put-object",
        "--bucket",
        kwargs["Bucket"],
        "--key",
        kwargs["Key"],
        "--body",
        str(body_path),
        "--content-type",
        kwargs["ContentType"],
        "--if-none-match",
        kwargs["IfNoneMatch"],
        "--server-side-encryption",
        kwargs["ServerSideEncryption"],
        "--ssekms-key-id",
        kwargs["SSEKMSKeyId"],
        "--object-lock-mode",
        kwargs["ObjectLockMode"],
        "--object-lock-retain-until-date",
        kwargs["ObjectLockRetainUntilDate"].isoformat(),
        "--checksum-algorithm",
        kwargs["ChecksumAlgorithm"],
        "--metadata",
        json.dumps(kwargs["Metadata"], sort_keys=True),
    ]
    return command


def run_put_object(
    *,
    request: ProtectedPutObjectRequest,
    profile: str | None,
    region: str | None,
) -> dict[str, Any]:
    with tempfile.NamedTemporaryFile() as body_file:
        body_file.write(request.body)
        body_file.flush()
        command = build_aws_cli_put_object_command(
            request=request,
            body_path=Path(body_file.name),
            profile=profile,
            region=region,
        )
        env = os.environ.copy()
        env.setdefault("DYLD_LIBRARY_PATH", "/opt/homebrew/opt/expat/lib")
        try:
            completed = subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                env=env,
            )
        except subprocess.CalledProcessError as error:
            raise RuntimeError(
                "aws s3api put-object failed\n"
                f"command: {' '.join(command)}\n"
                f"stdout: {error.stdout}\n"
                f"stderr: {error.stderr}"
            ) from error
    return json.loads(completed.stdout) if completed.stdout.strip() else {}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Upload the approved synthetic originals/events object-write test."
    )
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--originals-kms-key-id", required=True)
    parser.add_argument("--events-kms-key-id", required=True)
    parser.add_argument("--retention-days", type=int, default=90)
    parser.add_argument("--owner-id", default=DEFAULT_OWNER_ID)
    parser.add_argument("--event-id", default=DEFAULT_EVENT_ID)
    parser.add_argument("--source", default=DEFAULT_SOURCE)
    parser.add_argument("--occurred-time", required=True)
    parser.add_argument("--recorded-time")
    parser.add_argument("--profile")
    parser.add_argument("--region")
    parser.add_argument(
        "--confirm-synthetic-upload",
        action="store_true",
        help="Required. Writes two retained synthetic objects to AWS.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    occurred = parse_utc_datetime(args.occurred_time)
    recorded = parse_utc_datetime(args.recorded_time) if args.recorded_time else occurred

    original_request, event_request, event = build_synthetic_upload_requests(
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
    plan = {
        "status": "ready_to_upload" if args.confirm_synthetic_upload else "dry_run_only",
        "aws_calls": 2 if args.confirm_synthetic_upload else 0,
        "writes": [
            summarize_request("synthetic_original", original_request),
            summarize_request("synthetic_event", event_request),
        ],
        "event_preview": event,
    }

    if not args.confirm_synthetic_upload:
        print(json.dumps(plan, indent=2, sort_keys=True))
        return 0

    results = [
        run_put_object(
            request=original_request,
            profile=args.profile,
            region=args.region,
        ),
        run_put_object(
            request=event_request,
            profile=args.profile,
            region=args.region,
        ),
    ]
    plan["status"] = "uploaded"
    plan["put_object_results"] = results
    print(json.dumps(plan, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
