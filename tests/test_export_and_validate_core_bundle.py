from pathlib import Path
import json

from scripts.build_core_export_manifest import build_core_export_manifest
from scripts.export_core_bundle import export_core_bundle, package_tar_zst, sha256_file
from scripts.validate_core_bundle import restore_bundle_to_directory, validate_core_bundle


def test_export_core_bundle_copies_objects_and_validates(tmp_path, monkeypatch) -> None:
    manifest = build_core_export_manifest(
        bundle_id="bundle_test",
        owner_id="owner_example",
        owner_slug="example",
        source_bucket="pios-core-pilot-example-abc12345",
        objects=[
            {
                "zone": "events",
                "key": "events/event.json",
                "version_id": "version-1",
            },
            {
                "zone": "originals",
                "key": "originals/source.md",
                "version_id": "version-2",
            },
        ],
    )

    def fake_run_command(command):
        destination = Path(command[-1])
        if "events/event.json" in command:
            destination.write_text(
                '{"event_type":"work_completed","future_extension":{"field":"retained"}}'
            )
            return {"VersionId": "version-1", "SSEKMSKeyId": "events-key"}
        destination.write_text("# Source\n")
        return {
            "VersionId": "version-2",
            "SSEKMSKeyId": "originals-key",
            "ObjectLockMode": "GOVERNANCE",
        }

    monkeypatch.setattr("scripts.export_core_bundle.run_command", fake_run_command)

    result = export_core_bundle(
        manifest=manifest,
        output_dir=tmp_path,
        profile="example-profile",
        region="us-east-1",
        package=False,
    )

    assert result["status"] == "exported"
    assert result["object_count"] == 2
    bundle_dir = tmp_path / "bundle_test"
    validation = validate_core_bundle(bundle_dir)
    assert validation["status"] == "passed"

    restore = restore_bundle_to_directory(bundle_dir, tmp_path / "restore")
    assert restore["status"] == "passed"
    assert (tmp_path / "restore" / "events/event.json").exists()
    restored_event = json.loads((tmp_path / "restore" / "events/event.json").read_text())
    assert restored_event["future_extension"] == {"field": "retained"}


def test_package_tar_zst_creates_archive(tmp_path) -> None:
    bundle_dir = tmp_path / "bundle_test"
    bundle_dir.mkdir()
    (bundle_dir / "manifest.json").write_text("{}\n")

    archive = package_tar_zst(bundle_dir)

    assert archive.name == "bundle_test.tar.zst"
    assert archive.exists()
    assert archive.stat().st_size > 0


def test_sha256_file(tmp_path) -> None:
    path = tmp_path / "source.txt"
    path.write_text("abc")

    assert sha256_file(path) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
