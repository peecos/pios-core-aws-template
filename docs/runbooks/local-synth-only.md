# Local Synth Only

This runbook is for local validation before any AWS provisioning.

## Install Dependencies

Use a local virtual environment:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Validate Locally

```bash
python -m pytest
python app.py
```

`python app.py` synthesizes the CDK app into `cdk.out/` using tracked synthetic
example defaults. It must not deploy resources. Event-object `If-None-Match`
behavior is enforced in the event writer request path, not as an S3 bucket
policy condition.

For a real owner setup, synthesize with a private local manifest:

```bash
python app.py -c provisioning_manifest=/path/to/provisioning-manifest.local.json
```

## Not Yet Allowed

Do not run:

```bash
cdk bootstrap
cdk deploy
```

Provisioning begins only after the synthesized template and policy assertion
tests are reviewed.
