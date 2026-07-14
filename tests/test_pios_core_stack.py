import aws_cdk as cdk
from aws_cdk.assertions import Match, Template
import json

from infra.pios_core_stack import OwnerSurfaceConfig, PiosCoreStack


OPERATOR_PRINCIPAL_ARN = "arn:aws:iam::123456789012:user/pios-pilot-operator"
AUDIT_PRINCIPAL_ARN = "arn:aws:iam::123456789012:user/pios-pilot-auditor"


def synth_template(
    owner_surface_config: OwnerSurfaceConfig | None = None,
) -> Template:
    app = cdk.App()
    stack = PiosCoreStack(
        app,
        "TestStack",
        env_name="pilot",
        owner_id="owner_example",
        owner_slug="example",
        bucket_suffix="test1234",
        retention_days=90,
        operator_admin_principal_arn=OPERATOR_PRINCIPAL_ARN,
        readonly_audit_principal_arn=AUDIT_PRINCIPAL_ARN,
        resource_name_prefix="PiosCorePilotExample",
        owner_surface_config=owner_surface_config,
    )
    return Template.from_stack(stack)


def synth_template_json() -> dict:
    return synth_template().to_json()


def synth_owner_surface_template() -> Template:
    return synth_template(
        OwnerSurfaceConfig(
            enabled=True,
            callback_domain_name="d111111abcdef8.cloudfront.net",
            cognito_domain_prefix="pios-core-pilot-example-test1234-dash",
            initial_user_email="owner@example.com",
        )
    )


def role_ref_by_name(template_json: dict, role_name: str) -> str:
    for logical_id, resource in template_json["Resources"].items():
        if (
            resource["Type"] == "AWS::IAM::Role"
            and resource["Properties"]["RoleName"] == role_name
        ):
            return logical_id
    raise AssertionError(f"role not found: {role_name}")


def policy_statements_for_role(template_json: dict, role_name: str) -> list[dict]:
    role_ref = role_ref_by_name(template_json, role_name)
    statements = []
    for resource in template_json["Resources"].values():
        if resource["Type"] != "AWS::IAM::Policy":
            continue
        if {"Ref": role_ref} in resource["Properties"].get("Roles", []):
            statements.extend(resource["Properties"]["PolicyDocument"]["Statement"])
    return statements


def rendered_statements_for_role(template_json: dict, role_name: str) -> str:
    return json.dumps(policy_statements_for_role(template_json, role_name))


def test_owner_bucket_has_versioning_and_object_lock() -> None:
    template = synth_template()

    template.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "BucketName": "pios-core-pilot-example-test1234",
            "VersioningConfiguration": {"Status": "Enabled"},
            "ObjectLockEnabled": True,
            "PublicAccessBlockConfiguration": {
                "BlockPublicAcls": True,
                "BlockPublicPolicy": True,
                "IgnorePublicAcls": True,
                "RestrictPublicBuckets": True,
            },
        },
    )


def test_audit_bucket_is_separate_from_owner_data_bucket() -> None:
    template = synth_template()

    template.resource_count_is("AWS::S3::Bucket", 2)
    template.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "BucketName": "pios-core-pilot-example-audit-test1234",
            "VersioningConfiguration": {"Status": "Enabled"},
            "PublicAccessBlockConfiguration": {
                "BlockPublicAcls": True,
                "BlockPublicPolicy": True,
                "IgnorePublicAcls": True,
                "RestrictPublicBuckets": True,
            },
        },
    )


def test_owner_surface_is_disabled_by_default() -> None:
    template = synth_template()

    template.resource_count_is("AWS::CloudFront::Distribution", 0)
    template.resource_count_is("AWS::Cognito::UserPool", 0)
    template.resource_count_is("AWS::Lambda::Function", 1)


