# ADR 0071 — Review one relationship or entity match against its source

- **Status** Proposed
- **Date** 2026-12-26
- **Implementation** Implemented in the local app with read-only inspection in exports
- **Related** [0010](0010-persistent-assertion-review.md), [0011](0011-resolve-confirmed-identities-in-query-view.md), [0029](0029-semantic-integrity-and-explicit-identity-resolution.md), [0050](0050-owner-local-library-authoring.md), [0070](0070-viewer-questions.md)
- **Supersedes** None

## Context

Graph and Questions already show the evidence for individual claims. Deciding
one in a separate terminal requires transferring identifiers and finding the
same passage again. An endpoint may be wrong in just one claim, or the same
source mention may need a different identity wherever it occurs. Those
decisions have different consequences.

## Decision

Add a Review tab to the existing viewer. Present the selected claim or proposed
match beside its exact citations. Keep previous decisions inspectable. Enter
from a specific edge or answer, preserve the queue while reading the source,
and return to it without recording a decision.

Use the same owner session as note editing in ADR 0050. Every `knot serve`
session can save a decision after the owner confirms it. Exported snapshots
remain read-only. MCP permissions stay independent under [0033](0033-owner-mcp-authoring-and-runtime-diagnostics.md).
A fixed, authenticated, same-origin POST accepts
one target, an action, a reviewer, a reason, the displayed dataset fingerprint
and, for corrections, the changed fields. The server resolves records and
labels from the verified snapshot and rechecks the inputs under the review lock.

- Use the existing assertion writer for claims. Corrections preserve source
  identifiers on untouched endpoints and retain literal types and languages.
  A replacement keeps the original citations and needs a separate decision.
- For imported identity proposals use the existing catalogue and migrator.
  Reproduce the original import byte for byte with its original bindings
  before regenerating the changed metadata. Keep the old and new binding,
  exact citations and decision under `reviews/identities/`. Only accepted
  bindings participate in the existing query projection. Rejection of an
  alternative cannot conflict with the accepted mapping because of file order.

When an active triple changes, refresh existing generated organisation through
its owner so unrelated classifications remain available. A failed rebuild is
reported separately from the committed decision. The reviewer can reconcile
protected files without repeating the write.

## Alternatives

A separate startup flag required owners who were already editing notes to
restart the app to review a claim. Confirming each decision keeps the action
explicit while the owner is looking at the evidence.

A decision on every occurrence of a label could combine distinct records and
unrelated assertions. A browser-only status would disappear on re-export or
diverge from the CLI. Exposing arbitrary RDF updates would bypass the review
writer and its evidence checks. All three alternatives would make the meaning
of approval harder to establish.

## Consequences

Review does not infer matches, change grants or decide theme memberships and
type suggestions. Keep the private session URL with the owner. A reviewer
name is an attribution supplied by the reviewer.

Approving a relationship changes its status and history while retaining the
same active triple and evidence. When the fingerprint covers the sources and
the exact event is the only added or changed file, the server advances its
verified snapshot and sends the decision, historical claim and new manifest.
The viewer applies them only to the version used for confirmation. Other
decisions, concurrent changes and uncertain responses require a full read.
Failure to refresh never calls the writer again.

An assertion decision is a single immutable event. An identity decision
updates multiple files. The writer prepares outputs first, replaces each file
atomically and attempts to restore its own writes on an I/O failure. An
interrupted process or a concurrent external edit can still require manual
reconciliation of the catalogue, import, ledger, report and decision record.
Avoid running migration or editing those files during a decision.

## Validation and implementation

Use disposable imports and native notes to exercise source verification,
corrections, projection, review replay, conflicting decisions, stale tabs and
failed writes. The browser journeys cover offline inspection, owner decisions,
lost responses, keyboard access, narrow screens and return from Library and Idle.
See [Review in the viewer](../docs/reviews.md#review-in-the-viewer).
