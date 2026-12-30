# ADR 0075: Keep dependencies acyclic across KNOT packages

- Status: Proposed
- Date: 2026-12-30
- Implementation: Implemented
- Related: [ADR 0037](0037-feature-packages-for-the-whole-application.md), [ADR 0074](0074-coherent-local-reads-and-reviews.md)
- Supersedes: Proposes replacing the terminal module locations in [ADR 0049, item 1](0049-explicit-workflow-and-presentation-boundaries.md) only

## Context

A cold import could succeed while a note read still depended on the writer
through provenance, navigation and source projection. Imports inside functions
also let retrieval call back into its CLI, and let tools import their own server
to measure responses. Even independent pairs of modules could create a cycle
between their packages.

## Decision

Keep one application. Give each rule an owner that its callers can import in
one direction. Check both module and package dependencies in the test suite.

- Evidence verifies manifests, revision histories and exact source pins using
  only shared primitives. Graph readers project the permitted revisions and
  replay immutable review events. Writers own locks, decisions and publication.
- Keep interactive writing workflows together with their prompts in dedicated
  writing modules. Draft validation and source selection have no dependency on
  the terminal. Preserve the existing entry points as imports of those owners.
- Share routing between retrieval entry points, response measurement between
  MCP tools and the server, and immutable Git checks between sync and
  reconciliation. Keep each helper with the feature that defines its rules.
- Keep historical imports for consumers. New implementation code imports the
  owner directly. Lazy loading remains useful for optional dependencies.

## Alternatives

Checking just startup would miss the return paths through commands and
function-local imports. A central service registry would hide those paths
from source inspection. Moving all common code into `shared` would detach
review, authoring and retrieval rules from their owners.

## Consequences

Smaller modules and a few compatibility exports increase the number of files
and direct imports. A change to a rule now has one place to start. Private
test patches must target the module that actually looks up a collaborator.
The public clients, storage formats, grants and review semantics are unchanged.

## Validation and implementation

[Architecture tests](../tests/test_architecture.py) resolve relative imports,
aliases, function-local and type-only imports, and the note CLI delegate table.
They reject a cycle at either level and report a path. New dynamic dispatch
mechanisms must be included explicitly. This check does not infer arbitrary
runtime calls or prohibit recursion within a function.

[Note tests](../tests/test_note_graph.py) exercise competing declarations and
stale writers. [The architecture guide](../docs/architecture.md) describes
the read, write and compatibility boundaries.
