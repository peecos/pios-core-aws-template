from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def parse_object_spec(value: str) -> dict[str, Any]:
    parts = value.split("|")
    if len(parts) not in {3, 4}:
        raise ValueError(
            "object spec must be zone|key|version_id or zone|key|version_id|sha256"
        )
    zone, key, version_id = parts[:3]
    if zone not in {"originals", "events", "knowledge", "derived", "system"}:
        raise ValueError(f"invalid zone: {zone}")
    if not key.startswith(f"{zone}/"):
        raise ValueError(f"key must start with {zone}/: {key}")
    record: dict[str, Any] = {
        "zone": zone,
        "key": key,
        "version_id": version_id,
    }
    if len(parts) == 4:
        record["sha256"] = parts[3]
    return record


def build_core_export_manifest(
    *,
    bundle_id: str,
    owner_id: str,
    owner_slug: str,
    source_bucket: str,
    objects: list[dict[str, Any]],
    created_at: datetime | None = None,
) -> dict[str, Any]:
    created = created_at or datetime.now(timezone.utc)
    return {
        "schema_version": "core_export_manifest_v1",
        "bundle_id": bundle_id,
        "bundle_type": "core_export_bundle",
        "owner_id": owner_id,
        "owner_slug": owner_slug,
        "created_at": created.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source": {
            "provider": "aws",
            "bucket": source_bucket,
        },
        "key_posture": {
            "bundle_is_key_agnostic": True,
            "destination_reencrypt_required": True,
            "kms_keys_are_not_exported": True,
        },
        "objects": objects,
        "derived_rebuild_required": True,
        "parity_checks": [
            "object_count",
            "version_id_match",
            "sha256_match_when_available",
            "event_manifest_reference_resolution",
            "no_cross_owner_refs",
        ],
        "authorization": {
            "hydrate_destination": False,
            "decommission_source": False,
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build a Core Export Bundle manifest without exporting data."
    )
    parser.add_argument("--bundle-id", required=True)
    parser.add_argument("--owner-id", default="owner_example")
    parser.add_argument("--owner-slug", default="example")
    parser.add_argument("--source-bucket", required=True)
    parser.add_argument(
        "--object",
        action="append",
        default=[],
        help="zone|key|version_id or zone|key|version_id|sha256",
    )
    parser.add_argument("--output", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    manifest = build_core_export_manifest(
        bundle_id=args.bundle_id,
        owner_id=args.owner_id,
        owner_slug=args.owner_slug,
        source_bucket=args.source_bucket,
        objects=[parse_object_spec(value) for value in args.object],
    )
    body = json.dumps(manifest, indent=2, sort_keys=True)
    if args.output:
        args.output.write_text(body + "\n")
    else:
        print(body)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
