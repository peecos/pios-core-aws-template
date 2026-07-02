# AWS Account Preflight

Status: required before `cdk bootstrap`

This runbook verifies that the active AWS CLI credentials point to the intended
dedicated owner/project account and region. It does not provision resources.

Before running the command, create a local owner/operator approval note for the
expected account id and region.

## What This Allows

Allowed after owner approval:

```bash
python scripts/preflight_account_check.py \
  --expected-account-id <12-digit-account-id> \
  --expected-region <aws-region> \
  --profile <optional-aws-profile>
```

The script runs:

```bash
aws sts get-caller-identity --output json
aws configure get region
```

It fails if the active account id or region does not match the expected values.

## What This Does Not Allow

This preflight does not authorize:

- `cdk bootstrap`;
- `cdk deploy`;
- creating AWS resources;
- uploading test objects;
- migrating owner data.

Those remain separate owner-approved steps.

## Required Inputs

- expected AWS account id;
- expected AWS region;
- optional AWS profile name.

Do not run the check with unknown expected values. The point is to verify a
known dedicated project account, not discover whichever credentials happen to
be active.

## Expected Result

Successful output is JSON similar to:

```json
{
  "account_id": "123456789012",
  "arn": "arn:aws:iam::123456789012:user/example",
  "profile": "pios-pilot",
  "region": "eu-north-1",
  "user_id": "AIDAEXAMPLE"
}
```

After this succeeds, record the account id, region, profile, and timestamp in a
local operator note before considering CDK bootstrap.

## Next Gate

After account preflight:

1. confirm the empty-template KMS posture is understood, or implement the
   stricter key-use posture before real owner data;
2. review `cdk.out/<StackName>.template.json`;
3. request explicit owner approval for `cdk bootstrap`;
4. only then run bootstrap.