def test_owner_surface_creates_private_cloudfront_cognito_path() -> None:
    template = synth_owner_surface_template()
    rendered = json.dumps(template.to_json())

    template.resource_count_is("AWS::Cognito::UserPool", 1)
    template.has_resource_properties(
        "AWS::Cognito::UserPool",
        {
            "UserPoolName": "pios-core-pilot-example-owner-surface",
            "MfaConfiguration": "ON",
            "AdminCreateUserConfig": {"AllowAdminCreateUserOnly": True},
            "AccountRecoverySetting": {
                "RecoveryMechanisms": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Name": "admin_only",
                            }
                        )
                    ]
                )
            },
        },
    )
    template.has_resource_properties(
        "AWS::Cognito::UserPoolClient",
        {
            "AllowedOAuthFlows": ["code"],
            "AllowedOAuthScopes": ["openid", "email", "profile"],
            "CallbackURLs": ["https://d111111abcdef8.cloudfront.net/oauth2/callback"],
            "GenerateSecret": False,
            "SupportedIdentityProviders": ["COGNITO"],
        },
    )
    template.has_resource_properties(
        "AWS::Cognito::UserPoolUser",
        {
            "Username": "owner@example.com",
            "DesiredDeliveryMediums": ["EMAIL"],
        },
    )
    template.has_resource_properties(
        "AWS::CloudFront::OriginAccessControl",
        {
            "OriginAccessControlConfig": {
                "Name": "pios-core-pilot-example-owner-surface-oac",
                "OriginAccessControlOriginType": "s3",
                "SigningBehavior": "always",
                "SigningProtocol": "sigv4",
            }
        },
    )
    template.has_resource_properties(
        "AWS::CloudFront::Distribution",
        {
            "DistributionConfig": Match.object_like(
                {
                    "DefaultRootObject": "dash/pages/aws-operational-core/index.html",
                    "Enabled": True,
                    "Logging": Match.object_like(
                        {
                            "Prefix": "cloudfront/owner-surface/",
                        }
                    ),
                }
            )
        },
    )
    template.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "BucketName": "pios-core-pilot-example-owner-surface-logs-test1234",
            "LifecycleConfiguration": {
                "Rules": [
                    Match.object_like(
                        {
                            "ExpirationInDays": 90,
                            "NoncurrentVersionExpiration": {
                                "NoncurrentDays": 90,
                            },
                            "Status": "Enabled",
                        }
                    )
                ]
            },
            "OwnershipControls": {
                "Rules": [{"ObjectOwnership": "ObjectWriter"}]
            },
            "AccessControl": "LogDeliveryWrite",
            "PublicAccessBlockConfiguration": {
                "BlockPublicAcls": True,
                "BlockPublicPolicy": True,
                "IgnorePublicAcls": True,
                "RestrictPublicBuckets": True,
            },
        },
    )
    assert "viewer-request" in rendered
    assert "pios_owner_surface_id" in rendered
    assert ".auth." in rendered
    assert ".amazoncognito.com" in rendered
    assert "AllowCloudFrontOwnerSurfaceDerivedDecrypt" in rendered
    assert "DenyCloudFrontOwnerSurfaceReadOutsideDerived" in rendered


def test_owner_surface_requires_callback_domain() -> None:
    app = cdk.App()

    try:
        PiosCoreStack(
            app,
            "InvalidOwnerSurfaceStack",
            env_name="pilot",
            owner_id="owner_example",
            owner_slug="example",
            bucket_suffix="test1234",
            retention_days=90,
            operator_admin_principal_arn=OPERATOR_PRINCIPAL_ARN,
            readonly_audit_principal_arn=AUDIT_PRINCIPAL_ARN,
            resource_name_prefix="PiosCorePilotExample",
            owner_surface_config=OwnerSurfaceConfig(enabled=True),
        )
    except ValueError as exc:
        assert "owner_surface" in str(exc)
    else:
        raise AssertionError("owner surface should require a callback domain")


def test_cloudtrail_and_access_analyzer_are_enabled() -> None:
    template = synth_template()
    rendered = json.dumps(template.to_json())

    template.has_resource_properties(
        "AWS::CloudTrail::Trail",
        {
            "TrailName": "pios-core-pilot-example-audit-trail",
            "EnableLogFileValidation": True,
            "IncludeGlobalServiceEvents": True,
            "IsMultiRegionTrail": True,
            "S3KeyPrefix": "cloudtrail",
            "EventSelectors": Match.array_with(
                [
                    Match.object_like(
                        {
                            "IncludeManagementEvents": True,
                            "ReadWriteType": "All",
                        }
                    ),
                        Match.object_like(
                            {
                                "DataResources": Match.array_with(
                                    [
                                        Match.object_like(
                                            {
                                                "Type": "AWS::S3::Object",
                                                "Values": Match.any_value(),
                                            }
                                        ),
                                    ]
                                ),
                                "ReadWriteType": "WriteOnly",
                            }
                        ),
                ]
            ),
        },
    )
    template.has_resource_properties(
        "AWS::AccessAnalyzer::Analyzer",
        {
            "AnalyzerName": "pios-core-pilot-example-account-analyzer",
            "Type": "ACCOUNT",
        },
    )
    assert "/originals/" in rendered
    assert "/events/" in rendered


