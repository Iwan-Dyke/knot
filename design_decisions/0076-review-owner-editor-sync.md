# ADR 0076 — Review dataset publication in an owner editor

- Status: Proposed
- Date: 2026-12-31
- Implementation: Implemented locally with synthetic tests
- Related: [0043](0043-local-datasets-and-optional-git.md)
- Supersedes: None

## Context

An owner can finish a task offline. A later publication can include other
notes and local commits. The editor needs to show the scope before Git stages
files, including when a previous attempt already made the commit.

## Decision

KNOT stores an optional explanation alongside the decision in its existing
checklist. The owner client checks support before sending the text.
Synchronisation is an independent explicit operation. The terminal and
editor share KNOT's Git planning, validation and publication logic. An editor
must show the proposal and return its token for a second check. The caller
cannot select a URL or branch through the contract.

## Alternatives

Pushing on each save could publish unrelated notes without review. Driving an
interactive CLI through prompt matching would couple the editor to wording and
miss the pending-commit-only case. Maintaining a second Git implementation in
the editor would duplicate history and path checks.

## Consequences

An owner editor needs a trusted standalone repository and an existing upstream.
Use the CLI to initialise or reconcile. The token detects changes between
requests. Other Git clients do not participate in KNOT's dataset lock.

## Validation and implementation

The [API guide](../docs/reference/python-api.md#owner-local-tasks-and-synchronisation)
describes the contract. [Task tests](../tests/test_tasks.py) check history and
invalid entries. [Sync tests](../tests/test_sync.py) exercise stale reviews,
failed transfers, pending commits and destination changes on local remotes.
