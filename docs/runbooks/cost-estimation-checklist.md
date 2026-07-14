# Cost Estimation Checklist

Status: required before deploy or before any new cost-bearing operational phase

This checklist identifies the resources that should be cost-reviewed before
deploy. Do not hard-code prices in this repo; AWS pricing changes and should be
checked at review time.

## Baseline Resources

Estimate monthly cost for:

- S3 owner bucket storage;
- S3 audit bucket storage;
- S3 requests;
- S3 Object Lock/versioning storage growth;
- five customer-managed KMS keys;
- KMS API requests;
- DynamoDB on-demand reads/writes;
- DynamoDB storage;
- DynamoDB point-in-time recovery;
- CloudTrail management events;
- CloudTrail S3 data events for `originals/` and `events/`;
- CloudTrail log storage in audit bucket;
- IAM Access Analyzer;
- CloudWatch Logs if enabled later;
- Lambda/API Gateway if added later.

## Operational Core Additions

Before ratifying the AWS Operational Core path, estimate the added monthly cost
for:

- API Gateway requests for inbox and update routes;
- Lambda invocations and duration for guarded writes;
- History worker invocations and duration;
- CloudWatch Logs for API and worker paths;
- DynamoDB pointer/index reads, writes, and storage if the deferral is lifted;
- S3 writes and reads for generated History/Dash/reading-list projections;
- CloudFront requests, bandwidth, and invalidations for the private owner
  surface;
- Cognito user pool usage and MFA behavior if persistent owner login is used;
- edge authorization invocations or functions if persistent owner login is
  used;
- CloudFront access-log storage in the audit boundary;
- private-access mechanism costs, if any;
- extra KMS requests caused by operational reads and writes.

The operational estimate should state the expected daily intake/update volume,
expected owner-surface read volume, log retention period, and cost ceiling.

## First Empty Pilot Assumptions

The empty pilot should assume:

- near-zero owner data storage;
- no real owner-data migration;
- no production traffic;
- only synthetic validation objects if separately approved;
- CloudTrail and Access Analyzer active from first deploy.

## Review Inputs

Before deploy, record:

- AWS region;
- expected number and size of synthetic objects;
- expected CloudTrail S3 data event volume;
- expected DynamoDB read/write volume for synthetic tests;
- expected retention period for synthetic `originals/` and `events/` objects;
- whether any CloudWatch Logs delivery is enabled.

## Output

Create a Storage-wiki note with:

- date;
- AWS pricing pages checked;
- assumptions;
- estimated monthly empty-pilot floor;
- estimated synthetic-test cost;
- known cost risks;
- decision to proceed or revise.

## Cost Risks To Watch

- CloudTrail S3 data events can become material when object-write volume grows.
- S3 versioning and Object Lock retain old versions and retained objects.
- KMS customer-managed keys have a fixed monthly component per key.
- KMS request costs grow with object write/read volume.
- DynamoDB on-demand is convenient for the pilot but should be reviewed once
  access patterns are known.

## Not A Migration Estimate

The empty-pilot portion of this checklist covers infrastructure and synthetic
tests only. Migration of local/iCloud/agent-machine data needs a separate
estimate based on actual object counts, object sizes, processing volume, and
retention settings. Operational Core buildout also needs its own estimate based
on route traffic, worker frequency, pointer/index volume, web-surface access,
and log retention.
