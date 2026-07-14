import json

from scripts.run_core_bundle_conformance import run_core_bundle_conformance


def test_run_core_bundle_conformance_preserves_canonical_records(tmp_path) -> None:
    result = run_core_bundle_conformance(tmp_path / "conformance")

    assert result["status"] == "passed"
    assert result["object_count"] == 4
    assert result["unknown_extension_fields_preserved"] is True
    assert result["managed_reference"]["import_report"]["compatibility"] == {
        "stable_logical_ids_preserved": True,
        "canonical_references_verified": True,
        "unknown_extension_fields_preserved": True,
    }
    assert result["self_hosted"]["import_report"]["projection_rebuild"]["status"] == "passed"

    report = json.loads((tmp_path / "conformance" / "conformance-report.json").read_text())
    assert report["self_hosted"]["reference_proof"]["canonical_references_required"] is True