def test_bucket_suffix_placeholder_is_rejected() -> None:
    app = cdk.App()

    try:
        PiosCoreStack(
            app,
            "InvalidSuffixStack",
            env_name="pilot",
            owner_id="owner_example",
            owner_slug="example",
            bucket_suffix="generate8",
            retention_days=90,
            operator_admin_principal_arn=OPERATOR_PRINCIPAL_ARN,
            readonly_audit_principal_arn=AUDIT_PRINCIPAL_ARN,
            resource_name_prefix="PiosCorePilotExample",
        )
    except ValueError as exc:
        assert "bucket_suffix" in str(exc)
    else:
        raise AssertionError("placeholder bucket suffix should be rejected")


def test_human_principal_arns_are_required() -> None:
    app = cdk.App()

    try:
        PiosCoreStack(
            app,
            "MissingPrincipalStack",
            env_name="pilot",
            owner_id="owner_example",
            owner_slug="example",
            bucket_suffix="test1234",
            retention_days=90,
            operator_admin_principal_arn="None",
            readonly_audit_principal_arn=AUDIT_PRINCIPAL_ARN,
            resource_name_prefix="PiosCorePilotExample",
        )
    except ValueError as exc:
        assert "operator_admin_principal_arn" in str(exc)
    else:
        raise AssertionError("missing operator principal should be rejected")


def test_human_principal_arns_must_not_be_account_root() -> None:
    app = cdk.App()

    try:
        PiosCoreStack(
            app,
            "InvalidPrincipalStack",
            env_name="pilot",
            owner_id="owner_example",
            owner_slug="example",
            bucket_suffix="test1234",
            retention_days=90,
            operator_admin_principal_arn=OPERATOR_PRINCIPAL_ARN,
            readonly_audit_principal_arn="arn:aws:iam::123456789012:root",
            resource_name_prefix="PiosCorePilotExample",
        )
    except ValueError as exc:
        assert "readonly_audit_principal_arn" in str(exc)
    else:
        raise AssertionError("account root principal should be rejected")


def test_human_principal_arns_must_be_distinct_by_default() -> None:
    app = cdk.App()

    try:
        PiosCoreStack(
            app,
            "InvalidSameHumanPrincipalsStack",
            env_name="pilot",
            owner_id="owner_example",
            owner_slug="example",
            bucket_suffix="test1234",
            retention_days=90,
            operator_admin_principal_arn=OPERATOR_PRINCIPAL_ARN,
            readonly_audit_principal_arn=OPERATOR_PRINCIPAL_ARN,
            resource_name_prefix="PiosCorePilotExample",
        )
    except ValueError as exc:
        assert "must be distinct" in str(exc)
    else:
        raise AssertionError("collapsed human principals should be rejected")


def test_human_principal_arns_can_match_only_with_explicit_override() -> None:
    app = cdk.App()

    stack = PiosCoreStack(
        app,
        "AllowedSameHumanPrincipalsStack",
        env_name="pilot",
        owner_id="owner_example",
        owner_slug="example",
        bucket_suffix="test1234",
        retention_days=90,
        operator_admin_principal_arn=OPERATOR_PRINCIPAL_ARN,
        readonly_audit_principal_arn=OPERATOR_PRINCIPAL_ARN,
        resource_name_prefix="PiosCorePilotExample",
        allow_same_human_principals=True,
    )

    template = Template.from_stack(stack)
    template.has_resource_properties(
        "AWS::IAM::Role",
        {"RoleName": "PiosCorePilotExampleOperatorAdmin"},
    )


def test_five_zone_kms_keys_exist() -> None:
    template = synth_template()

    template.resource_count_is("AWS::KMS::Key", 5)
    for zone in ["originals", "events", "knowledge", "derived", "system"]:
        template.has_resource_properties(
            "AWS::KMS::Alias",
            {
                "AliasName": f"alias/pios-core-pilot-example-{zone}",
            },
        )


