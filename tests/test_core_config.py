import json

import aws_cdk as cdk

from infra.core_config import load_core_stack_config


def test_load_core_stack_config_from_manifest(tmp_path) -> None:
    manifest = {
        "core_instance": {
            "env_name": "pilot",
            "owner_id": "owner_jane_doe",
            "owner_slug": "jane",
            "bucket_suffix": "abc12345",
        },
        "aws_target": {
            "account_id": "123456789012",
            "region": "eu-west-1",
        },
        "template": {
            "stack_name": "PiosCorePilotJane",
            "resource_name_prefix": "PiosCorePilotJane",
            "hydration_proof_stack_name": "PiosCoreHydrationProofJane",
        },
        "posture": {"retention_days": 120},
        "human_principals": {
            "operator_admin_principal_arn": "arn:aws:iam::123456789012:user/jane-operator",
            "readonly_audit_principal_arn": "arn:aws:iam::123456789012:user/jane-auditor",
            "allow_same_human_principals": False,
        },
        "owner_surface": {
            "enabled": True,
            "callback_domain_name": "d111111abcdef8.cloudfront.net",
            "cognito_domain_prefix": "pios-core-pilot-jane-abc12345-dash",
            "default_root_object": "dash/pages/index.html",
            "cache_ttl_seconds": 30,
            "initial_user_email": "owner@example.com",
        },
    }
    manifest_path = tmp_path / "provisioning-manifest.yaml"
    manifest_path.write_text(json.dumps(manifest))

    app = cdk.App(context={"provisioning_manifest": str(manifest_path)})
    config = load_core_stack_config(app)

    assert config.owner_id == "owner_jane_doe"
    assert config.owner_slug == "jane"
    assert config.bucket_suffix == "abc12345"
    assert config.stack_name == "PiosCorePilotJane"
    assert config.resource_name_prefix == "PiosCorePilotJane"
    assert config.retention_days == 120
    assert config.aws_region == "eu-west-1"
    assert config.allow_same_human_principals is False
    assert config.owner_surface.enabled is True
    assert config.owner_surface.callback_domain_name == "d111111abcdef8.cloudfront.net"
    assert config.owner_surface.cache_ttl_seconds == 30
    assert config.owner_surface.initial_user_email == "owner@example.com"


def test_load_core_stack_config_allows_explicit_same_principal_exception(tmp_path) -> None:
    manifest = {
        "core_instance": {
            "env_name": "pilot",
            "owner_id": "owner_example",
            "owner_slug": "example",
            "bucket_suffix": "abc12345",
        },
        "human_principals": {
            "operator_admin_principal_arn": "arn:aws:iam::123456789012:user/single-operator",
            "readonly_audit_principal_arn": "arn:aws:iam::123456789012:user/single-operator",
            "allow_same_human_principals": True,
        },
    }
    manifest_path = tmp_path / "provisioning-manifest.local.json"
    manifest_path.write_text(json.dumps(manifest))

    app = cdk.App(context={"provisioning_manifest": str(manifest_path)})
    config = load_core_stack_config(app)

    assert config.allow_same_human_principals is True
