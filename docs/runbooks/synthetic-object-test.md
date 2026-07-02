# Synthetic Object Test

Status: completed once for the pilot on 2026-06-20

This runbook prepares the first object-write test after the empty pilot stack is
deployed and validated. It uses synthetic data only. It does not authorize real
owner-data migration.

## Purpose

The test verifies the two most important protected write paths:

- `originals/` can receive an immutable synthetic source object with the
  originals-zone KMS key.
- `events/` can receive an immutable event-log object with the events-zone KMS
  key and deterministic event-object key.

The dry-run command below does not call AWS. It only builds the planned request
shape so the owner can inspect bucket, key, KMS, Object Lock, checksum, metadata,
and idempotency headers before any object write is attempted.

## Required Inputs

- `OwnerBucketName`
- originals KMS key id or ARN
- events KMS key id or ARN
- approved AWS account and region
- explicit owner approval for the real synthetic upload step

## Dry Run

Run locally before any object write:

```bash
python scripts/build_synthetic_object_test.py \
  --bucket <OwnerBucketName> \
  --originals-kms-key-id <OriginalsKmsKeyArn> \
  --events-kms-key-id <EventsKmsKeyArn> \
  --occurred-time 2026-06-18T12:00:00Z
```

Expected:

- `status` is `dry_run_only`;
- `aws_calls` is `0`;
- one planned write targets `originals/synthetic/...`;
- one planned write targets `events/year=.../source=synthetic-object-test/...`;
- both writes include:
  - `IfNoneMatch: *`;
  - `aws:kms`;
  - the correct zone KMS key;
  - `ObjectLockMode: GOVERNANCE`;
  - at least 90 days retention, with a one-day write buffer in the request;
  - `ChecksumAlgorithm: SHA256`.

## Real Synthetic Upload

The real upload is a separate action and requires explicit owner approval after
the dry-run output is reviewed.

Use the guarded uploader, not ad hoc S3 commands:

```bash
python scripts/upload_synthetic_object_test.py \
  --bucket <OwnerBucketName> \
  --originals-kms-key-id <OriginalsKmsKeyArn> \
  --events-kms-key-id <EventsKmsKeyArn> \
  --retention-days 90 \
  --owner-id owner_jane_doe \
  --occurred-time <ISO-8601-time> \
  --recorded-time <ISO-8601-time> \
  --profile <aws-profile> \
  --region <aws-region> \
  --confirm-synthetic-upload
```

Without `--confirm-synthetic-upload`, the uploader prints the same planned
request shape and makes zero AWS calls.

The upload must use the exact request semantics from the dry-run:

- no real owner data;
- `If-None-Match: *`;
- protected prefix only;
- matching zone KMS key;
- Governance Object Lock retention;
- checksum header;
- event object points to the synthetic original through `original_ref`.

## Validation After Upload

After a real synthetic upload, validate:

```bash
aws s3api head-object --bucket <OwnerBucketName> --key <SyntheticOriginalKey>
aws s3api head-object --bucket <OwnerBucketName> --key <SyntheticEventKey>
```

Expected:

- objects exist;
- SSE is `aws:kms`;
- KMS key ids match the intended zones;
- Object Lock mode is `GOVERNANCE`;
- retain-until date is present;
- metadata contains synthetic markers;
- no owner data was written.

Also replay the same synthetic upload once. The replay should fail with
`PreconditionFailed` on the first existing object because the write uses
`If-None-Match: *`. This confirms deterministic object-key idempotency for the
synthetic path and should not create a new object version.

## Record Results

Write an operator note with:

- dry-run command and summarized output;
- whether real synthetic upload was approved;
- if uploaded, object keys and `head-object` summaries;
- any policy or permission failures;
- explicit statement that no real owner data was migrated.
