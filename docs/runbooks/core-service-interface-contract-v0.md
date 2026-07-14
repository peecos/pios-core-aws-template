# Core Service Interface Contract v0

Status: proof contract implemented for AWS Operational Core Phase 1; OpenAPI
proof profile and capability discovery implemented; continuous write-through
requires the separate parallel-run gate.

The machine-readable proof profile is `docs/api/openapi-v1.yaml`.

This contract defines the provider-neutral shape of the first operational Core
routes. AWS implements them with API Gateway and Lambda. A self-hosted Core
should be able to implement the same routes with a local HTTP service and a
different auth adapter.

The contract is intentionally narrow. It exists to prove active information
flow against Core without broad migration, connector sync, guarded data, public
Dash publication, or production cutover.

## Routes

### Capability Discovery

```text
GET /.well-known/core
```

This IAM-authorized route returns the Core version, API/export format versions,
available proof capabilities, endpoint map, authorization method, and
`proof_only` status. It performs no data write.

### Inbox Drop

```text
POST /v1/inbox/drop
```

Purpose:

- accept one normal-sensitivity inbox/work-update proof item;
- write a protected original;
- write a protected canonical event;
- write private derived History/Dash projections;
- write a system processing manifest;
- write rebuildable pointer/index rows;
- reject replay through no-overwrite writes and conditional pointer rows.

### Work Completed

```text
POST /v1/updates/work-completed
```

Purpose:

- accept one normal-sensitivity update-first `work_completed` proof item;
- write a protected original;
- write a protected canonical `work_completed` event;
- write private derived History/Dash projections;
- write a system processing manifest;
- write rebuildable pointer/index rows;
- reject replay through no-overwrite writes and conditional pointer rows.

This route remains proof-only for real Ally updates until the separate
write-through parallel-run gate is approved:

```text
docs/runbooks/aws-write-through-parallel-run-plan.md
docs/decisions/aws-write-through-parallel-run-scope-decision-2026-07-05.md
```

## Request Body

```json
{
  "client_event_id": "20260710-120000-example-work-update",
  "idempotency_key": "operational-core-proof-001",
  "title": "Operational Core proof item",
  "summary": "Short owner-facing summary.",
  "body": "Normal-sensitivity proof content.",
  "sensitivity": "normal",
  "occurred_time": "2026-07-05T18:00:00Z",
  "source": "codex-primary-mac",
  "actor": "agent",
  "confirm_standing_rule_scope": true
}
```

Required:

- `title`;
- `body`;
- `sensitivity: normal`;
- `confirm_standing_rule_scope: true`.

Recommended:

- `client_event_id` for deterministic replay proof. For real write-through
  adapters, this may be the source-system update id or detail slug rather than
  the internal Core event id;
- `event_id` only when the caller has a valid 26-character Core event ULID;
- `idempotency_key`;
- `occurred_time`.

Rejected:

- non-normal sensitivity;
- guarded/sensitive/uncertain content;
- secret/token/password/credential/private-key markers;
- base64 request bodies;
- payloads outside the standing-rule proof scope.

For `POST /v1/updates/work-completed`, the same envelope is used. The event type
is selected by the route, not by a caller-provided event-type field.

## Idempotency Key Contract

Idempotency keys are opaque portable strings. They must identify one logical
source item across retries and must not contain bucket names, ARNs, database
keys, or other provider resource identifiers.

Use the first applicable form:

1. `source-native:<source>:<source_record_id>` when the source provides a
   durable id.
2. `source-record:<source>:<source_record_id>:<source_original_time_utc>` when
   a source record must be disambiguated by source time.
3. `content:<source>:sha256:<checksum>:occurred:<source_original_time_utc>:original:<core_ref>`
   when the source has no durable record id.

The same logical source item must keep the same key. A new logical item requires
a different key. The current AWS proof routes reject a replay through protected
object and conditional pointer writes; the future v1 operational contract must
also persist and reuse an explicit idempotency record.

## Successful Response

```json
{
  "status": "accepted",
  "proof_scope": "minimal_operational_core_phase1",
  "event_id": "01KWSOPCOREPROOF000000000",
  "event_key": "events/year=2026/month=07/day=05/source=operational-core-inbox/01KWSOPCOREPROOF000000000.json",
  "original_key": "originals/inbox/year=2026/month=07/day=05/source=operational-core-inbox/01KWSOPCOREPROOF000000000.md",
  "detail_key": "derived/update-details/2026/07/05/operational-core-proof/01KWSOPCOREPROOF000000000/index.html",
  "dash_card_key": "derived/dash/cards/2026/07/05/01KWSOPCOREPROOF000000000.json",
  "manifest_key": "system/processing-manifests/2026/07/05/operational-core-proof-01KWSOPCOREPROOF000000000.json",
  "pointer_rows": 2,
  "authorization": {
    "broad_migration": false,
    "connector_sync": false,
    "source_decommission": false,
    "guarded_data": false,
    "production_cutover": false
  }
}
```

Status code: `202`.

## Replay Response

Replaying the same route with the same `client_event_id` and idempotency key must fail without
rewriting the original, event, derived outputs, system manifest, or pointer
rows.

Expected status code: `409`.

## Provider Mapping

| Contract part | AWS proof implementation | Self-hosted equivalent |
|---|---|---|
| HTTP route | API Gateway with IAM authorization | local HTTP service behind WireGuard/local token |
| Protected original/event writes | S3 `If-None-Match:*`, SSE-KMS, Object Lock Governance | atomic create/no-overwrite, local immutability policy, local key provider |
| Derived projections | S3 `derived/` objects | filesystem/object-store `derived/` objects |
| Processing manifest | S3 `system/` object | filesystem/object-store `system/` object |
| Pointer rows | DynamoDB projection rows | SQLite WAL projection rows |
| Private owner surface | private S3/CloudFront proof route | Caddy/nginx private local route |

## Boundary

This route does not authorize:

- broad migration;
- connector sync;
- continuous real Ally write-through without the parallel-run scope decision;
- guarded or sensitive data;
- live production cutover;
- public Dash publication;
- source decommission;
- routine use under operator or break-glass credentials.
