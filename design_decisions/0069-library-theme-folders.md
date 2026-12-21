# ADR 0069 — Find related notes within each Library theme

- **Status** Proposed
- **Date** 2026-12-21
- **Implementation** Implemented in Library
- **Related** [0044](0044-extensible-visual-and-knowledge-themes.md), [0067](0067-library-folder-tree.md)
- **Supersedes** The theme-to-kind path and deferral of manual folders in [0047](0047-unified-knowledge-library-and-graph-exploration.md)

## Context

In the garden example, Learning and Projects share three of their four
notes. Grouping each by knowledge kind repeats three folder names and
requires opening a separate folder to read each title. Larger collections
can benefit from a subject index, but a note often names several subjects.

## Decision

Use a note's explicit themes to decide where it can appear. Within each
theme, let the owner arrange notes by ID or associated subject in an
optional dataset file. Use the remaining notes to form one level of
automatic folders. Prefer shared subjects that split the theme, then
intersections with other explicit note themes. Resolve equal splits by
stable ID. Keep individual titles visible when a split adds little.

The snapshot builder resolves the rules once for the offline and local
viewers. Export only occupied paths and references to included notes.
Open a theme lazily in the existing tree. A note appears once within that
theme, so the subfolder counts and the remaining titles account for the
whole theme. The Subjects and Note kinds roots remain separate ways to
browse. Show overlap in the list without adding a layout control.

## Alternatives

Making a folder per association would repeat titles and leave many
single-note folders. Using words in the body or graph proximity to
guess topics would make placement harder to explain. Persisting automatic
results in the catalogue would mix reader preferences with theme definitions
and require maintenance after each edit.

## Consequences

Changing associations can change automatic paths. A link to a note
follows it within the theme. Links to removed folders report that the
folder is unavailable. Existing theme and kind links keep their original
selection. Owners can keep a path stable with explicit IDs.

This arrangement changes no note revision, RDF, review, retrieval or access
decision. Occupied folder labels become part of the exported content.

## Validation and implementation

See [folder rules](../docs/datasets.md#library-folders) and
[reading in Library](../docs/viewer.md#how-theme-folders-work).
[Projection tests](../tests/test_library_folders.py) check precedence,
ambiguous input, isolation and regenerating snapshots.
[Browser journeys](../scripts/browser/theme_folders.cjs) cover overlapping
themes, direct links, keyboard use, narrow reading and returning from Idle.
