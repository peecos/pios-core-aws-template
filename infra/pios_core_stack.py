from dataclasses import dataclass
import json
import re

import aws_cdk as cdk
from aws_cdk import (
    RemovalPolicy,
    Stack,
    aws_accessanalyzer as accessanalyzer,
    aws_backup as backup,
    aws_certificatemanager as acm,
    aws_cloudtrail as cloudtrail,
    aws_cloudfront as cloudfront,
    aws_cloudfront_origins as origins,
    aws_cognito as cognito,
    aws_dynamodb as dynamodb,
    aws_iam as iam,
    aws_apigateway as apigateway,
    aws_kms as kms,
    aws_lambda as lambda_,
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
DOMAIN_NAME_PATTERN = re.compile(
    r"^(?=.{1,253}$)([A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$"
)
COGNITO_DOMAIN_PREFIX_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,61}[a-z0-9])$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ACM_CERTIFICATE_ARN_PATTERN = re.compile(
    r"^arn:(aws|aws-us-gov|aws-cn):acm:[a-z0-9-]+:[0-9]{12}:certificate/[A-Za-z0-9-]+$"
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
class OwnerSurfaceConfig:
    enabled: bool = False
    domain_name: str | None = None
    callback_domain_name: str | None = None
    certificate_arn: str | None = None
    cognito_domain_prefix: str | None = None
    default_root_object: str = "dash/pages/aws-operational-core/index.html"
    cache_ttl_seconds: int = 60
    initial_user_email: str | None = None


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
        owner_surface_config: OwnerSurfaceConfig | None = None,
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
        self.owner_surface_config = owner_surface_config or OwnerSurfaceConfig()
        self._validate_owner_surface_config(self.owner_surface_config)

        self.keys = self._create_kms_keys()
        self.owner_bucket = self._create_owner_bucket()
        self.audit_bucket = self._create_audit_bucket()
        self.index_table = self._create_index_table()
        self.roles = self._create_roles()
        self.backup_role = self._create_backup_role()
        self.backup_vault = self._create_backup_vault()
        self.backup_plan = self._create_backup_plan()
        self.operational_api_function = self._create_operational_api_function()
        self.operational_api = self._create_operational_api()
        self.owner_surface = self._create_owner_surface()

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

    def _validate_owner_surface_config(self, config: OwnerSurfaceConfig) -> None:
        if not config.enabled:
            return
        callback_domain = config.callback_domain_name or config.domain_name
        if not callback_domain or not DOMAIN_NAME_PATTERN.fullmatch(callback_domain):
            raise ValueError(
                "owner_surface callback_domain_name or domain_name must be a valid "
                "DNS name when owner_surface is enabled"
            )
        if config.domain_name:
            if not DOMAIN_NAME_PATTERN.fullmatch(config.domain_name):
                raise ValueError("owner_surface domain_name must be a valid DNS name")
            if not config.certificate_arn or not ACM_CERTIFICATE_ARN_PATTERN.fullmatch(
                config.certificate_arn
            ):
                raise ValueError(
                    "owner_surface certificate_arn is required when domain_name is set"
                )
        if (
            config.cognito_domain_prefix
            and not COGNITO_DOMAIN_PREFIX_PATTERN.fullmatch(config.cognito_domain_prefix)
        ):
            raise ValueError(
                "owner_surface cognito_domain_prefix must be lowercase DNS-safe text"
            )
        if config.initial_user_email and not EMAIL_PATTERN.fullmatch(
            config.initial_user_email
        ):
            raise ValueError("owner_surface initial_user_email must be an email address")
        if (
            config.default_root_object.startswith("/")
            or ".." in config.default_root_object.split("/")
        ):
            raise ValueError(
                "owner_surface default_root_object must be a relative derived/ path"
            )
        if config.cache_ttl_seconds < 0 or config.cache_ttl_seconds > 3600:
            raise ValueError(
                "owner_surface cache_ttl_seconds must be between 0 and 3600"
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

    def _create_operational_api_function(self) -> lambda_.Function:
        self.roles["api"].add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name(
                "service-role/AWSLambdaBasicExecutionRole"
            )
        )
        function = lambda_.Function(
            self,
            "OperationalApiFunction",
            function_name=f"{self.name_prefix}-operational-api",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="lambda_handler.handler",
            code=lambda_.Code.from_asset("services/operational_core"),
            role=self.roles["api"],
            timeout=cdk.Duration.seconds(30),
            environment={
                "CORE_VERSION": "0.1.0",
                "OWNER_BUCKET_NAME": self.owner_bucket.bucket_name,
                "INDEX_TABLE_NAME": self.index_table.table_name,
                "OWNER_ID": self.owner_id,
                "RETENTION_DAYS": str(self.retention_days),
                "ORIGINALS_KMS_KEY_ID": self.keys.originals.key_arn,
                "EVENTS_KMS_KEY_ID": self.keys.events.key_arn,
                "DERIVED_KMS_KEY_ID": self.keys.derived.key_arn,
                "SYSTEM_KMS_KEY_ID": self.keys.system.key_arn,
            },
        )
        cdk.Tags.of(function).add("pi_os", "2.0")
        cdk.Tags.of(function).add("core_owner_id", self.owner_id)
        cdk.Tags.of(function).add("environment", self.env_name)
        return function

    def _create_operational_api(self) -> apigateway.RestApi:
        api = apigateway.RestApi(
            self,
            "OperationalCoreApi",
            rest_api_name=f"{self.name_prefix}-operational-api",
            description="PIOS Core minimal operational proof API",
            deploy_options=apigateway.StageOptions(
                stage_name="proof",
                metrics_enabled=False,
                tracing_enabled=False,
            ),
            endpoint_types=[apigateway.EndpointType.REGIONAL],
            cloud_watch_role=False,
        )
        v1 = api.root.add_resource("v1")
        well_known = api.root.add_resource(".well-known")
        capabilities = well_known.add_resource("core")
        capabilities.add_method(
            "GET",
            apigateway.LambdaIntegration(self.operational_api_function),
            authorization_type=apigateway.AuthorizationType.IAM,
        )
        inbox = v1.add_resource("inbox")
        inbox_drop = inbox.add_resource("drop")
        inbox_drop.add_method(
            "POST",
            apigateway.LambdaIntegration(self.operational_api_function),
            authorization_type=apigateway.AuthorizationType.IAM,
        )
        updates = v1.add_resource("updates")
        work_completed = updates.add_resource("work-completed")
        work_completed.add_method(
            "POST",
            apigateway.LambdaIntegration(self.operational_api_function),
            authorization_type=apigateway.AuthorizationType.IAM,
        )
        cdk.Tags.of(api).add("pi_os", "2.0")
        cdk.Tags.of(api).add("core_owner_id", self.owner_id)
        cdk.Tags.of(api).add("environment", self.env_name)
        return api

    def _create_owner_surface(self) -> dict[str, object] | None:
        config = self.owner_surface_config
        if not config.enabled:
            return None

        callback_domain = config.callback_domain_name or config.domain_name
        assert callback_domain is not None
        callback_url = f"https://{callback_domain}/oauth2/callback"
        logout_url = f"https://{callback_domain}/"

        user_pool = cognito.UserPool(
            self,
            "OwnerSurfaceUserPool",
            user_pool_name=f"{self.name_prefix}-owner-surface",
            self_sign_up_enabled=False,
            sign_in_aliases=cognito.SignInAliases(email=True),
            account_recovery=cognito.AccountRecovery.NONE,
            mfa=cognito.Mfa.REQUIRED,
            mfa_second_factor=cognito.MfaSecondFactor(otp=True, sms=False),
            enable_sms_role=False,
            deletion_protection=True,
            removal_policy=RemovalPolicy.RETAIN,
        )
        cdk.Tags.of(user_pool).add("pi_os", "2.0")
        cdk.Tags.of(user_pool).add("core_owner_id", self.owner_id)
        cdk.Tags.of(user_pool).add("environment", self.env_name)

        client = user_pool.add_client(
            "OwnerSurfaceUserPoolClient",
            user_pool_client_name=f"{self.name_prefix}-owner-surface",
            generate_secret=False,
            prevent_user_existence_errors=True,
            enable_token_revocation=True,
            access_token_validity=cdk.Duration.hours(1),
            id_token_validity=cdk.Duration.hours(1),
            refresh_token_validity=cdk.Duration.days(1),
            supported_identity_providers=[
                cognito.UserPoolClientIdentityProvider.COGNITO
            ],
            o_auth=cognito.OAuthSettings(
                flows=cognito.OAuthFlows(authorization_code_grant=True),
                scopes=[
                    cognito.OAuthScope.OPENID,
                    cognito.OAuthScope.EMAIL,
                    cognito.OAuthScope.PROFILE,
                ],
                callback_urls=[callback_url],
                logout_urls=[logout_url],
            ),
        )

        domain_prefix = (
            config.cognito_domain_prefix
            or f"{self.name_prefix}-{self.bucket_suffix}-dash".lower()
        )
        user_pool_domain = user_pool.add_domain(
            "OwnerSurfaceUserPoolDomain",
            cognito_domain=cognito.CognitoDomainOptions(
                domain_prefix=domain_prefix,
            ),
        )

        if config.initial_user_email:
            cognito.CfnUserPoolUser(
                self,
                "OwnerSurfaceInitialUser",
                user_pool_id=user_pool.user_pool_id,
                username=config.initial_user_email,
                desired_delivery_mediums=["EMAIL"],
                user_attributes=[
                    cognito.CfnUserPoolUser.AttributeTypeProperty(
                        name="email",
                        value=config.initial_user_email,
                    ),
                    cognito.CfnUserPoolUser.AttributeTypeProperty(
                        name="email_verified",
                        value="true",
                    ),
                ],
            )

        auth_function = lambda_.Function(
            self,
            "OwnerSurfaceEdgeAuthFunction",
            function_name=f"{self.name_prefix}-owner-surface-edge-auth",
            runtime=lambda_.Runtime.NODEJS_20_X,
            handler="index.handler",
            code=lambda_.Code.from_inline(
                self._owner_surface_edge_code(
                    user_pool_id=user_pool.user_pool_id,
                    client_id=client.user_pool_client_id,
                    cognito_domain=(
                        f"{user_pool_domain.domain_name}.auth."
                        f"{cdk.Stack.of(self).region}.amazoncognito.com"
                    ),
                    region=cdk.Stack.of(self).region,
                )
            ),
            timeout=cdk.Duration.seconds(5),
        )
        cdk.Tags.of(auth_function).add("pi_os", "2.0")
        cdk.Tags.of(auth_function).add("core_owner_id", self.owner_id)
        cdk.Tags.of(auth_function).add("environment", self.env_name)

        certificate = None
        domain_names = None
        if config.domain_name and config.certificate_arn:
            certificate = acm.Certificate.from_certificate_arn(
                self,
                "OwnerSurfaceCertificate",
                config.certificate_arn,
            )
            domain_names = [config.domain_name]

        log_bucket = self._create_owner_surface_log_bucket()
        origin_access_control = cloudfront.S3OriginAccessControl(
            self,
            "OwnerSurfaceOriginAccessControl",
            origin_access_control_name=f"{self.name_prefix}-owner-surface-oac",
            description="PIOS owner Dash/History private S3 origin access",
        )
        distribution = cloudfront.Distribution(
            self,
            "OwnerSurfaceDistribution",
            comment=f"PIOS Core {self.owner_id} private owner Dash/History surface",
            default_root_object=config.default_root_object,
            certificate=certificate,
            domain_names=domain_names,
            enable_logging=True,
            log_bucket=log_bucket,
            log_file_prefix="cloudfront/owner-surface/",
            minimum_protocol_version=cloudfront.SecurityPolicyProtocol.TLS_V1_2_2021,
            price_class=cloudfront.PriceClass.PRICE_CLASS_100,
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(
                    self.owner_bucket,
                    origin_access_control=origin_access_control,
                    origin_path="/derived",
                ),
                allowed_methods=cloudfront.AllowedMethods.ALLOW_GET_HEAD_OPTIONS,
                cache_policy=cloudfront.CachePolicy(
                    self,
                    "OwnerSurfaceCachePolicy",
                    cache_policy_name=f"{self.name_prefix}-owner-surface-cache",
                    default_ttl=cdk.Duration.seconds(config.cache_ttl_seconds),
                    min_ttl=cdk.Duration.seconds(0),
                    max_ttl=cdk.Duration.seconds(300),
                    enable_accept_encoding_brotli=True,
                    enable_accept_encoding_gzip=True,
                ),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                edge_lambdas=[
                    cloudfront.EdgeLambda(
                        event_type=cloudfront.LambdaEdgeEventType.VIEWER_REQUEST,
                        function_version=auth_function.current_version,
                    )
                ],
            ),
        )
        cdk.Tags.of(distribution).add("pi_os", "2.0")
        cdk.Tags.of(distribution).add("core_owner_id", self.owner_id)
        cdk.Tags.of(distribution).add("environment", self.env_name)

        self.keys.derived.add_to_resource_policy(
            iam.PolicyStatement(
                sid="AllowCloudFrontOwnerSurfaceDerivedDecrypt",
                actions=KMS_READ_ACTIONS,
                principals=[iam.ServicePrincipal("cloudfront.amazonaws.com")],
                resources=["*"],
                conditions={
                    "StringEquals": {
                        "AWS:SourceArn": (
                            f"arn:aws:cloudfront::{self.account}:distribution/"
                            f"{distribution.distribution_id}"
                        )
                    }
                },
            )
        )
        self.owner_bucket.add_to_resource_policy(
            iam.PolicyStatement(
                sid="DenyCloudFrontOwnerSurfaceReadOutsideDerived",
                effect=iam.Effect.DENY,
                principals=[iam.ServicePrincipal("cloudfront.amazonaws.com")],
                actions=["s3:GetObject"],
                not_resources=[self.owner_bucket.arn_for_objects("derived/*")],
                conditions={
                    "StringEquals": {
                        "AWS:SourceArn": (
                            f"arn:aws:cloudfront::{self.account}:distribution/"
                            f"{distribution.distribution_id}"
                        )
                    }
                },
            )
        )

        return {
            "user_pool": user_pool,
            "client": client,
            "domain": user_pool_domain,
            "edge_function": auth_function,
            "distribution": distribution,
        }

    def _create_owner_surface_log_bucket(self) -> s3.Bucket:
        bucket = s3.Bucket(
            self,
            "OwnerSurfaceLogBucket",
            bucket_name=f"{self.name_prefix}-owner-surface-logs-{self.bucket_suffix}",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            versioned=True,
            object_ownership=s3.ObjectOwnership.OBJECT_WRITER,
            access_control=s3.BucketAccessControl.LOG_DELIVERY_WRITE,
            lifecycle_rules=[
                s3.LifecycleRule(
                    expiration=cdk.Duration.days(90),
                    noncurrent_version_expiration=cdk.Duration.days(90),
                )
            ],
            removal_policy=RemovalPolicy.RETAIN,
        )
        cdk.Tags.of(bucket).add("pi_os", "2.0")
        cdk.Tags.of(bucket).add("core_owner_id", self.owner_id)
        cdk.Tags.of(bucket).add("data_boundary", "owner_surface_audit")
        cdk.Tags.of(bucket).add("environment", self.env_name)
        return bucket

    def _owner_surface_edge_code(
        self,
        *,
        user_pool_id: str,
        client_id: str,
        cognito_domain: str,
        region: str,
    ) -> str:
        config = json.dumps(
            {
                "userPoolId": user_pool_id,
                "clientId": client_id,
                "cognitoDomain": cognito_domain,
                "region": region,
                "callbackPath": "/oauth2/callback",
                "cookieName": "pios_owner_surface_id",
            }
        )
        return (
            "const https = require('https');\n"
            "const crypto = require('crypto');\n"
            f"const CONFIG = {config};\n"
            r"""
let jwksCache = null;

function b64url(input) {
  return Buffer.from(input).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

function b64urlDecode(input) {
  input = input.replace(/-/g, '+').replace(/_/g, '/');
  while (input.length % 4) input += '=';
  return Buffer.from(input, 'base64');
}

function parseCookies(headers) {
  const result = {};
  const cookieHeaders = headers.cookie || [];
  for (const header of cookieHeaders) {
    for (const part of header.value.split(';')) {
      const idx = part.indexOf('=');
      if (idx > 0) {
        result[part.slice(0, idx).trim()] = decodeURIComponent(part.slice(idx + 1).trim());
      }
    }
  }
  return result;
}

function cookie(name, value, maxAge) {
  return `${name}=${encodeURIComponent(value)}; Max-Age=${maxAge}; Path=/; Secure; HttpOnly; SameSite=Lax`;
}

function redirect(location, cookies = []) {
  const headers = { location: [{ key: 'Location', value: location }] };
  if (cookies.length) {
    headers['set-cookie'] = cookies.map(value => ({ key: 'Set-Cookie', value }));
  }
  return { status: '302', statusDescription: 'Found', headers };
}

function fetchJson(url) {
  return new Promise((resolve, reject) => {
    https.get(url, response => {
      let body = '';
      response.on('data', chunk => { body += chunk; });
      response.on('end', () => {
        if (response.statusCode < 200 || response.statusCode >= 300) {
          reject(new Error(`GET ${url} failed: ${response.statusCode}`));
          return;
        }
        resolve(JSON.parse(body));
      });
    }).on('error', reject);
  });
}

function postForm(url, form) {
  const body = new URLSearchParams(form).toString();
  const parsed = new URL(url);
  return new Promise((resolve, reject) => {
    const request = https.request({
      method: 'POST',
      hostname: parsed.hostname,
      path: parsed.pathname,
      headers: {
        'content-type': 'application/x-www-form-urlencoded',
        'content-length': Buffer.byteLength(body).toString(),
      },
    }, response => {
      let responseBody = '';
      response.on('data', chunk => { responseBody += chunk; });
      response.on('end', () => {
        if (response.statusCode < 200 || response.statusCode >= 300) {
          reject(new Error(`POST ${url} failed: ${response.statusCode} ${responseBody}`));
          return;
        }
        resolve(JSON.parse(responseBody));
      });
    });
    request.on('error', reject);
    request.write(body);
    request.end();
  });
}

async function jwks() {
  if (!jwksCache) {
    const issuer = `https://cognito-idp.${CONFIG.region}.amazonaws.com/${CONFIG.userPoolId}`;
    jwksCache = await fetchJson(`${issuer}/.well-known/jwks.json`);
  }
  return jwksCache;
}

async function verifyIdToken(token) {
  const parts = token.split('.');
  if (parts.length !== 3) return false;
  const header = JSON.parse(b64urlDecode(parts[0]).toString('utf8'));
  const payload = JSON.parse(b64urlDecode(parts[1]).toString('utf8'));
  const keys = await jwks();
  const jwk = keys.keys.find(key => key.kid === header.kid);
  if (!jwk || header.alg !== 'RS256') return false;
  const ok = crypto.verify(
    'RSA-SHA256',
    Buffer.from(`${parts[0]}.${parts[1]}`),
    crypto.createPublicKey({ key: jwk, format: 'jwk' }),
    b64urlDecode(parts[2]),
  );
  if (!ok) return false;
  const now = Math.floor(Date.now() / 1000);
  const issuer = `https://cognito-idp.${CONFIG.region}.amazonaws.com/${CONFIG.userPoolId}`;
  return payload.iss === issuer
    && payload.aud === CONFIG.clientId
    && payload.token_use === 'id'
    && payload.exp > now;
}

function authRedirect(request, cookies) {
  const host = request.headers.host[0].value;
  const callbackUrl = `https://${host}${CONFIG.callbackPath}`;
  const verifier = b64url(crypto.randomBytes(32));
  const challenge = b64url(crypto.createHash('sha256').update(verifier).digest());
  const state = b64url(crypto.randomBytes(18));
  const login = new URL(`https://${CONFIG.cognitoDomain}/oauth2/authorize`);
  login.searchParams.set('response_type', 'code');
  login.searchParams.set('client_id', CONFIG.clientId);
  login.searchParams.set('redirect_uri', callbackUrl);
  login.searchParams.set('scope', 'openid email profile');
  login.searchParams.set('code_challenge_method', 'S256');
  login.searchParams.set('code_challenge', challenge);
  login.searchParams.set('state', state);
  return redirect(login.toString(), [
    cookie('pios_auth_state', state, 600),
    cookie('pios_pkce_verifier', verifier, 600),
  ]);
}

exports.handler = async (event) => {
  const request = event.Records[0].cf.request;
  const cookies = parseCookies(request.headers);
  const host = request.headers.host[0].value;

  if (request.uri === '/logout') {
    return redirect('/', [
      cookie(CONFIG.cookieName, '', 0),
      cookie('pios_auth_state', '', 0),
      cookie('pios_pkce_verifier', '', 0),
    ]);
  }

  if (request.uri === CONFIG.callbackPath) {
    const params = new URLSearchParams(request.querystring || '');
    if (!params.get('code') || params.get('state') !== cookies.pios_auth_state || !cookies.pios_pkce_verifier) {
      return authRedirect(request, cookies);
    }
    const callbackUrl = `https://${host}${CONFIG.callbackPath}`;
    const tokens = await postForm(`https://${CONFIG.cognitoDomain}/oauth2/token`, {
      grant_type: 'authorization_code',
      client_id: CONFIG.clientId,
      code: params.get('code'),
      redirect_uri: callbackUrl,
      code_verifier: cookies.pios_pkce_verifier,
    });
    if (!tokens.id_token || !(await verifyIdToken(tokens.id_token))) {
      return authRedirect(request, cookies);
    }
    return redirect('/', [
      cookie(CONFIG.cookieName, tokens.id_token, 3600),
      cookie('pios_auth_state', '', 0),
      cookie('pios_pkce_verifier', '', 0),
    ]);
  }

  if (cookies[CONFIG.cookieName] && await verifyIdToken(cookies[CONFIG.cookieName])) {
    return request;
  }
  return authRedirect(request, cookies);
};
"""
        )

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
        cdk.CfnOutput(
            self,
            "OperationalApiUrl",
            value=self.operational_api.url_for_path("/v1/inbox/drop"),
        )
        if self.owner_surface is not None:
            distribution = self.owner_surface["distribution"]
            user_pool = self.owner_surface["user_pool"]
            client = self.owner_surface["client"]
            assert isinstance(distribution, cloudfront.Distribution)
            assert isinstance(user_pool, cognito.UserPool)
            assert isinstance(client, cognito.UserPoolClient)
            cdk.CfnOutput(
                self,
                "OwnerSurfaceDistributionDomainName",
                value=distribution.distribution_domain_name,
            )
            cdk.CfnOutput(
                self,
                "OwnerSurfaceUrl",
                value=(
                    f"https://{self.owner_surface_config.domain_name}/"
                    if self.owner_surface_config.domain_name
                    else f"https://{distribution.distribution_domain_name}/"
                ),
            )
            cdk.CfnOutput(
                self,
                "OwnerSurfaceUserPoolId",
                value=user_pool.user_pool_id,
            )
            cdk.CfnOutput(
                self,
                "OwnerSurfaceUserPoolClientId",
                value=client.user_pool_client_id,
            )
