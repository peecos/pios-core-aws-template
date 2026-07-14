# Track 2: Existing Personal System Transition Template

Status: generic transition planning track; no owner-data upload authorized

This track is for an owner who already has a meaningful personal information
system: local folders, iCloud/Drive/Dropbox, Obsidian vaults,
agent/automation runtime state, scripts, apps, history views, task systems, custom taxonomies, or
other personally evolved tooling.

Use Track 2 when the owner already has a functional information system that
would lose meaning if treated as isolated files. If the owner is starting mostly
clean, use Track 1 instead.

Terminology note: prior small owner-data proof slices may already have proven
the protected write and retrieval path. In Track 2, the next gate should be
called the **first functional-system transition batch** when it is testing a
real part of the owner's existing system. This avoids confusing earlier narrow
proof slices with the first batch that starts transitioning an actual workflow.

The goal is not to copy everything at once. The goal is to transition the
functional information system into PIOS Core in a governed way while preserving
working continuity.

## Goal

Move an existing custom personal information setup into PIOS 2.0 so Core
becomes the durable information foundation:

- originals and source traces are retained;
- canonical events record capture, processing, completion, correction, and
  transition activity;
- useful knowledge, History, indexes, and projections are generated from source
  material;
- current workflows keep working during transition;
- old systems are decommissioned only after parity and owner approval.

## Success Looks Like

Track 2 is successful when:

1. The current system is inventoried by functional area, not just by folder.
2. Each information source has an owner-approved disposition:
   - migrate now;
   - migrate later;
   - keep external but reference;
   - exclude;
   - archive only;
   - requires guarded-data plan.
3. The first functional-system transition batch is imported from a bounded
   normal-sensitivity source scope.
4. Retrieval proves provenance from owner-facing view to event to original.
5. Exclusions and sensitive/guarded boundaries are recorded.
6. Core Bundle export can be refreshed to include the transitioned state when
   export/rebuild claims are needed.
7. Existing workflows are either connected to Core or explicitly left outside
   with a reason.
8. Broad migration remains blocked until the owner ratifies each wider scope.

## Transition Phases

### Phase 0: System Map

Inventory the existing system by function:

- identity / owner profile;
- personal world and relationships;
- projects and work;
- goals, plans, tasks, and Work Starters;
- History/timeline;
- files and storage;
- agent instructions and runtime state;
- apps/interfaces;
- integrations/connectors;
- backups and exports;
- sensitive/guarded sources.

For mature existing systems, Phase 0 may need to be run as a coordinated
agentic review rather than as a manual checklist. The review should map assets,
processes, agents, interfaces, source-of-truth boundaries, and governance rules
in one complete pass before drafting the first functional-system transition
batch. The Example runbook
`docs/runbooks/example-ai-system-transition-agentic-review-runbook.md` is one
worked example of this pattern.

For each area, record:

- current location;
- source-of-truth status;
- data owner;
- sensitivity;
- format;
- timestamps available;
- dependencies;
- whether the system is active or archival;
- expected Core zone mapping.

### Canonical First Functional-System Batch Manifest Fields

The first functional-system transition batch manifest should use one canonical
field set. Track 1, Track 2, owner-specific plans, and review checklists should
refer back to this list rather than creating separate field requirements.

Required fields per item:

- stable item id;
- absolute source path;
- source category;
- source-of-truth status;
- include/exclude decision;
- exclusion reason where excluded;
- sensitivity: `normal`, `sensitive`, or `guarded`;
- classification rationale;
- source timestamp and timestamp fallback rule;
- source file size;
- source checksum at review time;
- source stability/read-only check;
- large-object route: single `PutObject` or governed large-object path;
- target Core zone;
- planned original key;
- planned event key;
- event type;
- actor;
- `schema_version`;
- idempotency key;
- planned processing manifest key;
- planned derived/detail artifact key where used;
- planned request JSON or upload command reference;
- retrieval proof command;
- DynamoDB pointer/index decision;
- Core Bundle refresh decision;
- stop conditions evaluated;
- owner approval status.

Batch-level fields:

