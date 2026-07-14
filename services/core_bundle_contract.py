from __future__ import annotations

from typing import Any

from services.core_refs import core_ref, s3_storage_ref

EXPORT_MANIFEST_SCHEMA_VERSION = "core_export_manifest_v1"
IMPORT_REPORT_SCHEMA_VERSION = "core_import_report_v1"
DEFAULT_CORE_VERSION = "0.1.0"
DEFAULT_API_VERSIONS = ["v1"]
DEFAULT_EXPORT_FORMAT_VERSION = "1.0"


def source_bucket_from_manifest(manifest: dict[str, Any]) -> str:
    """Read a source bucket from current provenance or a legacy manifest."""
    provenance = manifest.get("provenance", {})
    source_storage = provenance.get("source_storage", {})
    bucket = source_storage.get("bucket")
    if isinstance(bucket, str) and bucket:
        return bucket

    legacy_source = manifest.get("source", {})
    bucket = legacy_source.get("bucket")
    if isinstance(bucket, str) and bucket:
        return bucket
    raise ValueError("bundle manifest has no source provenance bucket")


def object_record_with_provenance(
    *, bucket: str, item: dict[str, Any]
) -> dict[str, Any]:
    key = item["key"]
    result = {**item, "ref": item.get("ref") or core_ref(key)}
    provenance = {**item.get("provenance", {})}
    provenance.setdefault("storage_ref", s3_storage_ref(bucket, key))
    if item.get("version_id"):
        provenance.setdefault("source_version_id", item["version_id"])
    result["provenance"] = provenance
    return result


def current_contract_fields(manifest: dict[str, Any]) -> dict[str, Any]:
    return {
        "core_version": manifest.get("core_version"),
        "api_versions": manifest.get("api_versions"),
        "export_format_version": manifest.get("export_format_version"),
    }


def validate_current_export_manifest(manifest: dict[str, Any]) -> None:
    if manifest.get("schema_version") != EXPORT_MANIFEST_SCHEMA_VERSION:
        raise ValueError("unsupported export manifest schema_version")
    fields = current_contract_fields(manifest)
    if not isinstance(fields["core_version"], str) or not fields["core_version"]:
        raise ValueError("export manifest core_version is required")
    if not isinstance(fields["api_versions"], list) or not all(
        isinstance(value, str) and value for value in fields["api_versions"]
    ):
        raise ValueError("export manifest api_versions must be a non-empty string list")
    if not isinstance(fields["export_format_version"], str) or not fields[
        "export_format_version"
    ]:
        raise ValueError("export manifest export_format_version is required")
    source_bucket_from_manifest(manifest)

    for item in manifest.get("objects", []):
        key = item.get("key")
        if not isinstance(key, str) or not key:
            raise ValueError("export manifest object key is required")
        if item.get("ref") != core_ref(key):
            raise ValueError(f"object ref must be canonical core:// ref for {key}")
        storage_ref = item.get("provenance", {}).get("storage_ref")
        if not isinstance(storage_ref, str) or not storage_ref.startswith("s3://"):
            raise ValueError(f"object provenance storage_ref is required for {key}")


def build_import_report(
    *,
    manifest: dict[str, Any],
    destination_profile: str,
    destination_id: str,
    imported_object_count: int,
    checksums_verified: bool,
    canonical_references_verified: bool,
    unknown_extension_fields_preserved: bool,
    projection_rebuild: dict[str, Any] | None = None,
) -> dict[str, Any]:
    validate_current_export_manifest(manifest)
    return {
        "schema_version": IMPORT_REPORT_SCHEMA_VERSION,
        "status": "passed",
        "bundle_id": manifest["bundle_id"],
        "source_contract": current_contract_fields(manifest),
        "destination": {
            "profile": destination_profile,
            "destination_id": destination_id,
        },
        "object_counts": {
            "manifest": len(manifest["objects"]),
            "imported": imported_object_count,
        },
        "integrity": {"checksums_verified": checksums_verified},
        "compatibility": {
            "stable_logical_ids_preserved": True,
            "canonical_references_verified": canonical_references_verified,
            "unknown_extension_fields_preserved": unknown_extension_fields_preserved,
        },
        "projection_rebuild": projection_rebuild
        or {"required": manifest.get("derived_rebuild_required", True), "status": "not_run"},
    }
