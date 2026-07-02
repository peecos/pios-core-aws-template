# AWS Template Gate Sequence

Status: public template sequence; no provisioning or owner-data upload authorized

This is the generic gate sequence for creating a one-owner PIOS Core Managed
AWS setup from the public template repository. It is intentionally explicit:
each step can be reviewed by the owner or operator before the next step is
allowed.

This path is a self-setup template path. It is not a hosted peecos account
service.

## 1. Choose Owner And Account Boundary

Required:

- one primary owner;
- dedicated AWS account or explicitly accepted project account;
- AWS region;
- operator/admin principal;
- read-only auditor principal;
- cost guardrail;
- MFA posture.

Do not reuse another owner's manifest, account, bucket suffix, IAM principal,
or proof records.

## 2. Prepare Private Provisioning Manifest

Start from:

```text
provisioning-manifest.example.yaml
```

Create a private untracked manifest, for example:

```text
provisioning-manifest.<owner>.local.json
```

Keep all authorization flags false until each gate is explicitly approved.

## 3. Local Validation

Run:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest
python app.py -c provisioning_manifest=/path/to/provisioning-manifest.<owner>.local.json
```

Allowed result:

- tests pass;
- synth succeeds;
- no AWS resources are created;
- generated CloudFormation is reviewed.

This does not authorize bootstrap or deploy.

## 4. AWS Account Preflight

Run only after the owner confirms expected account and region:

```bash
python scripts/preflight_account_check.py \
  --expected-account-id <12-digit-account-id> \
  --expected-region <aws-region> \
  --profile <optional-profile>
```

This verifies active credentials. It does not create resources.

## 5. Bootstrap Gate

Run `cdk bootstrap` only after explicit owner/operator approval.

Bootstrap does not authorize deploy.

## 6. Deploy Gate

Run `cdk diff` first:

```bash
npx aws-cdk diff <StackName> \
  -c provisioning_manifest=/path/to/provisioning-manifest.<owner>.local.json
```

Review:

- owner bucket and audit bucket names;
- five KMS keys;
- IAM role trust and MFA conditions;
- Object Lock capability;
- bucket policies;
- CloudTrail and Access Analyzer;
- DynamoDB index table;
- AWS Backup foundation.

Deploy only after explicit approval:

```bash
npx aws-cdk deploy <StackName> \
  -c provisioning_manifest=/path/to/provisioning-manifest.<owner>.local.json
```

Deploy does not authorize object writes or owner-data migration.

## 7. Post-Deploy Validation

Follow:

```text
docs/runbooks/post-deploy-validation.md
```

Required:

- stack is complete;
- owner and audit buckets validate;
- KMS aliases and policies validate;
- DynamoDB table validates;
- IAM roles validate;
- CloudTrail and Access Analyzer validate.

## 8. Synthetic Protected-Write Proof

Follow:

```text
docs/runbooks/synthetic-object-test.md
```

The dry run makes zero AWS object writes. A real synthetic upload requires
separate explicit approval and must use synthetic data only.

This does not authorize owner-data upload.

## 9. First Owner Intake Or Transition Track

Choose one:

- Track 1: `docs/runbooks/track-1-new-owner-gradual-start.md`
- Track 2: `docs/runbooks/track-2-existing-system-transition-template.md`

The first owner-data batch must be bounded, reviewed, and separately approved.
Unknown sensitivity means exclude. An unresolved blocking question means fail.

## Stop Conditions

Stop if:

- account, region, owner id, or principals are unclear;
- cost posture is unreviewed;
- MFA posture is unconfirmed;
- a command would deploy infrastructure without approval;
- a command would upload owner data without approval;
- a command would start connector sync;
- a command would migrate broad folders;
- sensitivity is unknown;
- guarded data may be involved;
- checksums, signatures, or generated templates do not match expectations.
