# Review claims and identities

Run commands from the repository root after [setup](../README.md#installation).
Examples use the selected dataset; see
[dataset selection](datasets.md#select-a-dataset) for external folders. Replace
uppercase identifiers with values returned by your own dataset.

## Review in the viewer

Open the [Review tab](viewer.md#review-relationships-and-entities) in the local app.
If the app is closed, check the selected folder with `knot dataset show` and
run `knot serve`. Decisions in `knot serve example` last only for the demo.
Files saved by `knot export` are read-only. MCP permissions are independent.

Each confirmation covers one pending item. Use your own name and explain the
evidence. The viewer remembers the reviewer in that page only. Each decision
records the reviewer, time and reason in the dataset.

- **Approve** records acceptance of a claim as a representation of its source,
  or accepts one source-scoped entity match.
- **Reject** removes a claim from ordinary results while preserving history,
  or declines the proposed identity and leaves the source mention intact.
- **Correct** can change either record, the predicate, a literal value or the
  rationale of a claim. Typed and language-tagged literals retain those
  qualifiers. An identity correction redirects the proposal to an existing
  entity. Both kinds of correction need a fresh review.

After you approve a relationship, Review selects the next matching item and
keeps the search while matches remain. **View decision** opens the reason
and original evidence. The viewer can apply a confirmed approval without
reloading the whole Library. Entity matches, corrections and rejections
still refresh the full view because they can change records or connections.

If the dataset changes before confirmation, copy any text you need, refresh
and inspect the evidence again. If the response is lost, **Refresh queue**
only reads the current snapshot. Check **History** before making another
decision. For corrections to decided claims, added evidence or a new record
identifier, use the existing CLI workflow below.

### Interrupted identity review

If KNOT reports an incomplete identity publication, let any active writer
finish. If it stopped, preserve the dataset including `.local-runtime/` and
run `knot dataset recover-identities PATH` with its explicit directory. This
owner command neither changes the selected dataset nor creates a decision.

The review event is the commit point. Before it exists, recovery restores
the previous catalogue, graph, conversion ledger and report. After it exists,
recovery checks the exact event and outputs and keeps the original decision.
Repeat the command after an interruption. If an external edit or damaged
journal prevents recovery, keep the files and reconcile with your backup.
Do not delete the journal, rerun migration or repeat the review to clear it.
Inspect History before deciding whether a review still needs attention.

The temporary journal and reserved `.local-runtime/identity.part` staging file
can include private pre-publication data. Keep both local. Recovery discards
incomplete staging bytes. Only a published event establishes a decision.
This protocol requires a single Linux filesystem supporting file locks,
atomic replacement, hard links and directory sync. Readers, including MCP,
never perform recovery.

When the dataset already has generated organisation files, an identity approval,
claim rejection or claim correction refreshes inferred types and themes using
the existing organiser. If the organiser detects a conflict, the review stays
saved. Check the protected outputs and catalogue, run `just organise` after
reconciliation and refresh the viewer. The viewer never edits theme decisions.

## Review claims at the command line

```sh
just review list --status Unreviewed
just review show ASSERTION_IRI
just review accept ASSERTION_IRI --reviewer 'Your name' --reason 'Checked against the source'
just review reject ASSERTION_IRI --reviewer 'Your name' --reason 'Unsupported interpretation'
just review correct ASSERTION_IRI --replacement correction.json --reviewer 'Your name' --reason 'Corrected attribution'
```

Replace `ASSERTION_IRI` with an identifier from `list`. `show` includes the domain
triple, quotation, snapshot hash, origin, rationale and review history. Acceptance
approves the representation of a claim; it does not independently verify an event
or accept an entity identity proposal. Use the actual reviewer in place of the example
name. An agent's review must not be attributed to the owner. Identity review remains
a [separate decision](#review-identity), retaining
source-scoped identities and rebuilding the canonical query projection.

A correction file uses explicit RDF identifiers and labels:

```json
{
  "subject": "urn:example:person:alex",
  "predicate": "urn:knot:vocab:selected",
  "object": "urn:example:project:atlas",
  "subject_label": "Alex",
  "object_label": "Atlas",
  "rationale": "Corrected attribution after reviewing the source"
}
```

Corrections preserve the original assertion and evidence, supersede its active
triple and create an Inferred, Unreviewed replacement. Framework classification and
scope are retained. Use `--accept-replacement` only when acceptance is separately
authorised, or `"object_is_literal": true` for a literal object. A literal can
also specify one of `object_language` or `object_datatype`. Correcting an Accepted
assertion does not transfer its acceptance to the new interpretation.

Every correction verifies the original citations. To add necessary source context,
include an optional `additional_sources` list in the replacement JSON. Each entry
uses the same exact `revision`, `sha256`, `text_sha256`, `quote`, `character_offset`
and `start_line` pins as [curated-note provenance](curation.md#curated-knowledge-notes). The
revision must already be registered in KNOT; the correction command does not ingest
new source evidence. Original evidence remains attached alongside the added context.

Check the meaning of both endpoints before choosing a relationship. Use
`decision decisionAbout subject` when the decision's subject is known but its actor
is not; use `actor proposed proposal` when the source establishes a proposal without
agreement or completion. `madeDecision` and `selected` require a supported deciding
actor. See the [semantic standard](../design_decisions/0029-semantic-integrity-and-explicit-identity-resolution.md).

Ordinary queries exclude rejected and superseded domain triples. `show` and
`list --history` retain historical inspection with original source endpoints.
Changed reviewed content or conflicting review histories produce an explicit
reconciliation error. Pass the opaque `latest_event` token from `show` using
`--expected` for the same assertion. The token binds the original claim, its
citations and status, and every review tip. Reinspect before retrying a stale
write or resuming after an upgrade. A predecessor ID, including the start of
an empty chain, cannot substitute for the inspection token. The local viewer
also checks the fingerprint of the entire displayed dataset under the write lock.
[Explicit Git reconciliation](datasets.md#when-reviews-and-curation-diverge)
can order independent decision chains. A content-addressed receipt in
`reviews/joins/` binds both original sequences and their file hashes. It carries
no decision, reviewer or timestamp. Replay orders the two branches by their
first event IDs, preserving every original predecessor and each branch's order.
After a join, inspect again before saving another decision. Older readers stop
on the fork. Close existing editor sessions before switching their KNOT runtime
because a plain note save can still work without loading the assertion history.

## Review identity

Compare original passages, dates, context and identifiers. Classify candidates as
the same referent, distinct but related, a compound referent requiring separation,
or insufficient evidence. A shared label, count or type alone is insufficient.

For a pending imported match, **Review → Entities** shows the exact source
revision, linked claims and proposed identifier. The viewer updates the
binding in `curation/entities.json` (or a legacy `migration/entities.json`), checks
that the original import can be reproduced and regenerates the binding metadata,
conversion ledger and report. It retains both binding versions, the reasoning
and exact citations in `reviews/identities/viewer-*.json`. If the import and
catalogue disagree, reconcile their changes before running `just migrate`.

To manage identities by hand, update the matching `source_sha256` and `label`
binding in `curation/entities.json`, preserving source identity and using the
supported canonical `entity_id`, review `status`, rationale, actual `reviewer` and
`time`. Retain the previous state, exact source evidence and reasoning in an identity
review record under `reviews/`, then run `just migrate`. Do not hand-edit generated identity RDF.
Canonicalisation changes query endpoints and navigation without rewriting original
assertions, native-note association manifests or review fingerprints.

Identity acceptance establishes a referent, not the truth of all linked claims.
Review any association that becomes a self-link explicitly. A contrary source may
justify revisiting an earlier accepted identity, but requires a recorded correction;
a preferred-label edit cannot withdraw or establish identity. Preserve distinct
projects, tools, activities and time-specific states where evidence distinguishes them.

Verified source profiles can supply historical search aliases to their accepted
canonical target. Their own source grants still apply, and the canonical preferred
name takes precedence. Do not change grants to make an alias or relationship visible.

Repeated accounts require separate evidence qualification, not an identity merge.
Use the [account catalogue](reference/catalogues.md#semantic-corrections-and-account-provenance)
for reviewed dependence or unresolved overlap. Matching text or equal numbers do not
prove that sources are independent or measurements interchangeable.
