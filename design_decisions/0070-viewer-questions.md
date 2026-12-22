# ADR 0070 — Ask precise questions in the viewer

- **Status** Proposed
- **Date** 2026-12-22
- **Implementation** Implemented in the offline viewer and owner-local session
- **Related** [0003](0003-assertions-and-provenance.md), [0047](0047-unified-knowledge-library-and-graph-exploration.md), [0050](0050-owner-local-library-authoring.md)
- **Supersedes** None

## Context

A reader can follow connections and open notes, but comparing claims across
sources takes repeated trips through the graph. The garden example has two
interpretations of one passage with different review decisions. A list of
distinct triples would hide the difference. A query editor alone would require
readers to learn the named graphs before they could make that comparison.

## Decision

Give Questions a separate place in the existing viewer. Start from a selected
subject or cited note when available. Offer a small set of guided questions
with refinements in the column headings. Preserve each assertion, its
direction, review status, origin and rationale. Keep the exact revision and
quotation beside the selected answer. Group short comparisons and decision
steps so readers can check each claim in turn.

Use the connected conditions in [Sparnatural](https://sparnatural.eu/) as a
design reference. Let a reader choose a type or exact term, follow a relation
in either direction and reuse an earlier endpoint to add a branch. Conditions
are conjunctive. A type choice uses a declared KNOT type in the metadata or
current notes graph. The query never infers type membership from display
labels, folders or graph layout.

Run the guided questions over the verified snapshot. Build the indexes on
first use. Eliminate endpoints missing required branches before combining
matches. Derive choices from all viable endpoints independently of the
display limit. Generate portable SELECT queries from the same criteria. Recognise
a saved guided query only when its text matches the regenerated query.
Open other files as text. Query files and answer downloads stay with the reader.

For custom queries, add a fixed, authenticated POST route in the existing
owner-local session. Use the same RDF projection as the CLI. Run the read-only
query API in a bounded child process, block federation and check the dataset
fingerprint before and after execution. Require an explicit run. The exported
HTML still permits no network connections.

## Alternatives

Adding more Graph filters would tie comparisons to the visible neighbourhood.
Shipping another RDF engine and a second copy of the dataset inside every
HTML file would increase load time and add dependencies. Requiring a running
server for every question would give up offline reading.

## Consequences

Guided answers can only use facts in the projection. Earlier revisions and
shared passages depend on the available history and exact locators. The
builder allows six steps. Multi-step questions show up to 500 complete
matches and label partial results. The portable query has no display cap.
The owner preview can read
the selected dataset beyond the guided list and inherits the session's
privacy requirements. Questions creates no new knowledge, review decision,
persistent index or access grant.

## Validation and implementation

The [viewer guide](../docs/viewer.md#ask-questions) explains the interaction
and limits. [Query tests](../tests/test_library_query.py) compare downloaded
queries with browser matches by claim and citation. [Server tests](../tests/test_library_server.py)
cover session checks, changed inputs and read-only behaviour. [Browser tests](../scripts/browser/questions.cjs)
exercise navigation, evidence, exports, keyboard access and local SELECTs.
The [builder journey](../scripts/browser/question_builder.cjs) checks branches,
incoming relationships, editing, saved queries and narrow screens.
