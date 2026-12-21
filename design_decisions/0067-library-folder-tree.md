# ADR 0067 — Keep the folder tree beside the open note

- **Status** Proposed
- **Date** 2026-12-21
- **Implementation** Implemented in Library
- **Related** [0047](0047-unified-knowledge-library-and-graph-exploration.md), [0050](0050-owner-local-library-authoring.md)
- **Supersedes** None

## Context

In the public example, each step from Subjects to a project to a note
replaced the preceding list. Opening the note brought back a flat list of
all records. To compare notes about the same project a reader had to find
the project again or remember which titles belonged to it.

## Decision

Keep the folder tree beside one reading area. Before a note opens, that area
shows a list with title, preview and metadata. After opening a note, readers
can look through other branches without changing the text. On narrow screens
the same tree and reading area take turns using the available width.

The [VS Code Explorer and breadcrumbs](https://code.visualstudio.com/docs/getstarted/userinterface)
illustrate how to keep a location visible while reading a file.
[Obsidian's file explorer](https://help.obsidian.md/plugins/file-explorer)
offers ways to reveal the open file and collapse folders. Apply those
interactions to the virtual paths in ADR 0047. A stored association supplies
a subject path. A general graph connection cannot create a folder.

## Alternatives

A single page of [disclosures](https://www.w3.org/WAI/ARIA/apg/patterns/disclosure/)
would be simpler to operate and implement. Readers would still have to leave
the note to find a sibling. Keeping a separate list between a tree and the
reader would make siblings visible twice and narrow the reading area.

## Consequences

An interactive tree needs predictable keyboard behaviour. Follow the
[W3C tree pattern](https://www.w3.org/WAI/ARIA/apg/patterns/treeview/) and
[navigation example](https://www.w3.org/WAI/ARIA/apg/patterns/treeview/examples/treeview-navigation/).
Keep keyboard focus distinct from the current page. Announce each row's
position within its full set of siblings, even when only one page is mounted.
Each open branch has a rendering cost, so page large branches and keep closed
descendants out of the document.

Store expanded paths, search settings and scroll positions in the existing
in-memory navigation sessions. Preserve record and folder fragments for
bookmarks. A note keeps its stable ID wherever it appears. Refresh the
directory from the current snapshot after an owner edit.

## Validation and implementation

The [viewer guide](../docs/viewer.md#read-in-library) covers the controls.
[Model checks](../scripts/test_library_model.cjs) exercise overlapping paths,
namesakes and stale links. [Browser checks](../scripts/browser/folders.cjs)
cover keyboard and pointer navigation, paging, searches and narrow layouts.
The [reading journey](../scripts/browser/reading.cjs) follows a note to
pinned evidence and back through the shared navigation.
