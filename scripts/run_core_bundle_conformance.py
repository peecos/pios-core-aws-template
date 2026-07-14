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

from scripts.build_core_export_manifest import build_core_export_manifest
from scripts.export_core_bundle import sha256_file, write_checksums
from scripts.prove_self_hosted_core import prove_self_hosted_core, verify_local_references
from scripts.validate_core_bundle import restore_bundle_to_directory
from services.core_bundle_contract import build_import_report
from services.core_refs import core_ref, s3_storage_ref


SOURCE_BUCKET = "pios-core-conformance-fixture-source"


def _write_object(bundle_dir: Path, key: str, body: str) -> dict[str, Any]:
    path = bundle_dir / "objects" / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    return {
        "zone": key.split("/", 1)[0],
        "key": key,
        "version_id": f"fixture-{key}",
        "sha256": sha256_file(path),
    }


def create_canonical_fixture_bundle(work_dir: Path) -> Path:
    bundle_dir = work_dir / "bundle_core_conformance_fixture"
    (bundle_dir / "objects").mkdir(parents=True)
    (bundle_dir / "provenance").mkdir()

    original_key = "originals/source.md"
    event_key = "events/2026/07/14/01CORECONFORMANCE.json"
    detail_key = "derived/update-details/2026/07/14/core-conformance/index.html"
    processing_key = "system/processing-manifests/2026/07/14/core-conformance.json"
    objects = [
        _write_object(bundle_dir, original_key, "# Core conformance fixture\n"),
        _write_object(
            bundle_dir,
            detail_key,
            "<html><head><title>Core conformance</title></head><body>fixture</body></html>\n",
        ),
    ]
    event = {
        "schema_version": "event_envelope_v1",
        "event_id": "01CORECONFORMANCE",
        "event_type": "work_completed",
        "owner_id": "owner_conformance_fixture",
        "actor": "system:core-conformance-fixture",
        "source": "core-conformance-fixture",
        "occurred_time": "2026-07-14T12:00:00Z",
        "recorded_time": "2026-07-14T12:00:01Z",
        "idempotency_key": "source-native:core-conformance-fixture:01CORECONFORMANCE",
        "event_ref": core_ref(event_key),
        "original_refs": [
            {
                "ref": core_ref(original_key),
                "storage_ref": s3_storage_ref(SOURCE_BUCKET, original_key),
            }
        ],
        "detail_ref": core_ref(detail_key),
        "system_refs": [
            {
                "ref": core_ref(processing_key),
                "storage_ref": s3_storage_ref(SOURCE_BUCKET, processing_key),
            }
        ],
        "extensions": {
            "org.example.future_extension": {
                "unknown_field": "must survive export and import verbatim"
            }
        },
        "title": "Core conformance fixture",
        "summary": "Canonical reference and unknown extension proof.",
    }
    processing_manifest = {
        "manifest_id": "core-conformance-fixture",
        "owner_id": "owner_conformance_fixture",
        "status": "completed",
        "inputs": [
            {
                "ref": core_ref(original_key),
                "storage_ref": s3_storage_ref(SOURCE_BUCKET, original_key),
            }
        ],
        "outputs": [
            {
                "ref": core_ref(event_key),
                "storage_ref": s3_storage_ref(SOURCE_BUCKET, event_key),
            },
            {
                "ref": core_ref(detail_key),
                "storage_ref": s3_storage_ref(SOURCE_BUCKET, detail_key),
            },
        ],
    }
    objects.append(_write_object(bundle_dir, event_key, json.dumps(event, sort_keys=True)))
    objects.append(
        _write_object(bundle_dir, processing_key, json.dumps(processing_manifest, sort_keys=True))
    )

    manifest = build_core_export_manifest(
        bundle_id=bundle_dir.name,
        owner_id="owner_conformance_fixture",
        owner_slug="conformance-fixture",
        source_bucket=SOURCE_BUCKET,
        objects=objects,
        created_at=datetime(2026, 7, 14, tzinfo=timezone.utc),
    )
    (bundle_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    write_checksums(bundle_dir, manifest["objects"])
    return bundle_dir


def run_core_bundle_conformance(work_dir: Path) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=False)
    bundle_dir = create_canonical_fixture_bundle(work_dir)
    managed_root = work_dir / "managed-reference-fixture"
    self_hosted_root = work_dir / "self-hosted-fixture"

    managed_restore = restore_bundle_to_directory(
        bundle_dir,
        managed_root,
        destination_profile="managed_reference_fixture",
        require_current_contract=True,
    )
    managed_reference_proof = verify_local_references(
        bundle_dir=bundle_dir,
        local_core_root=managed_root,
        source_bucket=SOURCE_BUCKET,
        require_canonical_refs=True,
    )
    manifest = json.loads((bundle_dir / "manifest.json").read_text())
    managed_report = build_import_report(
        manifest=manifest,
        destination_profile="managed_reference_fixture",
        destination_id=str(managed_root),
        imported_object_count=managed_restore["object_count"],
        checksums_verified=True,
        canonical_references_verified=True,
        unknown_extension_fields_preserved=True,
    )
    self_hosted_result = prove_self_hosted_core(
        bundle_dir=bundle_dir,
        local_core_root=self_hosted_root,
        rebuild_index=True,
        require_canonical_refs=True,
    )

    event_key = "events/2026/07/14/01CORECONFORMANCE.json"
    source_event = (bundle_dir / "objects" / event_key).read_text()
    managed_event = (managed_root / event_key).read_text()
    self_hosted_event = (self_hosted_root / event_key).read_text()
    unknown_extension_preserved = source_event == managed_event == self_hosted_event
    if not unknown_extension_preserved:
        raise ValueError("unknown extension field changed during fixture import")

    result = {
        "status": "passed",
        "proof_type": "fixture_managed_self_hosted_export_import_conformance",
        "bundle_id": manifest["bundle_id"],
        "object_count": len(manifest["objects"]),
        "managed_reference": {
            "reference_proof": managed_reference_proof,
            "import_report": managed_report,
        },
        "self_hosted": {
            "reference_proof": self_hosted_result["reference_proof"],
            "import_report": self_hosted_result["import_report"],
        },
        "unknown_extension_fields_preserved": unknown_extension_preserved,
        "known_limit": (
            "This is fixture-level profile conformance. It does not replace a "
            "confirmed AWS managed-destination hydration proof."
        ),
    }
    (work_dir / "conformance-report.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n"
    )
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run canonical Core Bundle fixture conformance against clean managed and self-hosted reference roots."
    )
    parser.add_argument("--work-dir", required=True, type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    print(json.dumps(run_core_bundle_conformance(args.work_dir), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