def test_kms_option_b_adds_scoped_usage_grants_without_removing_root_admin() -> None:
    template_json = synth_template_json()
    rendered_keys = json.dumps(
        {
            logical_id: resource
            for logical_id, resource in template_json["Resources"].items()
            if resource["Type"] == "AWS::KMS::Key"
        }
    )

    assert "kms:*" in rendered_keys
    assert "AllowApiOriginalsKeyUsage" in rendered_keys
    assert "AllowInboxWorkerOriginalsKeyUsage" in rendered_keys
    assert "AllowLargeObjectIngestOriginalsKeyUsage" in rendered_keys
    assert "AllowExportOriginalsKeyUsage" in rendered_keys
    assert "AllowLargeObjectIngestEventsKeyUsage" in rendered_keys
    assert "AllowHistoryPublisherEventsKeyUsage" in rendered_keys
    assert "AllowReadOnlyAuditEventsKeyUsage" in rendered_keys
    assert "AllowHistoryPublisherDerivedKeyUsage" in rendered_keys
    assert "AllowReadOnlyAuditSystemKeyUsage" in rendered_keys

    assert "AllowHistoryPublisherOriginalsKeyUsage" not in rendered_keys
    assert "AllowReadOnlyAuditOriginalsKeyUsage" not in rendered_keys
    assert "AllowInboxWorkerDerivedKeyUsage" not in rendered_keys
    assert "AllowOperatorAdmin" not in rendered_keys


def test_large_object_ingest_role_is_write_only_for_protected_zones() -> None:
    template_json = synth_template_json()
    rendered = rendered_statements_for_role(
        template_json,
        "PiosCorePilotExampleLargeObjectIngestRole",
    )

    assert "WriteOriginalsObjects" in rendered
    assert "WriteEventsObjects" in rendered
    assert "EncryptOriginalsKey" in rendered
    assert "EncryptEventsKey" in rendered
    assert "DecryptOriginalsKeyForMultipart" in rendered
    assert "DecryptEventsKeyForMultipart" in rendered

    assert "ReadOriginalsObjects" not in rendered
    assert "ReadEventsObjects" not in rendered
    assert "WriteKnowledgeObjects" not in rendered
    assert "WriteDerivedObjects" not in rendered
    assert "WriteSystemObjects" not in rendered
    assert "dynamodb:" not in rendered


def test_bucket_policy_denies_wrong_kms_key_by_prefix() -> None:
    template = synth_template()
    rendered = json.dumps(template.to_json())

    assert "s3:CreateMultipartUpload" not in rendered
    assert "PiosCorePilotExampleLargeObjectIngestRole" in rendered

    template.has_resource_properties(
        "AWS::S3::BucketPolicy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Sid": "DenyObjectWritesOutsideApprovedCorePrefixes",
                                "Effect": "Deny",
                                "Action": "s3:PutObject",
                                "NotResource": Match.any_value(),
                            }
                        )
                    ]
                )
            }
        },
    )

    for zone in ["Originals", "Events"]:
        template.has_resource_properties(
            "AWS::S3::BucketPolicy",
            {
                "PolicyDocument": {
                    "Statement": Match.array_with(
                        [
                            Match.object_like(
                                {
                                    "Sid": f"DenyNonKmsEncryptionFor{zone}Prefix",
                                    "Effect": "Deny",
                                    "Action": "s3:PutObject",
                                    "Condition": {
                                        "StringNotEquals": {
                                            "s3:x-amz-server-side-encryption": "aws:kms",
                                        },
                                        "ArnNotEquals": Match.any_value(),
                                    },
                                }
                            ),
                            Match.object_like(
                                {
                                    "Sid": f"DenyWrongKmsKeyFor{zone}Prefix",
                                    "Effect": "Deny",
                                    "Action": "s3:PutObject",
                                    "Condition": {
                                        "StringNotEquals": Match.object_like(
                                            {
                                                "s3:x-amz-server-side-encryption-aws-kms-key-id": Match.any_value(),
                                            }
                                        ),
                                        "ArnNotEquals": Match.any_value(),
                                    },
                                }
                            )
                        ]
                    )
                }
            },
        )

    for zone in ["Knowledge", "Derived", "System"]:
        template.has_resource_properties(
            "AWS::S3::BucketPolicy",
            {
                "PolicyDocument": {
                    "Statement": Match.array_with(
                        [
                            Match.object_like(
                                {
                                    "Sid": f"DenyNonKmsEncryptionFor{zone}Prefix",
                                    "Effect": "Deny",
                                    "Action": "s3:PutObject",
                                    "Condition": {
                                        "StringNotEquals": {
                                            "s3:x-amz-server-side-encryption": "aws:kms",
                                        },
                                    },
                                }
                            ),
                            Match.object_like(
                                {
                                    "Sid": f"DenyWrongKmsKeyFor{zone}Prefix",
                                    "Effect": "Deny",
                                    "Action": "s3:PutObject",
                                    "Condition": {
                                        "StringNotEquals": Match.object_like(
                                            {
                                                "s3:x-amz-server-side-encryption-aws-kms-key-id": Match.any_value(),
                                            }
                                        ),
                                    },
                                }
                            )
                        ]
                    )
                }
            },
        )


