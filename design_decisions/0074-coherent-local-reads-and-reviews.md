# ADR 0074 — Keep local reads and reviews coherent

| Field | Value |
| --- | --- |
| Status | Proposed |
| Date | 2026-12-27 |
| Implementation | Implemented locally for review |
| Related | [0010](0010-persistent-assertion-review.md), [0011](0011-resolve-confirmed-identities-in-query-view.md), [0043](0043-local-datasets-and-optional-git.md), [0049](0049-explicit-workflow-and-presentation-boundaries.md), [0071](0071-viewer-review.md) |
| Supersedes | None. Extends review replay and optional Git synchronisation. |

## Context

A review can arrive between independent loads of the current graph and its
historical evidence. A process can also stop after changing an identity
catalogue but before recording who authorised the change. Two legitimate
offline reviewers can append different successors to the same event.
Neither a filesystem timestamp nor Git's choice of merge order identifies
which decisions an owner intended.

KNOT needs the same evidence rules for retrieval, local clients and the
viewer. A client which reconstructs those rules from private modules can
silently drift from the version that published a record.

## Decision

Use the existing dataset as the authority. Separate the point at which a
change becomes visible from the work of building or displaying a projection.

1. Replay the authoritative assertion history once per retrieval. Retain the
   original endpoints and derive the active graph in memory. Verify that the
   mutable inputs and selected files still belong to the same read through
   the last evidence lookup. Discard the result if they changed. Keep access
   filtering before native source selection. The shared verifier accepts
   only the supplied graph and exact source pins.
2. Coordinate cooperating local processes with a lock on the dataset
   directory. Existing resource locks still serialise individual writers.
   Identity publication excludes other operations while it installs four
   files. A private, synchronised undo journal precedes those replacements.
   The immutable identity event commits the decision. An owner can
   [recover an interruption](../docs/reviews.md#interrupted-identity-review)
   by checking every affected hash and restoring the prior files if the
   event is absent. A reader never completes a decision.
3. Keep ordinary refresh fast-forward only. For a divergence, require
   [explicit confirmation of both Git tips](../docs/datasets.md#when-reviews-and-curation-diverge).
   Audit supported parents and the candidate in disposable trees. Both
   originals remain parents of the local commit. A receipt orders two
   independent review suffixes by their first event IDs and pins every
   file digest. It contains no authorisation. The optimistic review token
   represents all tips. Refuse overlapping targets, unexplained forks and
   unsupported edits.
4. Extend the [`knot.text/1` contract](../docs/reference/python-api.md#owner-local-text-clients)
   for owner snapshots, exact passages, queries and optimistic note edits.
   Keep the Python services and existing JavaScript engines in KNOT.
   Readers of a live response retain their prior model while a confirmed
   approval constructs a new one. Slow transport holds no writer lock.

## Alternatives

A long exclusive lock around every read would serialise independent work
and stall editing during rendering. A persistent cache based on file times
could miss changed bytes and would require separate access and provenance
invalidation rules. Full-dataset hashing during scoped requests could read
ungranted sources. The owner viewer still hashes managed content in full.

Rebasing review events would change their predecessor history. Picking the
newest event by time would discard decisions. An automatic semantic merge
would require inferring consent. A service or replacement storage engine
would add a second deployment or migration to a local file workflow.

## Consequences

Readers can receive a retryable failure during edits. Locks are advisory.
Local identity recovery requires reliable file and directory sync, hard
links and atomic replacement on one filesystem. It needs space for the
journal and staging. Unexpected bytes require owner inspection. Generated
organisation can still need a separate rebuild after a committed review.

Review receipts are additional versioned files in `reviews/joins/`. Existing
linear histories need no migration. Upgrade readers before sharing a joined
dataset. Older readers reject its fork. Git remains a trusted transport for
the original reviewer declarations. Hashes establish byte identity and do
not authenticate the person. An upstream advance after validation can still
require a fresh plan. No publication grants MCP access or initiates a push.

## Validation and implementation

[Generation tests](../tests/test_read_generation.py) interleave writes and
late source reads. [Publication tests](../tests/test_library_review.py)
terminate subprocesses around staging, replacement, event creation and
rollback. [Git tests](../tests/test_reconciliation.py) use independent clones
and a disposable bare remote. [Architecture tests](../tests/test_architecture.py)
check import direction. [Client tests](../tests/test_text_client_evidence.py)
exercise Python and Node with synthetic evidence. [Viewer tests](../tests/test_library_server.py)
check concurrent requests and [local measurements](../docs/library-performance.md#measuring-owner-reads)
separate construction, fingerprinting and lock time.
