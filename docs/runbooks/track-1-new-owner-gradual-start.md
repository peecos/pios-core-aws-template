# Track 1: New Owner Gradual Start

Status: generic planning track; no deploy or owner-data upload authorized

This track is for a new owner who does not already have a substantial custom
personal information system to migrate. The goal is to create a clean Core and
grow it gradually through controlled, owner-approved intake.

Track 1 is different from transition/migration. It starts with structure,
operator trust, and small intentional use cases before any broad ingestion.

Use Track 1 when the owner is starting mostly clean or only has a few ad hoc
files to add. Use Track 2 when the owner already has a meaningful system of
folders, apps, agents, automations, vaults, workflows, or historical records
that must be mapped before migration.

## Goal

Create a new one-owner PIOS Core Managed AWS setup that can safely accept new
information over time while preserving Core invariants:

- owner-isolated Core boundary;
- five Core data zones;
- retained originals;
- append-oriented event log;
- generated/rebuildable projections;
- explicit owner approval gates;
- export/rebuild path through Core Bundle.

## Success Looks Like

Track 1 is successful when:

1. The owner has a deployed, validated empty Core.
2. Human operator/auditor principals and MFA are configured.
3. Synthetic protected-write tests pass.
4. One or more low-risk owner-approved intake examples are uploaded and
   retrieval-verified.
5. The owner can inspect what was captured, where the original is, which event
   recorded it, and what projections were generated.
6. No broad connector sync, unattended traversal, or guarded-data import has
   occurred without a separate plan.

## Sequence

1. **Owner and account setup**
   - Create or choose a dedicated AWS account.
   - Create named human operator and auditor principals.
   - Configure MFA and break-glass assumptions.
   - Confirm cost and region posture.

2. **Core template configuration**
   - Start from `provisioning-manifest.example.yaml`.
   - Set owner id, owner slug, account, region, stack name, bucket suffix, human
     principals, and retention posture.
   - Keep authorization flags false until each gate is approved.

3. **Preflight and empty deploy**
   - Run account preflight.
   - Run CDK synth/diff.
   - Deploy only after explicit approval.
   - Validate bucket, prefixes, KMS, IAM, CloudTrail, Access Analyzer,
     Object Lock capability, backup foundation, and DynamoDB table.

4. **Synthetic proof**
   - Run synthetic dry-run.
   - Upload synthetic protected objects only after approval.
   - Verify per-zone KMS, Object Lock, checksums, and no-overwrite behavior.

5. **First owner-approved intake**
   - Choose one normal-sensitivity source artifact.
   - Preview planned objects and event id.
   - Review the source with `docs/runbooks/first-real-data-batch-review-checklist.md`.
   - Upload only after approval.
   - Verify retrieval from event to original.

6. **Gradual growth**
   - Add sources one at a time or in small reviewed batches.
   - Add DynamoDB pointer/index rows only when lookup volume justifies a
     rebuildable projection.
   - Add connectors only after owner approves scope, source rules, and
     exclusions.

## Do Not Do In Track 1 By Default

- Do not bulk import email, photos, chats, health, finance, legal, password, or
  guarded data.
- Do not start connector syncs before source rules and exclusions exist.
- Do not treat DynamoDB, vector indexes, or graph projections as canonical
  storage.
- Do not treat successful small examples as broad migration approval.

## Related Runbooks

- `docs/runbooks/new-owner-provisioning-template.md`
- `docs/runbooks/gate-sequence.md`
- `docs/runbooks/synthetic-object-test.md`
- `docs/runbooks/next-small-owner-data-slices.md`
- `docs/runbooks/first-real-data-batch-review-checklist.md`
- `docs/runbooks/core-export-bundle-and-rebuild.md`
