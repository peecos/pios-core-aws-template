from dataclasses import dataclass
import re

import aws_cdk as cdk
from aws_cdk import (
    RemovalPolicy,
    Stack,
    aws_accessanalyzer as accessanalyzer,
    aws_backup as backup,
    aws_cloudtrail as cloudtrail,
    aws_dynamodb as dynamodb,
    aws_iam as iam,
    aws_kms as kms,
    aws_s3 as s3,
)
from constructs import Construct


CORE_ZONES = {
    "originals": "originals/",
    "events": "events/",
    "knowledge": "knowledge/",
    "derived": "derived/",
    "system": "system/",
}

PROTECTED_PREFIXES = ("originals", "events")
OBJECT_CREATE_ACTIONS = ["s3:PutObject"]
OBJECT_WRITE_ACTIONS = ["s3:PutObject"]
BUCKET_SUFFIX_PATTERN = re.compile(r"^[a-z0-9]{8}$")
IAM_PRINCIPAL_ARN_PATTERN = re.compile(
    r"^arn:(aws|aws-us-gov|aws-cn):iam::[0-9]{12}:(user|role)/[A-Za-z0-9+=,.@_/-]{1,256}$"
)
S3_READ_ACTIONS = ["s3:GetObject", "s3:GetObjectVersion"]
S3_WRITE_ACTIONS = [
    "s3:AbortMultipartUpload",
    "s3:PutObject",
]
S3_PROTECTED_WRITE_ACTIONS = S3_WRITE_ACTIONS + ["s3:PutObjectRetention"]
KMS_READ_ACTIONS = ["kms:Decrypt", "kms:DescribeKey"]
KMS_WRITE_ACTIONS = [
    "kms:Encrypt",
    "kms:GenerateDataKey",
    "kms:GenerateDataKeyWithoutPlaintext",
    "kms:DescribeKey",
]


@dataclass(frozen=True)
class CoreKeySet:
    originals: kms.Key
    events: kms.Key
    knowledge: kms.Key
    derived: kms.Key
    system: kms.Key

    def by_zone(self) -> dict[str, kms.Key]:
        return {
            "originals": self.originals,
            "events": self.events,
            "knowledge": self.knowledge,
            "derived": self.derived,
            "system": self.system,
        }


class PiosCoreStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        env_name: str,
        owner_id: str,
        owner_slug: str,
        bucket_suffix: str,
        retention_days: int,
        operator_admin_principal_arn: str,
        readonly_audit_principal_arn: str,
        resource_name_prefix: str,
        allow_same_human_principals: bool = False,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self._validate_bucket_suffix(bucket_suffix)
        self._validate_principal_arn(
            operator_admin_principal_arn,
            "operator_admin_principal_arn",
        )
        self._validate_principal_arn(
            readonly_audit_principal_arn,
            "readonly_audit_principal_arn",
        )
        self._validate_human_principal_separation(
            operator_admin_principal_arn,
            readonly_audit_principal_arn,
            allow_same_human_principals,
        )

        self.env_name = env_name
        self.owner_id = owner_id
        self.owner_slug = owner_slug
        self.bucket_suffix = bucket_suffix
        self.retention_days = retention_days
        self.operator_admin_principal_arn = operator_admin_principal_arn
        self.readonly_audit_principal_arn = readonly_audit_principal_arn
        self.resource_name_prefix = resource_name_prefix
        self.allow_same_human_principals = allow_same_human_principals

        self.keys = self._create_kms_keys()
        self.owner_bucket = self._create_owner_bucket()
        self.audit_bucket = self._create_audit_bucket()
        self.index_table = self._create_index_table()
        self.roles = self._create_roles()
        self.backup_role = self._create_backup_role()
        self.backup_vault = self._create_backup_vault()
        self.backup_plan = self._create_backup_plan()

        self._add_role_zone_permissions()
        self._add_backup_role_kms_permissions()
        self._add_kms_option_b_usage_grants()
        self._add_kms_prefix_guards()
        self._add_object_lock_guards()
        self._create_audit_baseline()
        self._add_outputs()

    @property
    def name_prefix(self) -> str:
        return f"pios-core-{self.env_name}-{self.owner_slug}"

    def _validate_bucket_suffix(self, bucket_suffix: str) -> None:
        if (
            not isinstance(bucket_suffix, str)
            or bucket_suffix == "generate8"
            or not BUCKET_SUFFIX_PATTERN.fullmatch(bucket_suffix)
        ):
            raise ValueError(
                "bucket_suffix must be a pinned 8-character lowercase "
                "alphanumeric value, not the placeholder 'generate8'"
            )

    def _validate_principal_arn(self, principal_arn: str, field_name: str) -> None:
        if (
            not isinstance(principal_arn, str)
            or principal_arn in {"", "None", "none", "null"}
            or not IAM_PRINCIPAL_ARN_PATTERN.fullmatch(principal_arn)
            or principal_arn.endswith(":root")
            or "*" in principal_arn
        ):
            raise ValueError(
                f"{field_name} must be a pinned IAM user or role ARN, not root or a wildcard"
            )

    def _validate_human_principal_separation(
        self,
        operator_admin_principal_arn: str,
        readonly_audit_principal_arn: str,
        allow_same_human_principals: bool,
    ) -> None:
        if (
            operator_admin_principal_arn == readonly_audit_principal_arn
            and not allow_same_human_principals
        ):
            raise ValueError(
                "operator_admin_principal_arn and readonly_audit_principal_arn "
                "must be distinct unless allow_same_human_principals is explicitly true"
            )

    def _iam_principal(
        self,
        principal_arn: str,
        *,
        require_mfa: bool = False,
    ) -> iam.IPrincipal:
        principal = iam.ArnPrincipal(principal_arn)
        if require_mfa:
            return principal.with_conditions(
                {"Bool": {"aws:MultiFactorAuthPresent": "true"}}
            )
        return principal

    def _create_kms_keys(self) -> CoreKeySet:
        return CoreKeySet(
            originals=self._key_for_zone("originals"),
            events=self._key_for_zone("events"),
            knowledge=self._key_for_zone("knowledge"),
            derived=self._key_for_zone("derived"),
            system=self._key_for_zone("system"),
        )

    def _key_for_zone(self, zone: str) -> kms.Key:
        key = kms.Key(
            self,
            f"{zone.title()}Key",
            alias=f"alias/{self.name_prefix}-{zone}",
            enable_key_rotation=True,
            removal_policy=RemovalPolicy.RETAIN,
            description=f"PIOS Core {self.owner_id} {zone} zone key",
        )
        cdk.Tags.of(key).add("pi_os", "2.0")
        cdk.Tags.of(key).add("core_owner_id", self.owner_id)
        cdk.Tags.of(key).add("core_zone", zone)
        cdk.Tags.of(key).add("environment", self.env_name)
        return key

    def _create_owner_bucket(self) -> s3.Bucket:
        bucket = s3.Bucket(
            self,
            "OwnerBucket",
            bucket_name=f"{self.name_prefix}-{self.bucket_suffix}",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            object_lock_enabled=True,
            versioned=True,
            removal_policy=RemovalPolicy.RETAIN,
        )
        cdk.Tags.of(bucket).add("pi_os", "2.0")
        cdk.Tags.of(bucket).add("core_owner_id", self.owner_id)
        cdk.Tags.of(bucket).add("data_boundary", "owner_isolated")
        cdk.Tags.of(bucket).add("environment", self.env_name)
        return bucket

    def _create_audit_bucket(self) -> s3.Bucket:
        bucket = s3.Bucket(
            self,
            "AuditBucket",
            bucket_name=f"{self.name_prefix}-audit-{self.bucket_suffix}",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            versioned=True,
            removal_policy=RemovalPolicy.RETAIN,
        )
        cdk.Tags.of(bucket).add("pi_os", "2.0")
        cdk.Tags.of(bucket).add("core_owner_id", self.owner_id)
        cdk.Tags.of(bucket).add("data_boundary", "owner_audit")
        cdk.Tags.of(bucket).add("environment", self.env_name)
        return bucket

    def _create_index_table(self) -> dynamodb.Table:
        table = dynamodb.Table(
            self,
            "PointerIndexTable",
            table_name=f"{self.name_prefix}-index",
            partition_key=dynamodb.Attribute(
                name="PK",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="SK",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            encryption=dynamodb.TableEncryption.CUSTOMER_MANAGED,
            encryption_key=self.keys.system,
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=True,
            ),
            removal_policy=RemovalPolicy.RETAIN,
        )
        cdk.Tags.of(table).add("pi_os", "2.0")
        cdk.Tags.of(table).add("core_owner_id", self.owner_id)
        cdk.Tags.of(table).add("environment", self.env_name)
        return table

    def _create_backup_vault(self) -> backup.BackupVault:
        vault = backup.BackupVault(
            self,
            "BackupVault",
            backup_vault_name=f"{self.name_prefix}-backup-vault",
            encryption_key=self.keys.system,
            removal_policy=RemovalPolicy.RETAIN,
        )
        cdk.Tags.of(vault).add("pi_os", "2.0")
        cdk.Tags.of(vault).add("core_owner_id", self.owner_id)
        cdk.Tags.of(vault).add("environment", self.env_name)
        return vault

    def _create_backup_plan(self) -> backup.BackupPlan:
        plan = backup.BackupPlan(
            self,
            "BackupPlan",
            backup_plan_name=f"{self.name_prefix}-daily-backup",
            backup_vault=self.backup_vault,
        )
        plan.add_rule(backup.BackupPlanRule.daily(self.backup_vault))
        plan.add_selection(
            "CoreBackupSelection",
            backup_selection_name=f"{self.name_prefix}-core-backup-selection",
            role=self.backup_role,
            resources=[
                backup.BackupResource.from_arn(self.owner_bucket.bucket_arn),
                backup.BackupResource.from_dynamo_db_table(self.index_table),
            ],
        )
        cdk.Tags.of(plan).add("pi_os", "2.0")
        cdk.Tags.of(plan).add("core_owner_id", self.owner_id)
        cdk.Tags.of(plan).add("environment", self.env_name)
        return plan

    def _create_backup_role(self) -> iam.Role:
        role = iam.Role(
            self,
            "BackupServiceRole",
            role_name=self._role_name("BackupServiceRole"),
            assumed_by=iam.ServicePrincipal("backup.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AWSBackupServiceRolePolicyForBackup"
                ),
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "AWSBackupServiceRolePolicyForS3Backup"
                ),
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "AWSBackupServiceRolePolicyForS3Restore"
                )
            ],
        )
        cdk.Tags.of(role).add("pi_os", "2.0")
        cdk.Tags.of(role).add("core_owner_id", self.owner_id)
        cdk.Tags.of(role).add("environment", self.env_name)
        return role

    def _create_roles(self) -> dict[str, iam.Role]:
        service_principal = iam.ServicePrincipal("lambda.amazonaws.com")
        roles = {
            "api": self._role("ApiRole", self._role_name("ApiRole"), service_principal),
            "inbox_worker": self._role(
                "InboxWorkerRole",
                self._role_name("InboxWorkerRole"),
                service_principal,
            ),
            "history_publisher": self._role(
                "HistoryPublisherRole",
                self._role_name("HistoryPublisherRole"),
                service_principal,
            ),
            "readonly_audit": self._role(
                "ReadOnlyAuditRole",
                self._role_name("ReadOnlyAuditRole"),
                self._iam_principal(self.readonly_audit_principal_arn),
            ),
            "export": self._role(
                "ExportRole",
                self._role_name("ExportRole"),
                service_principal,
            ),
            "large_object_ingest": self._role(
                "LargeObjectIngestRole",
                self._role_name("LargeObjectIngestRole"),
                iam.CompositePrincipal(
                    service_principal,
                    self._iam_principal(
                        self.operator_admin_principal_arn,
                        require_mfa=True,
                    ),
                ),
            ),
            "emergency_operator": self._role(
                "OperatorAdminRole",
                self._role_name("OperatorAdmin"),
                self._iam_principal(
                    self.operator_admin_principal_arn,
                    require_mfa=True,
                ),
            ),
        }

        roles["emergency_operator"].add_to_policy(
            iam.PolicyStatement(
                sid="AllowGovernanceBypassForEmergencyOperatorOnly",
                actions=["s3:BypassGovernanceRetention"],
                resources=[self.owner_bucket.arn_for_objects("*")],
            )
        )
        return roles

    def _role_name(self, suffix: str) -> str:
        return f"{self.resource_name_prefix}{suffix}"

    def _role(
        self,
        construct_id: str,
        role_name: str,
        assumed_by: iam.IPrincipal,
    ) -> iam.Role:
        role = iam.Role(
            self,
            construct_id,
            role_name=role_name,
            assumed_by=assumed_by,
        )
        cdk.Tags.of(role).add("pi_os", "2.0")
        cdk.Tags.of(role).add("core_owner_id", self.owner_id)
        cdk.Tags.of(role).add("environment", self.env_name)
        return role

    def _add_role_zone_permissions(self) -> None:
        # ApiRole is the governed Core API boundary for owner-approved access.
        for zone in CORE_ZONES:
            self._grant_zone_read_write(self.roles["api"], zone)
        self._grant_index_read_write(self.roles["api"])

        self._grant_zone_read_write(self.roles["inbox_worker"], "originals")
        self._grant_zone_write(self.roles["inbox_worker"], "events")
        self._grant_zone_read_write(self.roles["inbox_worker"], "system")
        self._grant_index_read_write(self.roles["inbox_worker"])

        self._grant_zone_read(self.roles["history_publisher"], "events")
        self._grant_zone_read_write(self.roles["history_publisher"], "derived")
        self._grant_zone_read_write(self.roles["history_publisher"], "system")
        self._grant_index_read_write(self.roles["history_publisher"])

        for zone in CORE_ZONES:
            self._grant_zone_read(self.roles["export"], zone)
        self._grant_zone_write(self.roles["export"], "system")
        self._grant_index_read_write(self.roles["export"])

        self._grant_zone_write(self.roles["large_object_ingest"], "originals")
        self._grant_zone_write(self.roles["large_object_ingest"], "events")
        self._grant_kms_read_for_multipart(self.roles["large_object_ingest"], "originals")
        self._grant_kms_read_for_multipart(self.roles["large_object_ingest"], "events")

        self._grant_zone_read(self.roles["readonly_audit"], "events")
        self._grant_zone_read(self.roles["readonly_audit"], "system")
        self._grant_index_read(self.roles["readonly_audit"])

    def _add_backup_role_kms_permissions(self) -> None:
        for zone, key in self.keys.by_zone().items():
            actions = KMS_READ_ACTIONS
            if zone == "system":
                actions = KMS_READ_ACTIONS + KMS_WRITE_ACTIONS
            self.backup_role.add_to_policy(
                iam.PolicyStatement(
                    sid=f"Use{zone.title()}KeyForAwsBackup",
                    actions=sorted(set(actions)),
                    resources=[key.key_arn],
                )
            )

    def _grant_zone_read_write(self, role: iam.Role, zone: str) -> None:
        self._grant_zone_read(role, zone)
        self._grant_zone_write(role, zone)

    def _grant_zone_read(self, role: iam.Role, zone: str) -> None:
        self._grant_bucket_list_for_zone(role, zone)
        role.add_to_policy(
            iam.PolicyStatement(
                sid=f"Read{zone.title()}Objects",
                actions=S3_READ_ACTIONS,
                resources=[self._zone_object_arn(zone)],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid=f"Decrypt{zone.title()}Key",
                actions=KMS_READ_ACTIONS,
                resources=[self.keys.by_zone()[zone].key_arn],
            )
        )

    def _grant_zone_write(self, role: iam.Role, zone: str) -> None:
        role.add_to_policy(
            iam.PolicyStatement(
                sid=f"Write{zone.title()}Objects",
                actions=(
                    S3_PROTECTED_WRITE_ACTIONS
                    if zone in PROTECTED_PREFIXES
                    else S3_WRITE_ACTIONS
                ),
                resources=[self._zone_object_arn(zone)],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid=f"Encrypt{zone.title()}Key",
                actions=KMS_WRITE_ACTIONS,
                resources=[self.keys.by_zone()[zone].key_arn],
            )
        )

    def _grant_kms_read_for_multipart(self, role: iam.Role, zone: str) -> None:
        role.add_to_policy(
            iam.PolicyStatement(
                sid=f"Decrypt{zone.title()}KeyForMultipart",
                actions=KMS_READ_ACTIONS,
                resources=[self.keys.by_zone()[zone].key_arn],
            )
        )

    def _grant_bucket_list_for_zone(self, role: iam.Role, zone: str) -> None:
        role.add_to_policy(
            iam.PolicyStatement(
                sid=f"List{zone.title()}Prefix",
                actions=["s3:ListBucket"],
                resources=[self.owner_bucket.bucket_arn],
                conditions={
                    "StringLike": {
                        "s3:prefix": [
                            CORE_ZONES[zone],
                            f"{CORE_ZONES[zone]}*",
                        ]
                    }
                },
            )
        )

    def _grant_index_read(self, role: iam.Role) -> None:
        role.add_to_policy(
            iam.PolicyStatement(
                sid="ReadPointerIndex",
                actions=[
                    "dynamodb:BatchGetItem",
                    "dynamodb:DescribeTable",
                    "dynamodb:GetItem",
                    "dynamodb:Query",
                ],
                resources=[self.index_table.table_arn],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="DecryptSystemKeyForPointerIndex",
                actions=KMS_READ_ACTIONS,
                resources=[self.keys.system.key_arn],
            )
        )

    def _grant_index_read_write(self, role: iam.Role) -> None:
        self._grant_index_read(role)
        role.add_to_policy(
            iam.PolicyStatement(
                sid="WritePointerIndex",
                actions=[
                    "dynamodb:BatchWriteItem",
                    "dynamodb:DeleteItem",
                    "dynamodb:PutItem",
                    "dynamodb:UpdateItem",
                ],
                resources=[self.index_table.table_arn],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="EncryptSystemKeyForPointerIndex",
                actions=KMS_WRITE_ACTIONS,
                resources=[self.keys.system.key_arn],
            )
        )

    def _add_kms_option_b_usage_grants(self) -> None:
        grants_by_zone = {
            "originals": [
                ("Api", self.roles["api"], KMS_READ_ACTIONS + KMS_WRITE_ACTIONS),
                (
                    "InboxWorker",
                    self.roles["inbox_worker"],
                    KMS_READ_ACTIONS + KMS_WRITE_ACTIONS,
                ),
                (
                    "LargeObjectIngest",
                    self.roles["large_object_ingest"],
                    KMS_READ_ACTIONS + KMS_WRITE_ACTIONS,
                ),
                ("Export", self.roles["export"], KMS_READ_ACTIONS),
                ("Backup", self.backup_role, KMS_READ_ACTIONS),
            ],
            "events": [
                ("Api", self.roles["api"], KMS_READ_ACTIONS + KMS_WRITE_ACTIONS),
                ("InboxWorker", self.roles["inbox_worker"], KMS_WRITE_ACTIONS),
                (
                    "LargeObjectIngest",
                    self.roles["large_object_ingest"],
                    KMS_READ_ACTIONS + KMS_WRITE_ACTIONS,
                ),
                ("HistoryPublisher", self.roles["history_publisher"], KMS_READ_ACTIONS),
                ("Export", self.roles["export"], KMS_READ_ACTIONS),
                ("ReadOnlyAudit", self.roles["readonly_audit"], KMS_READ_ACTIONS),
                ("Backup", self.backup_role, KMS_READ_ACTIONS),
            ],
            "knowledge": [
                ("Api", self.roles["api"], KMS_READ_ACTIONS + KMS_WRITE_ACTIONS),
                ("Export", self.roles["export"], KMS_READ_ACTIONS),
                ("Backup", self.backup_role, KMS_READ_ACTIONS),
            ],
            "derived": [
                ("Api", self.roles["api"], KMS_READ_ACTIONS + KMS_WRITE_ACTIONS),
                (
                    "HistoryPublisher",
                    self.roles["history_publisher"],
                    KMS_READ_ACTIONS + KMS_WRITE_ACTIONS,
                ),
                ("Export", self.roles["export"], KMS_READ_ACTIONS),
                ("Backup", self.backup_role, KMS_READ_ACTIONS),
            ],
            "system": [
                ("Api", self.roles["api"], KMS_READ_ACTIONS + KMS_WRITE_ACTIONS),
                (
                    "InboxWorker",
                    self.roles["inbox_worker"],
                    KMS_READ_ACTIONS + KMS_WRITE_ACTIONS,
                ),
                (
                    "HistoryPublisher",
                    self.roles["history_publisher"],
                    KMS_READ_ACTIONS + KMS_WRITE_ACTIONS,
                ),
                ("Export", self.roles["export"], KMS_READ_ACTIONS + KMS_WRITE_ACTIONS),
                ("ReadOnlyAudit", self.roles["readonly_audit"], KMS_READ_ACTIONS),
                ("Backup", self.backup_role, KMS_READ_ACTIONS + KMS_WRITE_ACTIONS),
            ],
        }

        for zone, grants in grants_by_zone.items():
            key = self.keys.by_zone()[zone]
            for label, role, actions in grants:
                key.add_to_resource_policy(
                    iam.PolicyStatement(
                        sid=f"Allow{label}{zone.title()}KeyUsage",
                        actions=sorted(set(actions)),
                        principals=[iam.ArnPrincipal(role.role_arn)],
                        resources=["*"],
                    )
                )

    def _zone_object_arn(self, zone: str) -> str:
        return self.owner_bucket.arn_for_objects(f"{CORE_ZONES[zone]}*")

    def _add_kms_prefix_guards(self) -> None:
        approved_zone_resources = [
            self.owner_bucket.arn_for_objects(f"{prefix}*")
            for prefix in CORE_ZONES.values()
        ]
        self.owner_bucket.add_to_resource_policy(
            iam.PolicyStatement(
                sid="DenyObjectWritesOutsideApprovedCorePrefixes",
                effect=iam.Effect.DENY,
                principals=[iam.AnyPrincipal()],
                actions=OBJECT_CREATE_ACTIONS,
                not_resources=approved_zone_resources,
            )
        )

        for zone, prefix in CORE_ZONES.items():
            key = self.keys.by_zone()[zone]
            self.owner_bucket.add_to_resource_policy(
                iam.PolicyStatement(
                    sid=f"DenyNonKmsEncryptionFor{zone.title()}Prefix",
                    effect=iam.Effect.DENY,
                    principals=[iam.AnyPrincipal()],
                    actions=OBJECT_CREATE_ACTIONS,
                    resources=[self.owner_bucket.arn_for_objects(f"{prefix}*")],
                    conditions=self._protected_write_guard_conditions(
                        zone,
                        {
                            "StringNotEquals": {
                                "s3:x-amz-server-side-encryption": "aws:kms",
                            }
                        },
                    ),
                )
            )
            self.owner_bucket.add_to_resource_policy(
                iam.PolicyStatement(
                    sid=f"DenyWrongKmsKeyFor{zone.title()}Prefix",
                    effect=iam.Effect.DENY,
                    principals=[iam.AnyPrincipal()],
                    actions=OBJECT_CREATE_ACTIONS,
                    resources=[self.owner_bucket.arn_for_objects(f"{prefix}*")],
                    conditions=self._protected_write_guard_conditions(
                        zone,
                        {
                            "StringNotEquals": {
                                "s3:x-amz-server-side-encryption-aws-kms-key-id": key.key_arn,
                            }
                        },
                    ),
                )
            )

    def _add_object_lock_guards(self) -> None:
        for zone in PROTECTED_PREFIXES:
            prefix = CORE_ZONES[zone]
            object_arn = self.owner_bucket.arn_for_objects(f"{prefix}*")
            self.owner_bucket.add_to_resource_policy(
                iam.PolicyStatement(
                    sid=f"DenyMissingObjectLockModeFor{zone.title()}Prefix",
                    effect=iam.Effect.DENY,
                    principals=[iam.AnyPrincipal()],
                    actions=OBJECT_CREATE_ACTIONS,
                    resources=[object_arn],
                    conditions=self._protected_write_guard_conditions(
                        zone,
                        {
                            "StringNotEquals": {
                                "s3:object-lock-mode": "GOVERNANCE",
                            }
                        },
                    ),
                )
            )
            self.owner_bucket.add_to_resource_policy(
                iam.PolicyStatement(
                    sid=f"DenyMissingObjectLockRetentionFor{zone.title()}Prefix",
                    effect=iam.Effect.DENY,
                    principals=[iam.AnyPrincipal()],
                    actions=OBJECT_CREATE_ACTIONS,
                    resources=[object_arn],
                    conditions=self._protected_write_guard_conditions(
                        zone,
                        {
                            "Null": {
                                "s3:object-lock-remaining-retention-days": "true",
                            }
                        },
                    ),
                )
            )
            self.owner_bucket.add_to_resource_policy(
                iam.PolicyStatement(
                    sid=f"DenyObjectLockRetentionBelowPilotDaysFor{zone.title()}Prefix",
                    effect=iam.Effect.DENY,
                    principals=[iam.AnyPrincipal()],
                    actions=OBJECT_CREATE_ACTIONS,
                    resources=[object_arn],
                    conditions=self._protected_write_guard_conditions(
                        zone,
                        {
                            "NumericLessThan": {
                                "s3:object-lock-remaining-retention-days": self.retention_days,
                            }
                        },
                    ),
                )
            )

    def _protected_write_guard_conditions(
        self,
        zone: str,
        conditions: dict,
    ) -> dict:
        if zone not in PROTECTED_PREFIXES:
            return conditions
        return {
            **conditions,
            "ArnNotEquals": {
                "aws:PrincipalArn": self.roles["large_object_ingest"].role_arn,
            },
        }

    def _create_audit_baseline(self) -> None:
        trail = cloudtrail.Trail(
            self,
            "AuditTrail",
            bucket=self.audit_bucket,
            enable_file_validation=True,
            include_global_service_events=True,
            is_multi_region_trail=True,
            management_events=cloudtrail.ReadWriteType.ALL,
            s3_key_prefix="cloudtrail",
            send_to_cloud_watch_logs=False,
            trail_name=f"{self.name_prefix}-audit-trail",
        )
        trail.add_s3_event_selector(
            [
                cloudtrail.S3EventSelector(
                    bucket=self.owner_bucket,
                    object_prefix=CORE_ZONES["originals"],
                ),
                cloudtrail.S3EventSelector(
                    bucket=self.owner_bucket,
                    object_prefix=CORE_ZONES["events"],
                ),
            ],
            read_write_type=cloudtrail.ReadWriteType.WRITE_ONLY,
        )

        analyzer = accessanalyzer.CfnAnalyzer(
            self,
            "AccountAccessAnalyzer",
            type="ACCOUNT",
            analyzer_name=f"{self.name_prefix}-account-analyzer",
        )
        cdk.Tags.of(analyzer).add("pi_os", "2.0")
        cdk.Tags.of(analyzer).add("core_owner_id", self.owner_id)
        cdk.Tags.of(analyzer).add("environment", self.env_name)

    def _add_outputs(self) -> None:
        cdk.CfnOutput(self, "OwnerBucketName", value=self.owner_bucket.bucket_name)
        cdk.CfnOutput(self, "AuditBucketName", value=self.audit_bucket.bucket_name)
        cdk.CfnOutput(self, "IndexTableName", value=self.index_table.table_name)
