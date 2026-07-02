# New Owner Provisioning Template

Status: reusable template path available; deploy still requires owner/operator review

This runbook explains how to create a new one-owner PIOS Core Managed AWS setup
from the CDK template in this repository.
It is one implementation path under the broader public productization target in
`docs/runbooks/pios-2-public-productization-target.md`.

The current implementation is a reusable technical template, not yet a polished
self-service product. It deliberately keeps the gate sequence explicit.

This runbook belongs to **Track 1: New Owner Gradual Start**. See
`docs/runbooks/track-1-new-owner-gradual-start.md` for the full clean-start
sequence. Owners who already have a substantial custom personal information
system should use **Track 2** instead:
`docs/runbooks/track-2-existing-system-transition-template.md`.

## What Is Generalized

The Core stack now reads deployment values from a provisioning manifest or CDK
context:

- environment name;
- owner id;
- owner slug;
- bucket suffix;
- AWS account id and region;
- stack name;
- resource name prefix;
- human operator/auditor principal ARNs;
- retention days.

The main owner Core stack remains environment-agnostic in CloudFormation so it
can be used as a reusable template. The hydration proof stack is account/region
bound because it is a controlled proof artifact.

## Start From The Example Manifest

Copy:

```text
provisioning-manifest.example.yaml
```

The file is JSON-formatted YAML. This avoids adding a runtime YAML dependency:
JSON is valid YAML, and the CDK loader parses it with the Python standard
library.

Rules:

- `owner_id` should be stable and machine-readable, e.g. `owner_jane_doe`.
- `owner_slug` appears in physical names and should be lowercase and short.
- `bucket_suffix` must be a real pinned 8-character lowercase alphanumeric
  value, not `generate8`.
- human principal ARNs must be named IAM users or roles, not account root and
  not wildcards.
- operator/admin and read-only auditor principal ARNs should be distinct. The
  stack rejects collapsed human principals unless
  `allow_same_human_principals` is explicitly set for a recorded exception.
- authorization flags default to false; filling a manifest does not authorize
  bootstrap, deploy, hydration, or migration.

## Local Validation

Run:

```bash
python -m pytest
python app.py -c provisioning_manifest=provisioning-manifest.example.yaml
```

For a real owner manifest:

```bash
python app.py -c provisioning_manifest=/path/to/provisioning-manifest.yaml
```

Expected:

- synth succeeds;
- owner bucket name follows `pios-core-<env>-<owner-slug>-<suffix>`;
- IAM role names follow the manifest's `resource_name_prefix`;
- five per-zone KMS keys exist in the synthesized template;
- Object Lock and versioning are present.

## Preflight And Deploy

Before deploying, follow:

- `docs/runbooks/aws-account-preflight.md`
- `docs/runbooks/aws-template-gate-sequence.md`
- `docs/runbooks/empty-pilot-bootstrap-and-deploy.md`

Typical commands:

```bash
AWS_PROFILE=<profile> AWS_REGION=<region> \
python scripts/preflight_account_check.py \
  --expected-account-id <account-id> \
  --expected-region <region>
```

Then, only after explicit approval:

```bash
AWS_PROFILE=<profile> AWS_REGION=<region> \
npx aws-cdk diff \
  -c provisioning_manifest=/path/to/provisioning-manifest.yaml
```

Then, only after explicit approval:

```bash
AWS_PROFILE=<profile> AWS_REGION=<region> \
npx aws-cdk deploy <stack-name> \
  -c provisioning_manifest=/path/to/provisioning-manifest.yaml
```

## Not Included Yet

This is not yet a one-command installer. Still manual/governed:

- AWS account creation;
- IAM human principal creation and MFA setup;
- cost approval;
- `cdk bootstrap`;
- first deploy approval;
- post-deploy validation;
- backup/DR decision;
- migration inventory and owner-data approval.

## Private Owner Manifest

Tracked `cdk.json` uses synthetic example values so new owners do not inherit
another owner's account, IAM principal, or bucket values by accident.

A real setup should use an untracked private provisioning manifest:

```text
provisioning-manifest.<owner>.local.json
```

With that manifest, the repo should synthesize owner-specific names such as:

- `PiosCorePilotJane`
- `PiosCorePilotJaneApiRole`
- `PiosCorePilotJaneOperatorAdmin`
- `pios-core-pilot-jane-abc12345`

The operator/admin and read-only auditor principals should be distinct unless a
deliberate exception is recorded. Do not copy another owner's manifest into a
new owner setup.