- batch id;
- track: Track 1 or Track 2;
- owner id;
- purpose;
- numeric item cap;
- included item count;
- excluded item count;
- allowed sensitivity;
- retention/integrity posture for the batch;
- misclassification remediation path;
- broad-migration boundary statement.
- output hygiene rule: review outputs must not copy secrets, private cloud
  identifiers, guarded excerpts, or operator-only details into shareable
  transition docs.

### Phase 1: Transition Principles

Use these rules:

- preserve first, organize later;
- do not silo by app if the information meaning crosses apps;
- migrate by functional system boundary, not arbitrary folder size;
- keep raw originals and source timestamps;
- write canonical events for transition actions;
- keep projections rebuildable;
- keep guarded data out until a guarded-data plan exists;
- maintain rollback and exclusion records;
- keep connector sync disabled until a connector-specific owner approval exists;
- do not decommission an old source until retrieval/parity is proven.

### Phase 2: First Functional-System Batch Plan

Pick a small, low-risk, high-signal source scope. It should be real enough to
test Core but bounded enough to review manually.

The batch plan must define:

- source scope;
- excluded paths/types;
- sensitivity classification;
- source timestamps and timestamp fallback rules;
- expected Core zone mapping;
- planned object/event shape;
- retrieval proof;
- whether DynamoDB pointer/index remains deferred;
- whether a refreshed Core Bundle export is part of done;
- stop conditions.

The batch plan should implement the canonical manifest fields above.

Generated or mixed-sensitivity folders, such as owner-facing summary folders,
must be treated as candidate areas only. They require per-file screening; a
folder path, wildcard, glob, recursive traversal, or "all current summaries"
selection is not a reviewed source scope.

### Stop Conditions

Stop before manifest approval or upload if:

- source scope, source ownership, or source-of-truth status is unclear;
- sensitivity cannot be classified confidently;
- any included item may be guarded or contains private operator evidence;
- retention/integrity posture for the batch is unresolved;
- misclassification remediation path is unresolved;
- connector sync, API backfill, or automated directory traversal would start;
- wildcard, glob, or recursive traversal would expand the reviewed scope;
- upload tooling would bypass deterministic event keys, `If-None-Match: *`,
  checksum, Object Lock, or idempotency rules;
- provenance from manifest to event to original cannot be proven;
- a source changes after review and before upload;
- an item is too large for the single-object path and the governed large-object
  path has not been selected;
- owner approval is not for the exact manifest and planned event/object set.

### Phase 3: Upload And Verify

Only after owner approval:

- upload approved originals;
- write canonical events;
- write processing manifests;
- write selected derived/detail artifacts;
- run retrieval proof;
- record evidence;
- keep broad migration blocked.

### Phase 4: Connect Workflows

After a source scope is proven:

- point relevant agents/apps to Core retrieval paths;
- update source rules;
- regenerate indexes/projections where useful;
- create owner-facing History or status views;
- document any workflow still using the old system as source of truth.

### Phase 5: Decommission Or Keep External

Only after parity:

- mark old source read-only, archived, external, or still active;
- keep tombstones/decommission events;
- preserve export bundles and checksums;
- do not delete source material without owner-approved retention/deletion
  decision.

## First Functional-System Transition Batch Acceptance Criteria

A first Track 2 functional-system transition batch is complete when:

- the batch manifest exists before upload;
- every included source has sensitivity and timestamp metadata;
- every excluded source has an exclusion reason;
- upload writes only approved objects;
- protected originals/events use correct KMS, Object Lock, checksum, and
  no-overwrite behavior;
- retrieval can answer:
  - what was imported;
  - what was excluded;
  - where each original is;
  - which event recorded it;
  - which owner-facing artifact or History item references it;
- no DynamoDB pointer/index rows are written unless separately approved;
- evidence and History update are published;
- broad migration remains blocked.

## Related Runbooks

- `docs/runbooks/migration-preconditions.md`
- `docs/runbooks/gate-sequence.md`
- `docs/runbooks/core-export-bundle-and-rebuild.md`
- `docs/runbooks/example-ai-system-transition-agentic-review-runbook.md`
- `docs/decisions/near-term-retrieval-projection-posture.md`
- `docs/decisions/long-term-integrity-retention-posture.md`