def test_protected_prefixes_require_object_lock_headers() -> None:
    template = synth_template()
    rendered = json.dumps(template.to_json())

    assert "DenyObjectLockRetentionAbovePilotDays" not in rendered

    for zone in ["Originals", "Events"]:
        template.has_resource_properties(
            "AWS::S3::BucketPolicy",
            {
                "PolicyDocument": {
                    "Statement": Match.array_with(
                        [
                            Match.object_like(
                                {
                                    "Sid": f"DenyMissingObjectLockModeFor{zone}Prefix",
                                    "Effect": "Deny",
                                    "Action": "s3:PutObject",
                                    "Condition": {
                                        "StringNotEquals": {
                                            "s3:object-lock-mode": "GOVERNANCE",
                                        },
                                        "ArnNotEquals": Match.any_value(),
                                    },
                                }
                            ),
                            Match.object_like(
                                {
                                    "Sid": (
                                        "DenyMissingObjectLockRetentionFor"
                                        f"{zone}Prefix"
                                    ),
                                    "Effect": "Deny",
                                    "Action": "s3:PutObject",
                                    "Condition": {
                                        "Null": {
                                            "s3:object-lock-remaining-retention-days": "true",
                                        },
                                        "ArnNotEquals": Match.any_value(),
                                    },
                                }
                            ),
                            Match.object_like(
                                {
                                    "Sid": (
                                        "DenyObjectLockRetentionBelowPilotDaysFor"
                                        f"{zone}Prefix"
                                    ),
                                    "Effect": "Deny",
                                    "Action": "s3:PutObject",
                                    "Condition": {
                                        "NumericLessThan": {
                                            "s3:object-lock-remaining-retention-days": 90,
                                        },
                                        "ArnNotEquals": Match.any_value(),
                                    },
                                }
                            ),
                        ]
                    )
                }
            },
        )


def test_dynamodb_table_uses_pointer_index_keys() -> None:
    template = synth_template()

    template.has_resource_properties(
        "AWS::DynamoDB::Table",
        {
            "TableName": "pios-core-pilot-example-index",
            "KeySchema": [
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            "BillingMode": "PAY_PER_REQUEST",
            "SSESpecification": {
                "KMSMasterKeyId": Match.any_value(),
                "SSEEnabled": True,
                "SSEType": "KMS",
            },
            "PointInTimeRecoverySpecification": {
                "PointInTimeRecoveryEnabled": True,
            },
        },
    )


def test_backup_plan_covers_owner_bucket_and_index_table() -> None:
    template = synth_template()

    template.has_resource_properties(
        "AWS::IAM::Role",
        {
            "RoleName": "PiosCorePilotExampleBackupServiceRole",
            "AssumeRolePolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Action": "sts:AssumeRole",
                                "Principal": {"Service": "backup.amazonaws.com"},
                            }
                        )
                    ]
                )
            },
        },
    )
    rendered = json.dumps(template.to_json()["Resources"])
    assert "AWSBackupServiceRolePolicyForS3Backup" in rendered
    assert "AWSBackupServiceRolePolicyForS3Restore" in rendered
    template.has_resource_properties(
        "AWS::Backup::BackupVault",
        {
            "BackupVaultName": "pios-core-pilot-example-backup-vault",
            "EncryptionKeyArn": Match.any_value(),
        },
    )
    template.has_resource_properties(
        "AWS::Backup::BackupPlan",
        {
            "BackupPlan": {
                "BackupPlanName": "pios-core-pilot-example-daily-backup",
                "BackupPlanRule": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Lifecycle": {"DeleteAfterDays": 35},
                                "RuleName": "Daily",
                                "TargetBackupVault": Match.any_value(),
                            }
                        )
                    ]
                ),
            },
        },
    )
    template.has_resource_properties(
        "AWS::Backup::BackupSelection",
        {
            "BackupSelection": {
                "SelectionName": "pios-core-pilot-example-core-backup-selection",
                "Resources": Match.array_with(
                    [
                        {"Fn::GetAtt": ["OwnerBucketCA74EB07", "Arn"]},
                        {"Fn::GetAtt": ["PointerIndexTable833856B5", "Arn"]},
                    ]
                ),
            }
        },
    )
    template.has_resource_properties(
        "AWS::IAM::Policy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Sid": "UseOriginalsKeyForAwsBackup",
                                "Action": ["kms:Decrypt", "kms:DescribeKey"],
                            }
                        ),
                        Match.object_like(
                            {
                                "Sid": "UseSystemKeyForAwsBackup",
                                "Action": Match.array_with(
                                    [
                                        "kms:Decrypt",
                                        "kms:Encrypt",
                                        "kms:GenerateDataKey",
                                    ]
                                ),
                            }
                        ),
                    ]
                )
            },
            "Roles": [{"Ref": Match.string_like_regexp("BackupServiceRole")}],
        },
    )


