# Infrastructure

CDK infrastructure will live here.

Do not deploy from this repository until the synthesized template and guardrail
tests have been reviewed.

## Template Configuration

`pios_core_stack.py` is parameterized by owner/environment values. `app.py` loads
those values from CDK context or a provisioning manifest through
`infra/core_config.py`.

Tracked `cdk.json` values are synthetic example defaults for template hygiene.
The current Example pilot uses an ignored local manifest:
`provisioning-manifest.example.local.json`.

A new owner should use
`-c provisioning_manifest=/path/to/provisioning-manifest.yaml` and follow
`docs/runbooks/new-owner-provisioning-template.md`.
