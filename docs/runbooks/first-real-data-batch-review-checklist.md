# First Functional-System Transition Batch Review Checklist

Status: review checklist; no upload authorized

Use this checklist after drafting a first functional-system transition batch
manifest and before any upload. It governs the first owner-data upload in Track
1 and the first functional-system transition batch in Track 2. The file name is
historical from the earlier "first real-data batch" wording; the gate is the
same, but this name is more precise once earlier narrow proof slices already
exist. It is especially important for Track 2 existing-system transitions,
where the owner already has folders, vaults, apps, agents, and operational
records.

This checklist does not approve migration. It defines what another agent or
operator should verify before the owner decides whether to approve a specific
batch.

## Required Inputs

The reviewer needs:

- first functional-system transition batch manifest;
- source file list with absolute source paths;
- exclusion list;
- planned object/event mapping;
- source timestamp rules;
- sensitivity classifications;
- upload commands or planned request JSON;
- retrieval proof plan;
- decision on DynamoDB pointer/index inclusion or deferral;
- decision on whether a refreshed Core Bundle export is part of done.

The manifest should follow the canonical first-batch manifest fields in
`docs/runbooks/track-2-existing-system-transition-template.md`.

For Track 2, the historical checklist file name governs the first
functional-system transition batch.

Review output hygiene:

- do not copy secrets, private cloud identifiers, guarded excerpts, or
  operator-only details into shareable review outputs;
- record only the minimum needed classification result and exclusion reason
  when a source is sensitive or guarded.

## Batch Size Cap

The first functional-system transition batch must be small enough for
line-by-line review.

Default cap:

- maximum 10 included source items;
- every included item individually listed;
- no wildcard, glob, recursive folder, or whole-vault selection;
- every excluded item or excluded pattern explicitly recorded.

Any larger batch requires a separate owner decision before review.

## Sensitivity Classification

Every source item must be classified:

- `normal`
- `sensitive`
- `guarded`

For the first functional-system transition batch, the default allowed class is
`normal` only. Unknown or ambiguous sensitivity defaults to exclude.

Escalate or exclude if the source contains:

- secrets, credentials, tokens, keys, profiles, `.env`, SSH/GPG/API material;
- exact AWS account ids, ARNs, KMS key ids, MFA-device details, backup job ids,
  or operator-only infrastructure evidence;
- health, finance, legal, password, tax, government identity, or other guarded
  material;
- third-party private data not needed for the proof;
- publication-risk material;
- untrusted inbound content requiring sandboxing or review.

If any blocking sensitivity question remains unresolved, the review result must
be `fail`, not `pass_with_conditions`.

## Exclusion Review

Confirm the manifest excludes:

- bulk archives;
- whole-vault or whole-folder traversal unless every item is individually
  listed and reviewed;
- email/chat history;
- photos/audio/video;
- finance/health/legal/guarded data;
- connector auto-sync;
- agent raw session logs unless separately planned;
- files requiring deletion/redaction policy decisions.

Every excluded item or pattern should have an exclusion reason.

Mixed-sensitivity folders require per-file review. Do not approve a folder path
just because most files appear normal.

## Source Timestamps

Each included source must preserve:

- `source_original_time`;
- `recorded_time`;
- Core creation time where applicable.

The reviewer should reject a manifest that replaces source time with ingestion
time without an explicit fallback reason.

## Object Mapping

For each included source, verify:

- deterministic original key;
- deterministic event key;
- correct Core zone;
- correct per-zone KMS key;
- correct content type;
- checksum behavior;
- idempotency key uniqueness across the batch;
- no-overwrite behavior with `If-None-Match: *`;
- protected `originals/` and `events/` writes include Governance Object Lock,
  retain-until date, retention buffer, and checksum;
- unprotected `system/` and `derived/` writes do not accidentally receive
  Object Lock;
- event envelope includes `schema_version`, `actor`, `idempotency_key`,
  `source_original_time`, `recorded_time`, and original/detail/manifest refs.

Large objects:

- confirm every item is small enough for the normal single-`PutObject` path; or
- route the item through the governed large-object path and record why.

Source stability:

- confirm source files are unchanged between review and upload by comparing
  checksum and timestamp;
- if a source changes after review, stop and regenerate the manifest.

## Retrieval And Provenance

The batch must prove that an agent can answer:

- what was imported;
- what was excluded;
- where each retained original is;
- which canonical event recorded each source;
- which processing manifest describes the import;
- which owner-facing detail, History item, or derived artifact references it;
- what confidence/provenance gaps remain.

The proof should resolve:

```text
manifest -> event -> original -> derived/detail artifact
```

or document why a different route is used.

## DynamoDB Pointer/Index Decision

The manifest must say one of:

- DynamoDB pointer/index rows remain deferred; retrieval uses canonical
  manifest/event/S3 traversal.
- DynamoDB pointer/index rows are included as a rebuildable projection, with
  key model, idempotency behavior, and rebuild source defined.

Do not let DynamoDB become canonical semantic storage.

## Core Bundle Decision

The manifest must say one of:

- refreshed Core Bundle export is part of done;
- refreshed Core Bundle export is deferred, and the proof covers only live S3
  objects/retrieval.

If export is part of done, the reviewer should require:

- exact S3 VersionIds;
- export manifest;
- checksum file;
- local validation;
- restore or hydration proof if transfer/rebuild claims are made.

## Guarded/Broad-Migration Boundary

The reviewer should confirm:

- the batch is count-bounded and manually reviewed;
- no connector sync starts;
- no directory traversal expands the scope;
- no guarded data slips in;
- no old source is decommissioned;
- broad migration remains blocked after completion;
- long-term retention/integrity posture is not silently ratified by this batch.

## Retention And Mistake Remediation

Before upload, the manifest must explicitly state the retention posture for the
batch. If the first functional-system transition batch uses the current 90-day
Governance Object Lock posture, the owner must accept that it is near-term
accident protection, not long-term canonical-truth integrity.

The manifest must also name the remediation path if a protected object is later
found to be misclassified:

- write a correction/tombstone event;
- remove or replace derived projections;
- use governed operator bypass or crypto-shred only through the documented
  deletion/erasure governance path;
- preserve audit evidence of the correction.

If retention posture or remediation path is unresolved, the review result must
be `fail`.

## Review Output

The reviewer should produce:

```yaml
technical_screen_status: pass | fail
checklist_review_status: pass | pass_with_conditions | fail | fail_pending_owner_decision | fail_pending_synthetic_remediation_proof
batch_manifest: path
reviewed_time: <timestamp>
reviewer: <agent-or-operator>
allowed_sensitivity: normal
items_reviewed: <count>
items_excluded: <count>
dynamodb_projection: deferred | included
core_bundle_refresh: deferred | included
blocking_findings:
  - ...
conditions:
  - ...
```

Use `technical_screen_status` for the peer/operator technical review of the
candidate items. Use `checklist_review_status` for whether the batch is actually
allowed to proceed through the checklist gate. If a required owner decision is
still open, such as bounded-batch retention posture, the technical screen may
pass but `checklist_review_status` must be `fail_pending_owner_decision`.
If the owner requires a synthetic remediation proof before upload, the
technical screen and owner manifest approval may pass but
`checklist_review_status` must be
`fail_pending_synthetic_remediation_proof` until that proof passes.

Fail-closed default:

- unknown sensitivity -> exclude;
- unresolved blocking question -> `fail`;
- source changed after review -> `fail` until re-reviewed;
- approval not tied to exact manifest -> `fail`.

Do not proceed to upload unless the owner approves the exact reviewed manifest
and event/object plan.
