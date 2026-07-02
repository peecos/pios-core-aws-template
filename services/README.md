# Services

Initial service areas:

- `core_api`
- `inbox_worker`
- `event_writer`
- `update_publisher`

Services should write through Core-controlled APIs, manifests, or queues. They
should not bypass owner, KMS, Object Lock, event-log, or idempotency rules.
