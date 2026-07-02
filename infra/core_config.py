from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import aws_cdk as cdk


@dataclass(frozen=True)
class CoreStackConfig:
    env_name: str
    owner_id: str
    owner_slug: str
    bucket_suffix: str
    retention_days: int
    operator_admin_principal_arn: str
    readonly_audit_principal_arn: str
    stack_name: str
    resource_name_prefix: str
    aws_account_id: str | None
    aws_region: str | None
    hydration_proof_stack_name: str
    allow_same_human_principals: bool


def _context_value(app: cdk.App, cdk_context: dict[str, Any], key: str) -> Any:
    return app.node.try_get_context(key) or cdk_context.get(key)


def _load_manifest(app: cdk.App, cdk_context: dict[str, Any]) -> dict[str, Any]:
    manifest_path = _context_value(app, cdk_context, "provisioning_manifest")
    if not manifest_path:
        return {}
    path = Path(str(manifest_path)).expanduser()
    if not path.exists():
        raise ValueError(f"provisioning_manifest does not exist: {path}")
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise ValueError(
            "provisioning_manifest must be JSON. JSON is valid YAML, so a "
            ".yaml file may be used if its contents are JSON-formatted."
        ) from exc


def _nested(manifest: dict[str, Any], *keys: str) -> Any:
    current: Any = manifest
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def _camel_segment(value: str) -> str:
    return "".join(part[:1].upper() + part[1:] for part in value.replace("-", "_").split("_") if part)


def _default_resource_prefix(env_name: str, owner_slug: str) -> str:
    return f"PiosCore{_camel_segment(env_name)}{_camel_segment(owner_slug)}"


def _bool_value(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return bool(value)


def load_core_stack_config(app: cdk.App) -> CoreStackConfig:
    cdk_context = json.loads(Path("cdk.json").read_text()).get("context", {})
    manifest = _load_manifest(app, cdk_context)

    env_name = (
        _nested(manifest, "core_instance", "env_name")
        or _context_value(app, cdk_context, "pios_env")
        or "pilot"
    )
    owner_id = (
        _nested(manifest, "core_instance", "owner_id")
        or _context_value(app, cdk_context, "owner_id")
        or "owner_example"
    )
    owner_slug = (
        _nested(manifest, "core_instance", "owner_slug")
        or _context_value(app, cdk_context, "owner_slug")
        or "example"
    )
    bucket_suffix = (
        _nested(manifest, "core_instance", "bucket_suffix")
        or _context_value(app, cdk_context, "bucket_suffix")
    )
    retention_days = int(
        _nested(manifest, "posture", "retention_days")
        or _context_value(app, cdk_context, "retention_days")
        or 90
    )
    operator_admin_principal_arn = (
        _nested(manifest, "human_principals", "operator_admin_principal_arn")
        or _context_value(app, cdk_context, "operator_admin_principal_arn")
    )
    readonly_audit_principal_arn = (
        _nested(manifest, "human_principals", "readonly_audit_principal_arn")
        or _context_value(app, cdk_context, "readonly_audit_principal_arn")
    )
    aws_account_id = (
        _nested(manifest, "aws_target", "account_id")
        or _context_value(app, cdk_context, "aws_account_id")
    )
    aws_region = (
        _nested(manifest, "aws_target", "region")
        or _context_value(app, cdk_context, "aws_region")
    )

    resource_name_prefix = (
        _nested(manifest, "template", "resource_name_prefix")
        or _context_value(app, cdk_context, "resource_name_prefix")
        or _default_resource_prefix(str(env_name), str(owner_slug))
    )
    stack_name = (
        _nested(manifest, "template", "stack_name")
        or _context_value(app, cdk_context, "stack_name")
        or resource_name_prefix
    )
    hydration_proof_stack_name = (
        _nested(manifest, "template", "hydration_proof_stack_name")
        or _context_value(app, cdk_context, "hydration_proof_stack_name")
        or f"{resource_name_prefix}HydrationProof"
    )
    allow_same_human_principals_value = _nested(
        manifest,
        "human_principals",
        "allow_same_human_principals",
    )
    if allow_same_human_principals_value is None:
        allow_same_human_principals_value = _context_value(
            app,
            cdk_context,
            "allow_same_human_principals",
        )
    allow_same_human_principals = _bool_value(allow_same_human_principals_value)

    return CoreStackConfig(
        env_name=str(env_name),
        owner_id=str(owner_id),
        owner_slug=str(owner_slug),
        bucket_suffix=str(bucket_suffix),
        retention_days=retention_days,
        operator_admin_principal_arn=str(operator_admin_principal_arn),
        readonly_audit_principal_arn=str(readonly_audit_principal_arn),
        stack_name=str(stack_name),
        resource_name_prefix=str(resource_name_prefix),
        aws_account_id=str(aws_account_id) if aws_account_id else None,
        aws_region=str(aws_region) if aws_region else None,
        hydration_proof_stack_name=str(hydration_proof_stack_name),
        allow_same_human_principals=allow_same_human_principals,
    )


def cdk_environment(config: CoreStackConfig) -> cdk.Environment | None:
    if not config.aws_account_id and not config.aws_region:
        return None
    return cdk.Environment(account=config.aws_account_id, region=config.aws_region)
