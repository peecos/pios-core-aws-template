# Tests

Initial test targets:

- CDK synth succeeds without deploying.
- Owner bucket has Object Lock capability enabled.
- Owner bucket has Versioning enabled.
- Bucket policy denies protected-prefix writes with missing or wrong SSE-KMS key.
- Bucket policy denies protected-prefix writes with missing Object Lock headers.
- Bucket policy uses the supported s3:PutObject action for protected-prefix KMS and Object Lock guards; S3 multipart initiation is authorized through PutObject semantics.
- `s3:BypassGovernanceRetention` is limited to the emergency operator role.
- DynamoDB pointer/index table can support projections, workflow state, and optional secondary dedup records.
- Event writer uses deterministic keys and `If-None-Match: *`; a duplicate write fails instead of overwriting.
- Event schemas require `schema_version`, `actor`, `idempotency_key`, `source_original_time`, `occurred_time`, and `recorded_time`.
- Self-hosted init preview makes no AWS/network calls, creates no files, and does not authorize bundle hydration, connectors, broad migration, or source decommissioning.
- Self-hosted init creates an empty five-zone Core root, stores only bootstrap records in `system/`, keeps generated local key material outside Core, and fails closed if replayed against an initialized root.
- Self-hosted image-root builder copies only an explicit runtime allowlist and excludes bundles, restore proofs, local manifests, generated keys, owner data, and deployment evidence.
- Self-hosted image-root `--force` refuses arbitrary non-image directories and only replaces a prior root with a valid `IMAGE_MANIFEST.json`.
- Self-hosted image-root hygiene fails on owner/deployment identifiers, real AWS account ids or ARNs, pilot bucket names, generated key files, JSON secret material, and missing runtime files.
- Self-hosted image-root packager reruns hygiene before creating a `.tar.zst` payload and fails if a dirty image root contains deployment identifiers.
- Self-hosted image-root packager removes partial archives if `tar` or `zstd` fails.
- Self-hosted VM-builder prerequisite checks separate local packaging readiness from booted VM-image readiness.
- Self-hosted local proof resolves AWS-style `s3://` references by key suffix, fails closed on cross-bucket references, hydrates an empty five-zone Core root, and rebuilds a derived local event index.
- No broad public S3 access is possible.
