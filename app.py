import aws_cdk as cdk

from infra.core_config import load_core_stack_config
from infra.pios_core_stack import PiosCoreStack


app = cdk.App(outdir="cdk.out")
config = load_core_stack_config(app)

PiosCoreStack(
    app,
    config.stack_name,
    env_name=config.env_name,
    owner_id=config.owner_id,
    owner_slug=config.owner_slug,
    bucket_suffix=config.bucket_suffix,
    retention_days=config.retention_days,
    operator_admin_principal_arn=config.operator_admin_principal_arn,
    readonly_audit_principal_arn=config.readonly_audit_principal_arn,
    resource_name_prefix=config.resource_name_prefix,
    allow_same_human_principals=config.allow_same_human_principals,
    owner_surface_config=config.owner_surface,
)

app.synth()
