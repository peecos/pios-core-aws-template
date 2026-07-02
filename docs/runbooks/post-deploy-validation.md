# Post-Deploy Validation

Status: required after first empty pilot deploy

This runbook validates deployed infrastructure after `cdk deploy`. It does not
authorize object writes or owner-data migration.

## Inputs

Required:

- AWS account id;
- AWS region;
- AWS profile, if used;
- CloudFormation stack name;
- stack outputs:
  - `OwnerBucketName`
  - `AuditBucketName`
  - `IndexTableName`

## Validate Stack State

```bash
aws cloudformation describe-stacks \
  --stack-name <StackName> \
  --query 'Stacks[0].StackStatus'
```

Expected:

```text
CREATE_COMPLETE
```

## Validate Buckets

Owner bucket:

```bash
aws s3api get-bucket-versioning --bucket <OwnerBucketName>
aws s3api get-public-access-block --bucket <OwnerBucketName>
aws s3api get-object-lock-configuration --bucket <OwnerBucketName>
aws s3api get-bucket-policy --bucket <OwnerBucketName>
```

Expected:

- Versioning enabled.
- Public access blocked.
- Object Lock configuration exists.
- Bucket policy contains:
  - SSL-only deny;
  - approved-prefix-only write deny;
  - per-prefix SSE-KMS denies;
  - Object Lock denies for `originals/` and `events/`.

Audit bucket:

```bash
aws s3api get-bucket-versioning --bucket <AuditBucketName>
aws s3api get-public-access-block --bucket <AuditBucketName>
aws s3api get-bucket-policy --bucket <AuditBucketName>
```

Expected:

- Versioning enabled.
- Public access blocked.
- CloudTrail delivery permissions present.

## Validate KMS

```bash
aws kms list-aliases
aws kms describe-key --key-id alias/pios-core-<env>-<owner-slug>-originals
aws kms describe-key --key-id alias/pios-core-<env>-<owner-slug>-events
aws kms describe-key --key-id alias/pios-core-<env>-<owner-slug>-knowledge
aws kms describe-key --key-id alias/pios-core-<env>-<owner-slug>-derived
aws kms describe-key --key-id alias/pios-core-<env>-<owner-slug>-system
```

Expected:

- all five aliases exist;
- keys are enabled;
- key rotation is enabled.

KMS policy posture:

- If KMS Option A was ratified, confirm default account-root administration is
  still understood as empty-pilot-only.
- Do not interpret this as approval for owner-data migration.

## Validate DynamoDB

```bash
aws dynamodb describe-table --table-name pios-core-<env>-<owner-slug>-index
```

Expected:

- table exists;
- `PAY_PER_REQUEST` billing mode;
- point-in-time recovery enabled;
- SSE enabled with KMS.

## Validate IAM

```bash
aws iam get-role --role-name <ResourceNamePrefix>ApiRole
aws iam get-role --role-name <ResourceNamePrefix>InboxWorkerRole
aws iam get-role --role-name <ResourceNamePrefix>HistoryPublisherRole
aws iam get-role --role-name <ResourceNamePrefix>ReadOnlyAuditRole
aws iam get-role --role-name <ResourceNamePrefix>ExportRole
aws iam get-role --role-name <ResourceNamePrefix>OperatorAdmin
```

Expected:

- human-assumable roles do not trust account root;
- operator trust requires the named human operator role and MFA;
- Governance bypass appears only on `<ResourceNamePrefix>OperatorAdmin`.

## Validate Audit Baseline

```bash
aws cloudtrail describe-trails
aws cloudtrail get-event-selectors --trail-name pios-core-<env>-<owner-slug>-audit-trail
aws accessanalyzer list-analyzers
```

Expected:

- trail exists;
- management events enabled;
- write-only S3 data selectors include `originals/` and `events/`;
- Access Analyzer exists and is active.

## Record Results

Write an operator note with:

- account id;
- region;
- profile;
- stack status;
- stack outputs;
- validation command summaries;
- any deviations;
- explicit statement that no object writes or migration were performed.

## Next Gate

After post-deploy validation passes, the next possible step is a synthetic
object-write test using `docs/runbooks/synthetic-object-test.md`. That requires
dry-run review, separate owner approval, and must not include real owner data.