def test_bypass_governance_retention_is_only_on_operator_policy() -> None:
    template = synth_template()

    template.has_resource_properties(
        "AWS::IAM::Policy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Sid": "AllowGovernanceBypassForEmergencyOperatorOnly",
                                "Action": "s3:BypassGovernanceRetention",
                                "Effect": "Allow",
                            }
                        )
                    ]
                )
            },
            "Roles": [{"Ref": Match.string_like_regexp("OperatorAdminRole")}],
        },
    )
    rendered = json.dumps(template.to_json()["Resources"])

    assert rendered.count("s3:BypassGovernanceRetention") == 1


def test_human_roles_trust_named_principals_not_account_root() -> None:
    template = synth_template()

    template.has_resource_properties(
        "AWS::IAM::Role",
        {
            "RoleName": "PiosCorePilotExampleOperatorAdmin",
            "AssumeRolePolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Action": "sts:AssumeRole",
                                "Condition": {
                                    "Bool": {
                                        "aws:MultiFactorAuthPresent": "true",
                                    }
                                },
                            }
                        )
                    ]
                )
            },
        },
    )
    template.has_resource_properties(
        "AWS::IAM::Role",
        {
            "RoleName": "PiosCorePilotExampleLargeObjectIngestRole",
            "AssumeRolePolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Action": "sts:AssumeRole",
                                "Condition": {
                                    "Bool": {
                                        "aws:MultiFactorAuthPresent": "true",
                                    }
                                },
                            }
                        )
                    ]
                )
            },
        },
    )
    role_trust_policies = []
    for resource in template.to_json()["Resources"].values():
        if resource["Type"] == "AWS::IAM::Role":
            role_trust_policies.append(resource["Properties"]["AssumeRolePolicyDocument"])
    rendered = json.dumps(role_trust_policies)

    assert AUDIT_PRINCIPAL_ARN in rendered
    assert OPERATOR_PRINCIPAL_ARN in rendered
    assert ":root" not in rendered


def test_inbox_worker_zone_permissions_are_limited() -> None:
    template_json = synth_template_json()
    rendered = rendered_statements_for_role(
        template_json,
        "PiosCorePilotExampleInboxWorkerRole",
    )

    assert "ReadOriginalsObjects" in rendered
    assert "WriteOriginalsObjects" in rendered
    assert "WriteEventsObjects" in rendered
    assert "ReadSystemObjects" in rendered
    assert "WriteSystemObjects" in rendered
    assert "ReadPointerIndex" in rendered
    assert "WritePointerIndex" in rendered

    assert "ReadEventsObjects" not in rendered
    assert "ReadKnowledgeObjects" not in rendered
    assert "WriteKnowledgeObjects" not in rendered
    assert "ReadDerivedObjects" not in rendered
    assert "WriteDerivedObjects" not in rendered
    assert "KnowledgeKey" not in rendered
    assert "DerivedKey" not in rendered


