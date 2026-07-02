import aws_cdk as cdk
from aws_cdk.assertions import Template

from infra.pios_core_stack import PiosCoreStack


def test_generic_owner_resource_names_are_parameterized() -> None:
    app = cdk.App()
    stack = PiosCoreStack(
        app,
        "PiosCorePilotJane",
        env_name="pilot",
        owner_id="owner_jane_doe",
        owner_slug="jane",
        bucket_suffix="abc12345",
        retention_days=90,
        operator_admin_principal_arn="arn:aws:iam::123456789012:user/jane-operator",
        readonly_audit_principal_arn="arn:aws:iam::123456789012:user/jane-auditor",
        resource_name_prefix="PiosCorePilotJane",
    )
    template = Template.from_stack(stack)

    template.has_resource_properties(
        "AWS::S3::Bucket",
        {"BucketName": "pios-core-pilot-jane-abc12345"},
    )
    template.has_resource_properties(
        "AWS::IAM::Role",
        {"RoleName": "PiosCorePilotJaneApiRole"},
    )
    template.has_resource_properties(
        "AWS::IAM::Role",
        {"RoleName": "PiosCorePilotJaneOperatorAdmin"},
    )
    template.has_resource_properties(
        "AWS::DynamoDB::Table",
        {"TableName": "pios-core-pilot-jane-index"},
    )