def test_history_publisher_zone_permissions_are_limited() -> None:
    template_json = synth_template_json()
    rendered = rendered_statements_for_role(
        template_json,
        "PiosCorePilotExampleHistoryPublisherRole",
    )

    assert "ReadEventsObjects" in rendered
    assert "ReadDerivedObjects" in rendered
    assert "WriteDerivedObjects" in rendered
    assert "ReadSystemObjects" in rendered
    assert "WriteSystemObjects" in rendered

    assert "ReadOriginalsObjects" not in rendered
    assert "WriteOriginalsObjects" not in rendered
    assert "ReadKnowledgeObjects" not in rendered
    assert "WriteKnowledgeObjects" not in rendered
    assert "OriginalsKey" not in rendered
    assert "KnowledgeKey" not in rendered


def test_readonly_audit_role_has_no_write_or_originals_access() -> None:
    template_json = synth_template_json()
    rendered = rendered_statements_for_role(
        template_json,
        "PiosCorePilotExampleReadOnlyAuditRole",
    )

    assert "ReadEventsObjects" in rendered
    assert "ReadSystemObjects" in rendered
    assert "ReadPointerIndex" in rendered

    assert "Write" not in rendered
    assert "s3:PutObject" not in rendered
    assert "dynamodb:PutItem" not in rendered
    assert "OriginalsKey" not in rendered
    assert "KnowledgeKey" not in rendered
    assert "DerivedKey" not in rendered


def test_operational_api_route_is_iam_authorized() -> None:
    template = synth_template()
    template_json = template.to_json()

    template.has_resource_properties(
        "AWS::ApiGateway::RestApi",
        {
            "Name": "pios-core-pilot-example-operational-api",
            "EndpointConfiguration": {"Types": ["REGIONAL"]},
        },
    )
    template.has_resource_properties(
        "AWS::ApiGateway::Method",
        {
            "HttpMethod": "POST",
            "AuthorizationType": "AWS_IAM",
            "Integration": {
                "IntegrationHttpMethod": "POST",
                "Type": "AWS_PROXY",
            },
        },
    )
    iam_post_methods = [
        resource
        for resource in template_json["Resources"].values()
        if resource["Type"] == "AWS::ApiGateway::Method"
        and resource["Properties"].get("HttpMethod") == "POST"
        and resource["Properties"].get("AuthorizationType") == "AWS_IAM"
    ]
    iam_get_methods = [
        resource
        for resource in template_json["Resources"].values()
        if resource["Type"] == "AWS::ApiGateway::Method"
        and resource["Properties"].get("HttpMethod") == "GET"
        and resource["Properties"].get("AuthorizationType") == "AWS_IAM"
    ]
    assert len(iam_post_methods) == 2
    assert len(iam_get_methods) == 1
    template.has_output("OperationalApiUrl", {})


def test_operational_api_lambda_uses_api_role_and_core_environment() -> None:
    template = synth_template()

    template.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "FunctionName": "pios-core-pilot-example-operational-api",
            "Handler": "lambda_handler.handler",
            "Runtime": "python3.12",
            "Role": {"Fn::GetAtt": [Match.string_like_regexp("ApiRole"), "Arn"]},
            "Environment": {
                "Variables": Match.object_like(
                    {
                        "OWNER_BUCKET_NAME": {"Ref": "OwnerBucketCA74EB07"},
                        "INDEX_TABLE_NAME": {"Ref": "PointerIndexTable833856B5"},
                        "OWNER_ID": "owner_example",
                        "RETENTION_DAYS": "90",
                    }
                )
            },
        },
    )


def test_export_role_reads_all_zones_but_writes_only_system() -> None:
    template_json = synth_template_json()
    rendered = rendered_statements_for_role(template_json, "PiosCorePilotExampleExportRole")

    for zone in ["Originals", "Events", "Knowledge", "Derived", "System"]:
        assert f"Read{zone}Objects" in rendered
        assert f"Decrypt{zone}Key" in rendered

    assert "WriteSystemObjects" in rendered
    assert "EncryptSystemKey" in rendered

    assert "WriteOriginalsObjects" not in rendered
    assert "WriteEventsObjects" not in rendered
    assert "WriteKnowledgeObjects" not in rendered
    assert "WriteDerivedObjects" not in rendered


def test_operator_role_has_bypass_but_no_data_access() -> None:
    template_json = synth_template_json()
    rendered = rendered_statements_for_role(
        template_json,
        "PiosCorePilotExampleOperatorAdmin",
    )

    assert "s3:BypassGovernanceRetention" in rendered
    assert "s3:GetObject" not in rendered
    assert "s3:PutObject" not in rendered
    assert "kms:Decrypt" not in rendered
    assert "dynamodb:" not in rendered
